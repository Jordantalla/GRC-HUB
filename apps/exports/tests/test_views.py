"""Téléchargement des livrables : contenu, droits, cloisonnement, traçabilité."""

import pytest
from django.urls import reverse

from apps.audit_log.models import AuditAction, AuditEvent
from apps.compliance import services as compliance_services
from apps.compliance import soa
from apps.compliance.models import Framework
from apps.organizations.models import Role
from apps.risk_core import services as study_services

from .conftest import pdf_text, word_text

pytestmark = pytest.mark.django_db


def register_url(study, fmt="pdf"):
    return reverse(
        "exports:risk_register",
        kwargs={"org_id": study.organization_id, "study_id": study.id, "fmt": fmt},
    )


def soa_url(version, fmt="pdf", number=None):
    return reverse(
        "exports:soa_version",
        kwargs={
            "org_id": version.organization_id,
            "assessment_id": version.assessment_id,
            "number": number or version.number,
            "fmt": fmt,
        },
    )


def login(client, org_fixture, role):
    membership = org_fixture[1][role]
    client.force_login(membership.user)
    return membership


class TestRegistre:
    def test_pdf(self, client, org_a, study):
        login(client, org_a, Role.READER)
        response = client.get(register_url(study))
        assert response.status_code == 200
        assert response["Content-Type"] == "application/pdf"
        assert response["Content-Disposition"] == (
            'attachment; filename="registre-des-risques-etude-si-clinique-v1.pdf"'
        )
        text = pdf_text(response.content)
        assert "Registre des risques" in text and "R1" in text and "R2" in text
        assert "Rançongiciel — serveur >= 2" in text
        assert "Document de travail" in text  # étude non validée

    def test_word(self, client, org_a, study):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.get(register_url(study, "word"))
        assert response.status_code == 200
        assert response["Content-Disposition"].endswith('v1.docx"')
        text = word_text(response.content)
        assert "Étude « SI clinique » (version 1)" in text
        assert "Réduire\nSauvegardes hors ligne" in text
        assert "G2 V2 — Modéré\nAprès sauvegardes" in text
        assert "Critique : 1" in text and "Faible : 1" in text

    def test_etude_validee(self, client, org_a, manager, rssi, study):
        study_services.start_study(actor=manager, study=study)
        study_services.validate_study(actor=rssi, study=study)
        login(client, org_a, Role.READER)
        text = word_text(client.get(register_url(study, "word")).content)
        assert "Validée le" in text and "Document de travail" not in text

    def test_registre_vide(self, client, org_a, manager):
        empty = study_services.create_study(actor=manager, name="Vide")
        login(client, org_a, Role.READER)
        text = word_text(client.get(register_url(empty, "word")).content)
        assert "aucun risque" in text

    def test_caracteres_de_controle_sans_echec(self, client, org_a, manager, study):
        """Un texte copié-collé avec un caractère de contrôle ne casse pas le Word."""
        risk = study.risks.get(number=2)
        study_services.update_risk(
            actor=manager, study=study, risk=risk, data={"owner": "Équipe\x0bsoins"}
        )
        login(client, org_a, Role.READER)
        assert "Équipesoins" in word_text(client.get(register_url(study, "word")).content)


class TestSoA:
    def test_pdf_et_word(self, client, org_a, soa_version):
        login(client, org_a, Role.READER)
        response = client.get(soa_url(soa_version))
        assert response.status_code == 200
        text = pdf_text(response.content)
        assert "Déclaration d'applicabilité" in text and soa_version.digest in text
        word = word_text(client.get(soa_url(soa_version, "word")).content)
        assert "Hébergement externalisé" in word and "Revue de direction" in word
        assert "applicables : 92 ; exclues : 1" in word
        assert "A.5.1" in word and "9.3.1" not in word  # annexe A seulement
        assert "Mesures de l'annexe A —" in word

    def test_contenu_altere_refuse(self, client, org_a, soa_version, monkeypatch):
        monkeypatch.setattr(soa, "digest", lambda snapshot: "0" * 64)
        login(client, org_a, Role.READER)
        response = client.get(soa_url(soa_version), follow=True)
        assert response.redirect_chain and "Export refusé" in response.content.decode()
        assert not AuditEvent.objects.filter(action=AuditAction.DELIVERABLE_EXPORTED).exists()

    def test_version_inconnue_404(self, client, org_a, soa_version):
        login(client, org_a, Role.READER)
        assert client.get(soa_url(soa_version, number=99)).status_code == 404

    def test_referentiel_sans_soa_404(self, client, org_a, manager, soa_version):
        nis2 = compliance_services.create_assessment(
            actor=manager, data={"framework": Framework.objects.get(code="NIS2"), "name": "N"}
        )
        login(client, org_a, Role.READER)
        url = reverse(
            "exports:soa_version",
            kwargs={"org_id": org_a[0].id, "assessment_id": nis2.id, "number": 1, "fmt": "pdf"},
        )
        assert client.get(url).status_code == 404


