"""Tests du jeu de démonstration (EF-60)."""

import datetime
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.audit_log.models import AuditEvent
from apps.audit_log.services import verify_chain
from apps.audits.models import NC_TYPES, AuditCampaign, CampaignStatus, FindingType, NcStatus
from apps.compliance import selectors as compliance_selectors
from apps.compliance import soa
from apps.compliance.models import Assessment, ComplianceStatus
from apps.demo import builder, content, credentials
from apps.ebios.models import SecurityBaselineItem
from apps.organizations.models import Membership, Nis2Category, Organization, Role
from apps.risk_core.models import StudyStatus
from apps.treatment.models import OPEN_STATUSES, MeasureStatus, RiskAcceptance, SecurityMeasure

pytestmark = pytest.mark.django_db

TODAY = datetime.date(2026, 6, 15)


@pytest.fixture
def demo():
    return builder.build(today=TODAY)


def counts():
    return (Organization.objects.count(), User.objects.count(), AuditEvent.objects.count())


# --------------------------------------------------------------------------- #
# CA1 : une organisation fictive complète                                     #
# --------------------------------------------------------------------------- #


def test_organisation_importante_au_sens_de_nis2(demo):
    assert demo.organization.nis2_category == Nis2Category.IMPORTANT


def test_etude_ebios_complete_et_validee(demo):
    study = demo.study
    assert study.status == StudyStatus.VALIDATED
    assert study.validated_by.email == f"rssi@{content.EMAIL_DOMAIN}"
    risks = list(study.risks.order_by("number"))
    assert len(risks) == len(content.STRATEGIC_SCENARIOS)
    assert all(risk.treatment_strategy for risk in risks)
    # Échantillon varié : certains risques réévalués, d'autres non (astérisque du tableau).
    residual = [r for r in risks if r.residual_level]
    assert 0 < len(residual) < len(risks)


def test_etude_mehari_en_cours_avec_son_registre(demo):
    """EF-25 : seconde étude, selon MEHARI ; un risque par scénario, niveaux variés."""
    from apps.mehari.models import Scenario
    from apps.risk_core.models import RiskStudy, StudyMethod

    study = RiskStudy.objects.get(organization=demo.organization, method=StudyMethod.MEHARI)
    assert study.status == StudyStatus.IN_PROGRESS
    scenarios = Scenario.objects.filter(study=study).select_related("risk")
    assert len(scenarios) == len(content.MEHARI_SCENARIOS)
    assert all(s.risk and s.risk.study_id == study.pk for s in scenarios)
    assert {s.risk.level for s in scenarios} == {"MODERATE", "CRITICAL"}
    # Les mesures en place réduisent certains scénarios, pas tous.
    reduced = [
        s for s in scenarios if s.potentiality < s.natural_exposure or s.impact < s.intrinsic_impact
    ]
    assert 0 < len(reduced) < len(scenarios)
    # L'étude EBIOS RM validée reste l'étude principale de la démonstration.
    assert demo.study.method == StudyMethod.EBIOS_RM


def test_plan_de_traitement_varie(demo):
    measures = SecurityMeasure.objects.filter(organization=demo.organization)
    assert {m.status for m in measures} == set(MeasureStatus.values)
    overdue = [m for m in measures if m.status in OPEN_STATUSES and m.due_date < TODAY]
    assert overdue, "au moins une mesure en retard pour illustrer le suivi"
    # Mesures issues de l'analyse de risques : chacune couvre au moins un risque. Les
    # actions correctives d'audit (EF-74) répondent à une non-conformité, pas à un risque.
    risk_measures = [m for m in measures if not m.audit_findings.exists()]
    assert len(risk_measures) == len(content.MEASURES)
    assert all(m.risks.exists() for m in risk_measures)
    # Le contributeur a lui-même mis à jour SA mesure (EF-30 CA3).
    key = content.CONTRIBUTOR_UPDATE["measure"]
    measure = measures.get(title=content.MEASURES[key]["title"])
    assert measure.updated_by.email == f"contributeur@{content.EMAIL_DOMAIN}"
    assert measure.progress == content.CONTRIBUTOR_UPDATE["data"]["progress"]


