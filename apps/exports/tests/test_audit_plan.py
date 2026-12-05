"""Rapport de campagne d'audit (EF-81) et plan de traitement (EF-82) : contenu, droits, traces."""

import datetime
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit_log.models import AuditAction, AuditEvent
from apps.audits import services as audit_services
from apps.audits.tests.test_audits import add_finding, close, new_assessment, new_campaign
from apps.audits.tests.test_evidence import upload
from apps.audits.tests.test_nonconformities import define
from apps.compliance.models import RequirementAssessment
from apps.exports.views import AuditReportExportView, TreatmentPlanExportView
from apps.organizations.access import OrganizationAccessMixin
from apps.organizations.models import Role
from apps.treatment import services as treatment_services
from apps.treatment.models import SecurityMeasure

from .conftest import pdf_text, word_text

pytestmark = pytest.mark.django_db


def report_url(campaign, fmt="pdf"):
    return reverse(
        "exports:audit_report",
        kwargs={"org_id": campaign.organization_id, "campaign_id": campaign.id, "fmt": fmt},
    )


def plan_url(organization_id, fmt="pdf"):
    return reverse("exports:treatment_plan", kwargs={"org_id": organization_id, "fmt": fmt})


def login(client, org_fixture, role):
    membership = org_fixture[1][role]
    client.force_login(membership.user)
    return membership


@pytest.fixture
def auditor(org_a):
    return org_a[1][Role.AUDITOR]


def new_measure(manager, title, **extra):
    return treatment_services.create_measure(
        actor=manager,
        data={
            "title": title,
            "measure_type": "RESILIENCE",
            "owner": manager,
            "due_date": timezone.localdate() + datetime.timedelta(days=30),
            **extra,
        },
    )


@pytest.fixture
def campaign(auditor, manager):
    """
    Campagne en cours : C1 non-conformité (critère libre, action corrective M1),
    C2 observation (critère = exigence NIS2), C3 archivé, une preuve sur C1.
    """
    assessment = new_assessment(manager)
    campaign = audit_services.start_campaign(
        actor=auditor,
        campaign=new_campaign(auditor, assessment=assessment, objectives="Vérifier la PCA"),
    )
    nc = add_finding(auditor, campaign)
    define(manager, nc, [new_measure(manager, "Isoler les sauvegardes")])
    add_finding(
        auditor,
        campaign,
        finding_type="OBSERVATION",
        title="Revue des droits irrégulière",
        description="",
        criterion="",
        requirement=RequirementAssessment.objects.get(
            assessment=assessment, requirement__ref="21.2.a"
        ),
    )
    hidden = add_finding(auditor, campaign, finding_type="IMPROVEMENT", title="Constat retiré")
    audit_services.set_finding_archived(actor=auditor, finding=hidden, archived=True)
    audit_services.add_evidence(
        actor=auditor,
        campaign=campaign,
        data={"title": "Export de la console de sauvegarde", "finding": nc},
        upload=upload(),
    )
    return campaign


# --------------------------------------------------------------------------- #
# Rapport d'audit (EF-81)                                                     #
# --------------------------------------------------------------------------- #


class TestRapportAudit:
    def test_pdf(self, client, org_a, campaign):
        login(client, org_a, Role.AUDITOR)
        response = client.get(report_url(campaign))
        assert response.status_code == 200
        assert response["Content-Type"] == "application/pdf"
        assert response["Content-Disposition"] == (
            'attachment; filename="rapport-d-audit-audit-interne-2027.pdf"'
        )
        text = pdf_text(response.content)
        for expected in (
            "Rapport d'audit",
            "Audit interne 2027",
            "Vérifier la PCA",
            "Document de travail",  # campagne non clôturée
            "Non-conformité majeure : 1",
            "Sauvegardes non isolées",
            "Politique de sauvegarde §2",  # critère libre
            "21.2.a",  # critère = exigence de l'évaluation auditée
            "Suivi des non-conformités",
            "Procédure de sauvegarde absente",  # cause
            "M1 Isoler les sauvegardes",
        ):
            assert expected in text, expected
        assert "Constat retiré" not in text  # constat archivé exclu

    def test_word(self, client, org_a, campaign):
        login(client, org_a, Role.READER)
        response = client.get(report_url(campaign, "word"))
        assert response.status_code == 200
        assert response["Content-Disposition"].endswith('.docx"')
        text = word_text(response.content)
        assert "Sauvegardes non isolées" in text and "Revue des droits irrégulière" in text

    def test_campagne_cloturee(self, client, org_a, auditor, campaign):
        close(auditor, campaign, conclusion="Système de management globalement efficace")
        login(client, org_a, Role.RSSI)
        text = pdf_text(client.get(report_url(campaign)).content)
        assert "Système de management globalement efficace" in text
        assert "Clôturée le" in text
        assert "Document de travail" not in text

    def test_campagne_sans_constat(self, client, org_a, auditor):
        empty = new_campaign(auditor, name="Audit vide")
        login(client, org_a, Role.AUDITOR)
        text = pdf_text(client.get(report_url(empty)).content)
        assert "Aucun constat enregistré" in text
        assert "Suivi des non-conformités" not in text

    def test_preuves_listees_pour_qui_peut_les_telecharger(self, client, org_a, campaign):
        login(client, org_a, Role.AUDITOR)
        text = pdf_text(client.get(report_url(campaign)).content)
        evidence = campaign.evidence.get()
        assert "Export de la console de sauvegarde" in text
        assert evidence.sha256[:32] in text  # empreinte, pour vérifier le fichier conservé

    def test_preuves_comptees_seulement_pour_le_lecteur(self, client, org_a, campaign):
        """Comme sur la page : le lecteur ne voit pas les noms des preuves."""
        login(client, org_a, Role.READER)
        text = pdf_text(client.get(report_url(campaign)).content)
        assert "1 preuve jointe." in text
        assert "Export de la console de sauvegarde" not in text
        assert "rapport.pdf" not in text