class TestDroitsEtCloisonnement:
    @pytest.mark.parametrize(
        ("role", "status"),
        [
            (Role.RSSI, 200),
            (Role.RISK_MANAGER, 200),
            (Role.READER, 200),
            (Role.CONTRIBUTOR, 403),
            (Role.AUDITOR, 403),
        ],
    )
    def test_matrice_de_permissions(self, client, org_a, study, soa_version, role, status):
        login(client, org_a, role)
        assert client.get(register_url(study)).status_code == status
        assert client.get(soa_url(soa_version)).status_code == status

    def test_autre_organisation_404(self, client, org_b, study, soa_version):
        login(client, org_b, Role.RSSI)
        assert client.get(register_url(study)).status_code == 404
        assert client.get(soa_url(soa_version)).status_code == 404

    def test_anonyme_redirige(self, client, study):
        response = client.get(register_url(study))
        assert response.status_code == 302 and "/comptes/login/" in response["Location"]

    @pytest.mark.parametrize("fmt", ["xlsx", "PDF", "html"])
    def test_format_inconnu_404(self, client, org_a, study, fmt):
        login(client, org_a, Role.READER)
        assert client.get(register_url(study, fmt)).status_code == 404

    def test_get_seulement(self, client, org_a, study):
        login(client, org_a, Role.READER)
        assert client.post(register_url(study)).status_code == 405


def test_le_controle_d_acces_passe_avant_la_vue():
    """Garde-fou MRO : le dispatch du mixin d'accès doit précéder celui de View."""
    from django.views import View

    from apps.exports.views import RiskRegisterExportView, SoAVersionExportView
    from apps.organizations.access import OrganizationAccessMixin

    for view in (RiskRegisterExportView, SoAVersionExportView):
        mro = view.__mro__
        assert mro.index(OrganizationAccessMixin) < mro.index(View)


class TestTraceEtEntetes:
    def test_chaque_export_est_trace(self, client, org_a, study, soa_version):
        reader = login(client, org_a, Role.READER)
        client.get(register_url(study, "word"))
        client.get(soa_url(soa_version))
        events = AuditEvent.objects.filter(action=AuditAction.DELIVERABLE_EXPORTED).order_by(
            "sequence"
        )
        assert [(e.changes["livrable"], e.changes["format"]) for e in events] == [
            ("Registre des risques", "Word"),
            ("Déclaration d'applicabilité", "PDF"),
        ]
        assert {e.actor_id for e in events} == {reader.user_id}
        assert events[0].target_id == str(study.pk)
        assert events[1].target_id == str(soa_version.pk)

    def test_entetes_de_securite(self, client, org_a, study):
        login(client, org_a, Role.READER)
        response = client.get(register_url(study))
        assert response["Cache-Control"] == "private, no-store"
        assert response["Content-Security-Policy"] == "default-src 'none'; sandbox"
        assert response["X-Content-Type-Options"] == "nosniff"


class TestBoutons:
    def test_boutons_selon_le_role(self, client, org_a, study, soa_version):
        register_page = reverse(
            "risk_core:register", kwargs={"org_id": org_a[0].id, "study_id": study.id}
        )
        version_page = reverse(
            "compliance:soa_version",
            kwargs={
                "org_id": org_a[0].id,
                "assessment_id": soa_version.assessment_id,
                "number": soa_version.number,
            },
        )
        login(client, org_a, Role.READER)
        assert register_url(study) in client.get(register_page).content.decode()
        assert soa_url(soa_version, "word") in client.get(version_page).content.decode()
        login(client, org_a, Role.CONTRIBUTOR)
        assert "Exporter en PDF" not in client.get(register_page).content.decode()


class TestEnAnglais:
    """Étape 17d : registre et SoA dans la langue de la personne qui exporte."""

    @staticmethod
    def english_login(client, org_fixture, role):
        user = org_fixture[1][role].user
        user.language = "en"
        user.save(update_fields=["language"])
        client.force_login(user)

    def test_registre(self, client, org_a, study):
        self.english_login(client, org_a, Role.READER)
        response = client.get(register_url(study))
        assert (
            'filename="risk-register-etude-si-clinique-v1.pdf"' in response["Content-Disposition"]
        )
        text = pdf_text(response.content)
        assert "Risk register" in text and "Residual risk" in text
        assert "Working document" in text  # étude non validée
        assert "Étude « SI clinique »" in text  # nom saisi : jamais traduit

    def test_soa_libelles_traduits_empreinte_inchangee(self, client, org_a, soa_version):
        """Le contenu figé enregistre des codes : seuls leurs libellés changent de langue."""
        self.english_login(client, org_a, Role.READER)
        text = pdf_text(client.get(soa_url(soa_version)).content)
        assert "Statement of applicability" in text
        assert "Content verified as identical to the validated version." in text
        assert "applicable: 92; excluded: 1" in text
        assert soa_version.digest in text