def test_socle_relie_aux_evaluations(demo):
    """EF-20 CA3 : le socle de l'atelier 1 renvoie aux évaluations de conformité."""
    linked = SecurityBaselineItem.objects.filter(study=demo.study, assessment__isnull=False)
    assert {(i.name, i.assessment.framework.code) for i in linked} == {
        ("ISO/IEC 27001:2022", "ISO27001"),
        ("Directive NIS2 (article 21)", "NIS2"),
    }


def test_campagnes_d_audit_menees_par_l_auditeur(demo):
    campaigns = {c.name: c for c in AuditCampaign.objects.filter(organization=demo.organization)}
    assert {c.status for c in campaigns.values()} == {
        CampaignStatus.CLOSED,
        CampaignStatus.PLANNED,
    }
    closed = next(c for c in campaigns.values() if c.status == CampaignStatus.CLOSED)
    assert closed.closed_by.email == f"auditeur@{content.EMAIL_DOMAIN}"
    types = set(closed.findings.values_list("finding_type", flat=True))
    assert types == set(FindingType.values)  # un exemple de chaque type de constat
    # Suivi des non-conformités (EF-74) : une en cours d'action, une close par l'auditeur.
    statuses = dict(
        closed.findings.filter(finding_type__in=NC_TYPES).values_list("finding_type", "nc_status")
    )
    assert statuses == {
        FindingType.MAJOR_NC: NcStatus.ACTION_DEFINED,
        FindingType.MINOR_NC: NcStatus.CLOSED,
    }
    minor = closed.findings.get(finding_type=FindingType.MINOR_NC)
    assert minor.nc_closed_by.email == f"auditeur@{content.EMAIL_DOMAIN}"
    assert minor.measures.get().created_by.email == f"risques@{content.EMAIL_DOMAIN}"


def test_acceptation_formelle_par_le_rssi(demo):
    acceptance = RiskAcceptance.objects.get(organization=demo.organization)
    assert acceptance.accepted_by.email == f"rssi@{content.EMAIL_DOMAIN}"
    assert acceptance.review_date > TODAY


def test_evaluation_iso_complete_avec_soa_validee(demo):
    iso = Assessment.objects.get(organization=demo.organization, framework__code="ISO27001")
    statuses = set(iso.items.values_list("status", flat=True))
    assert ComplianceStatus.NOT_ASSESSED not in statuses
    assert {ComplianceStatus.NON_COMPLIANT, ComplianceStatus.NOT_APPLICABLE} <= statuses
    latest = iso.soa_versions.get()
    assert latest.number == 1
    assert latest.validated_by.email == f"rssi@{content.EMAIL_DOMAIN}"
    assert soa.state(latest, compliance_selectors.soa_rows(iso)) == soa.SoAState.VALID


def test_clauses_iso_evaluees_avec_des_ecarts(demo):
    """EF-43 : clauses évaluées, quelques écarts typiques, aucune « non applicable »."""
    iso = Assessment.objects.get(organization=demo.organization, framework__code="ISO27001")
    clauses = dict(
        iso.items.filter(requirement__mandatory=True).values_list("requirement__ref", "status")
    )
    assert len(clauses) == 30
    assert clauses["9.3.1"] == ComplianceStatus.NON_COMPLIANT
    assert clauses["6.2"] == ComplianceStatus.PARTIAL
    assert ComplianceStatus.NOT_APPLICABLE not in clauses.values()


def test_evaluation_nis2_en_cours(demo):
    nis2 = Assessment.objects.get(organization=demo.organization, framework__code="NIS2")
    statuses = list(nis2.items.values_list("status", flat=True))
    assert ComplianceStatus.NOT_ASSESSED in statuses
    assert len(set(statuses)) > 2