class TestRapportAuditDroits:
    @pytest.mark.parametrize(
        ("role", "status"),
        [
            (Role.RSSI, 200),
            (Role.RISK_MANAGER, 200),
            (Role.AUDITOR, 200),  # permission dédiée (décision de l'étape 14)
            (Role.READER, 200),
            (Role.CONTRIBUTOR, 403),
        ],
    )
    def test_matrice(self, client, org_a, campaign, role, status):
        login(client, org_a, role)
        assert client.get(report_url(campaign)).status_code == status

    def test_autre_organisation_404(self, client, org_b, campaign):
        login(client, org_b, Role.RSSI)
        assert client.get(report_url(campaign)).status_code == 404

    def test_campagne_inconnue_404(self, client, org_a, campaign):
        login(client, org_a, Role.RSSI)
        url = reverse(
            "exports:audit_report",
            kwargs={
                "org_id": campaign.organization_id,
                "campaign_id": "00000000-0000-0000-0000-000000000000",
                "fmt": "pdf",
            },
        )
        assert client.get(url).status_code == 404

    def test_format_inconnu_404(self, client, org_a, campaign):
        login(client, org_a, Role.RSSI)
        assert client.get(report_url(campaign, "html")).status_code == 404

    def test_trace_au_journal(self, client, org_a, campaign):
        login(client, org_a, Role.AUDITOR)
        client.get(report_url(campaign, "word"))
        event = AuditEvent.objects.get(action=AuditAction.DELIVERABLE_EXPORTED)
        assert event.changes == {"livrable": "Rapport d'audit", "format": "Word"}
        assert event.target_repr == "Audit interne 2027"

    def test_boutons(self, client, org_a, campaign):
        page = reverse(
            "audits:detail", kwargs={"org_id": campaign.organization_id, "campaign_id": campaign.id}
        )
        login(client, org_a, Role.AUDITOR)
        assert report_url(campaign) in client.get(page).content.decode()
        login(client, org_a, Role.CONTRIBUTOR)
        assert report_url(campaign) not in client.get(page).content.decode()


# --------------------------------------------------------------------------- #
# Plan de traitement (EF-82)                                                  #
# --------------------------------------------------------------------------- #


@pytest.fixture
def plan(manager, org_a):
    """M1 chiffrée et en retard, M2 sans coût, M3 archivée."""
    late = new_measure(manager, "Chiffrer les portables", estimated_cost=Decimal("12500"))
    SecurityMeasure.objects.filter(pk=late.pk).update(
        due_date=timezone.localdate() - datetime.timedelta(days=3)
    )
    new_measure(manager, "Former les équipes")
    archived = new_measure(manager, "Mesure abandonnée en cours de route")
    treatment_services.set_archived(actor=manager, measure=archived, archived=True)
    return org_a[0]