def test_chaque_action_est_tracee_et_le_journal_reste_integre(demo):
    events = AuditEvent.objects.filter(organization=demo.organization)
    assert events.count() > 100
    acting = set(events.values_list("actor__email", flat=True))
    # Chacun agit avec SON rôle ; le lecteur, lui, ne fait que consulter.
    expected = {c.email for c in demo.credentials if c.role != Role.READER}
    assert acting == expected
    assert verify_chain().ok


# --------------------------------------------------------------------------- #
# CA2 : un compte par rôle, identifiants générés                              #
# --------------------------------------------------------------------------- #


def test_un_compte_actif_par_role(demo):
    members = Membership.objects.filter(organization=demo.organization, is_active=True)
    assert sorted(m.role for m in members) == sorted(Role.values)
    assert sorted(c.role for c in demo.credentials) == sorted(Role.values)


def test_mots_de_passe_generes_valides_et_distincts(demo):
    passwords = [c.password for c in demo.credentials]
    assert len(set(passwords)) == len(passwords)
    for credential in demo.credentials:
        user = User.objects.get(email=credential.email)
        assert user.check_password(credential.password)
        assert user.emailaddress_set.get().verified
        validate_password(credential.password, user)
    # Aucun mot de passe n'est écrit dans le code.
    source = Path(content.__file__).read_text(encoding="utf-8")
    assert not any(p in source for p in passwords)


def test_generation_aleatoire():
    assert credentials.generate_password() != credentials.generate_password()


def test_tirage_non_conforme_rejete(monkeypatch):
    """Un tirage refusé par les règles de mot de passe (ici trop court) est retiré."""
    draws = iter(["court", "Tirage-conforme-suffisamment-long-42"])
    monkeypatch.setattr(credentials.secrets, "token_urlsafe", lambda n: next(draws))
    assert credentials.generate_password() == "Tirage-conforme-suffisamment-long-42"


def test_echec_apres_plusieurs_tirages(monkeypatch):
    monkeypatch.setattr(credentials.secrets, "token_urlsafe", lambda n: "court")
    with pytest.raises(credentials.CredentialsError):
        credentials.generate_password()


# --------------------------------------------------------------------------- #
# CA3 : aucune donnée réelle                                                  #
# --------------------------------------------------------------------------- #


def test_donnees_explicitement_fictives(demo):
    # Domaine réservé .test (RFC 2606) : aucune adresse ne peut atteindre quelqu'un.
    assert all(c.email.endswith(".test") for c in demo.credentials)
    assert "fictive" in demo.organization.name
    assert all(full_name.endswith("Démo") for _, _, full_name in content.ACCOUNTS)


# --------------------------------------------------------------------------- #
# Robustesse : pas de second chargement, pas de demi-jeu                      #
# --------------------------------------------------------------------------- #


def test_second_chargement_refuse_sans_rien_creer(demo):
    before = counts()
    with pytest.raises(builder.DemoError, match="existe déjà"):
        builder.build(today=TODAY)
    assert counts() == before


def test_compte_de_demo_deja_existant_refuse():
    User.objects.create_user(email=f"lecteur@{content.EMAIL_DOMAIN}", password=None)
    with pytest.raises(builder.DemoError, match="lecteur@"):
        builder.check_absent()


def test_referentiel_absent(monkeypatch):
    monkeypatch.setitem(content.NIS2_ASSESSMENT, "framework", "INCONNU")
    with pytest.raises(builder.DemoError, match="load_referentials"):
        builder.build(today=TODAY)


def test_exigence_inconnue(monkeypatch):
    monkeypatch.setitem(content.NIS2_ITEMS, "99.9", {"status": "COMPLIANT"})
    with pytest.raises(builder.DemoError, match="99.9"):
        builder.build(today=TODAY)