class TestPlanDeTraitement:
    def test_pdf(self, client, org_a, plan):
        login(client, org_a, Role.READER)
        response = client.get(plan_url(plan.id))
        assert response.status_code == 200
        today = timezone.localdate()
        assert response["Content-Disposition"] == (
            f'attachment; filename="plan-de-traitement-{plan.name.lower().replace(" ", "-")}'
            f'-{today:%Y-%m-%d}.pdf"'
        )
        text = pdf_text(response.content)
        for expected in (
            "Plan de traitement des risques",
            "M1",
            "Chiffrer les portables",
            "Former les équipes",
            "En retard de 3 j",
            # Espaces insécables dans le texte ; fpdf2 les écrit comme des espaces simples,
            # mais sans coupure de ligne.
            "12 500,00 € (1 mesure chiffrée)",  # pluriel exact, pas de « (s) »
            "2 au total ; ouvertes : 2 ; en retard : 1",
        ):
            assert expected in text, expected
        assert "Mesure abandonnée en cours de route" not in text  # archivée exclue

    def test_word(self, client, org_a, plan):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.get(plan_url(plan.id, "word"))
        assert response.status_code == 200
        assert "Chiffrer les portables" in word_text(response.content)

    def test_risques_couverts(self, client, org_a, manager, study):
        risk = study.risks.get(number=1)
        new_measure(manager, "Sauvegardes hors ligne", risks=[risk])
        login(client, org_a, Role.RSSI)
        text = pdf_text(client.get(plan_url(study.organization_id)).content)
        assert "R1 — Étude « SI clinique » (v1)" in text

    def test_plan_vide(self, client, org_a):
        login(client, org_a, Role.RSSI)
        text = pdf_text(client.get(plan_url(org_a[0].id)).content)
        assert "aucune mesure" in text and "Non chiffré" in text

    @pytest.mark.parametrize(
        ("role", "status"),
        [
            (Role.RSSI, 200),
            (Role.RISK_MANAGER, 200),
            (Role.READER, 200),
            (Role.CONTRIBUTOR, 403),
            (Role.AUDITOR, 403),  # l'auditeur n'exporte que son rapport
        ],
    )
    def test_matrice(self, client, org_a, plan, role, status):
        login(client, org_a, role)
        assert client.get(plan_url(plan.id)).status_code == status

    def test_autre_organisation_404(self, client, org_b, plan):
        login(client, org_b, Role.RSSI)
        assert client.get(plan_url(plan.id)).status_code == 404

    def test_trace_au_journal(self, client, org_a, plan):
        login(client, org_a, Role.READER)
        client.get(plan_url(plan.id))
        event = AuditEvent.objects.get(action=AuditAction.DELIVERABLE_EXPORTED)
        assert event.changes == {"livrable": "Plan de traitement", "format": "PDF"}

    def test_boutons(self, client, org_a, plan):
        page = reverse("treatment:plan", kwargs={"org_id": plan.id})
        login(client, org_a, Role.READER)
        assert plan_url(plan.id) in client.get(page).content.decode()
        login(client, org_a, Role.AUDITOR)
        assert plan_url(plan.id) not in client.get(page).content.decode()


@pytest.mark.parametrize("view", [AuditReportExportView, TreatmentPlanExportView])
def test_le_controle_d_acces_passe_avant_la_vue(view):
    from django.views import View

    mro = view.__mro__
    assert mro.index(OrganizationAccessMixin) < mro.index(View)


# --------------------------------------------------------------------------- #
# Livrables en anglais (étape 17d)                                            #
# --------------------------------------------------------------------------- #


def english(org_fixture, role):
    membership = org_fixture[1][role]
    membership.user.language = "en"
    membership.user.save(update_fields=["language"])
    return membership


class TestLivrablesEnAnglais:
    """Le document suit la langue de la personne qui l'exporte ; les données ne changent pas."""

    def test_plan_pdf_en_anglais(self, client, org_a, plan):
        client.force_login(english(org_a, Role.READER).user)
        response = client.get(plan_url(plan.id))
        assert response["Content-Disposition"].startswith('attachment; filename="treatment-plan-')
        text = pdf_text(response.content)
        for expected in (
            "Risk treatment plan",
            "Chiffrer les portables",  # donnée saisie : jamais traduite
            "3 d overdue",
            "€12,500.00 (1 costed measure)",
            "2 in total; open: 2; overdue: 1",
            "generated on",
        ):
            assert expected in text, expected
        assert "Plan de traitement des risques" not in text and "généré le" not in text
        assert b"/Lang (en-GB)" in response.content  # langue déclarée (lecteurs d'écran)

    def test_plan_word_en_anglais(self, client, org_a, plan):
        import io

        from docx import Document as DocxDocument

        client.force_login(english(org_a, Role.READER).user)
        content = client.get(plan_url(plan.id, "word")).content
        assert "Risk treatment plan" in word_text(content)
        assert DocxDocument(io.BytesIO(content)).core_properties.language == "en-GB"

    def test_document_francais_declare_en_francais(self, client, org_a, plan):
        login(client, org_a, Role.READER)
        assert b"/Lang (fr-FR)" in client.get(plan_url(plan.id)).content

    def test_la_trace_reste_en_langue_de_reference(self, client, org_a, plan):
        client.force_login(english(org_a, Role.READER).user)
        client.get(plan_url(plan.id))
        event = AuditEvent.objects.get(action=AuditAction.DELIVERABLE_EXPORTED)
        assert event.changes == {"livrable": "Plan de traitement", "format": "PDF"}

    def test_rapport_d_audit_en_anglais(self, client, org_a, campaign):
        client.force_login(english(org_a, Role.READER).user)
        text = pdf_text(client.get(report_url(campaign)).content)
        assert "Audit report" in text and "Findings" in text
        assert "1 evidence item attached." in text