# --------------------------------------------------------------------------- #
# Fichier d'identifiants                                                      #
# --------------------------------------------------------------------------- #


def test_fichier_dans_le_projet_refuse_sauf_le_nom_ignore_par_git():
    base = Path(settings.BASE_DIR)
    with pytest.raises(credentials.CredentialsError):
        credentials.check_output_path(base / "identifiants.txt")
    with pytest.raises(credentials.CredentialsError):
        credentials.check_output_path(base / "apps" / "demo_credentials.txt")
    assert (
        credentials.check_output_path(base / "demo_credentials.txt")
        == (base / "demo_credentials.txt").resolve()
    )


def test_le_nom_par_defaut_est_ignore_par_git():
    gitignore = (Path(settings.BASE_DIR) / ".gitignore").read_text(encoding="utf-8")
    assert credentials.DEFAULT_FILE_NAME in gitignore.splitlines()


def test_dossier_refuse(tmp_path):
    with pytest.raises(credentials.CredentialsError, match="dossier"):
        credentials.check_output_path(tmp_path)


def test_ajout_sans_ecraser(tmp_path):
    path = tmp_path / "ids.txt"
    path.write_text("contenu existant\n", encoding="utf-8")
    cred = credentials.Credential(role="READER", email="x@demo.test", password="secret-1")
    credentials.append_credentials(path, "Org", [cred])
    credentials.append_credentials(path, "Org", [cred])
    text = path.read_text(encoding="utf-8")
    assert text.startswith("contenu existant\n")
    assert text.count("READER\tx@demo.test\tsecret-1") == 2


# --------------------------------------------------------------------------- #
# Commande                                                                    #
# --------------------------------------------------------------------------- #


@override_settings(DEBUG=True)
def test_commande_ecrit_les_identifiants_sans_les_afficher(tmp_path, capsys):
    output = tmp_path / "ids.txt"
    call_command("load_demo", output=str(output))
    shown = capsys.readouterr().out
    written = output.read_text(encoding="utf-8")
    user_passwords = [line.split("\t")[2] for line in written.splitlines() if "\t" in line]
    assert len(user_passwords) == len(Role.values)
    for line in written.splitlines():
        if "\t" in line:
            role, email, password = line.split("\t")
            assert User.objects.get(email=email).check_password(password)
            assert email in shown
            assert password not in shown
    assert str(output) in shown


@override_settings(DEBUG=False)
def test_commande_refusee_hors_developpement(tmp_path):
    before = counts()
    with pytest.raises(CommandError, match="DEBUG"):
        call_command("load_demo", output=str(tmp_path / "ids.txt"))
    assert counts() == before
    assert not (tmp_path / "ids.txt").exists()


@override_settings(DEBUG=True)
def test_echec_d_ecriture_aucun_compte_cree(tmp_path, monkeypatch):
    """Sans fichier, les mots de passe seraient perdus : tout est annulé."""

    def fail(*args, **kwargs):
        raise OSError("disque plein")

    monkeypatch.setattr("apps.demo.management.commands.load_demo.append_credentials", fail)
    before = counts()
    with pytest.raises(CommandError, match="disque plein"):
        call_command("load_demo", output=str(tmp_path / "ids.txt"))
    assert counts() == before


@override_settings(DEBUG=True)
def test_commande_refuse_un_fichier_versionnable():
    before = counts()
    with pytest.raises(CommandError, match="demo_credentials.txt"):
        call_command("load_demo", output=str(Path(settings.BASE_DIR) / "ids.txt"))
    assert counts() == before


def test_dates_relatives_au_jour_du_chargement():
    result = builder.build(today=timezone.localdate())
    measures = SecurityMeasure.objects.filter(organization=result.organization)
    today = timezone.localdate()
    assert any(m.due_date < today for m in measures)
    assert any(m.due_date > today for m in measures)
