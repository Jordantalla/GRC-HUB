"""Socle de sécurité relié au module Conformité (EF-20 CA3)."""

import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from apps.audit_log.models import AuditAction, AuditEvent
from apps.compliance import services as compliance_services
from apps.compliance.models import ComplianceStatus, Framework, RequirementAssessment
from apps.ebios import services
from apps.ebios.forms import SecurityBaselineForm
from apps.ebios.kinds import KINDS
from apps.ebios.models import SecurityBaselineItem
from apps.ebios.workshop1 import workshop1_content
from apps.organizations.models import Role
from apps.risk_core import services as study_services
from apps.risk_core.services import StudyError

pytestmark = pytest.mark.django_db
SOCLE = KINDS["socle"]


def new_assessment(actor, name="Évaluation NIS2"):
    return compliance_services.create_assessment(
        actor=actor, data={"framework": Framework.objects.get(code="NIS2"), "name": name}
    )


def assess(actor, assessment, ref, status):
    item = RequirementAssessment.objects.get(assessment=assessment, requirement__ref=ref)
    compliance_services.assess_requirement(actor=actor, item=item, data={"status": status})


def link(actor, study, item, assessment):
    return services.update_item(
        actor=actor, study=study, kind=SOCLE, item=item, data={"assessment": assessment}
    )


@pytest.fixture
def nis2_assessment(manager):
    assessment = new_assessment(manager)
    assess(manager, assessment, "21.2.a", ComplianceStatus.COMPLIANT)
    assess(manager, assessment, "21.2.b", ComplianceStatus.NON_COMPLIANT)
    assess(manager, assessment, "21.2.c", ComplianceStatus.PARTIAL)
    return assessment


@pytest.fixture
def baseline(workshop):
    return workshop["baseline"]


def w1_url(study):
    return reverse(
        "ebios:workshop1", kwargs={"org_id": study.organization_id, "study_id": study.id}
    )


# --------------------------------------------------------------------------- #
# Service                                                                     #
# --------------------------------------------------------------------------- #


def test_lien_enregistre_et_trace(manager, study, baseline, nis2_assessment):
    link(manager, study, baseline, nis2_assessment)
    baseline.refresh_from_db()
    assert baseline.assessment == nis2_assessment
    event = AuditEvent.objects.filter(action=AuditAction.WORKSHOP_ITEM_UPDATED).last()
    assert "évaluation de conformité" in str(event.changes)


def test_evaluation_d_une_autre_organisation_refusee(manager, study, baseline, org_b):
    foreign = new_assessment(org_b[1][Role.RSSI], name="Évaluation B")
    with pytest.raises(PermissionDenied):
        link(manager, study, baseline, foreign)
    baseline.refresh_from_db()
    assert baseline.assessment is None


def test_creation_avec_evaluation_d_une_autre_organisation_refusee(manager, study, org_b):
    foreign = new_assessment(org_b[1][Role.RSSI], name="Évaluation B")
    data = {
        "name": "NIS2",
        "baseline_type": "REGULATION",
        "application_status": "PARTIAL",
        "gaps": "",
        "assessment": foreign,
    }
    with pytest.raises(PermissionDenied):
        services.create_item(actor=manager, study=study, kind=SOCLE, data=data)
    assert not SecurityBaselineItem.objects.filter(name="NIS2").exists()


def test_evaluation_archivee_refusee_pour_un_nouveau_lien(manager, study, baseline):
    archived = new_assessment(manager)
    compliance_services.set_archived(actor=manager, assessment=archived, archived=True)
    with pytest.raises(StudyError, match="archivée"):
        link(manager, study, baseline, archived)


def test_lien_existant_conserve_apres_archivage(manager, study, baseline, nis2_assessment):
    link(manager, study, baseline, nis2_assessment)
    compliance_services.set_archived(actor=manager, assessment=nis2_assessment, archived=True)
    baseline.refresh_from_db()
    # Le formulaire renvoie TOUS les champs, dont l'évaluation déjà liée (archivée) :
    # modifier les écarts reste possible, le lien existant n'est pas remis en cause.
    services.update_item(
        actor=manager,
        study=study,
        kind=SOCLE,
        item=baseline,
        data={"gaps": "Mis à jour", "assessment": nis2_assessment},
    )
    baseline.refresh_from_db()
    assert baseline.assessment == nis2_assessment


def test_lien_retire(manager, study, baseline, nis2_assessment):
    link(manager, study, baseline, nis2_assessment)
    baseline.refresh_from_db()
    link(manager, study, baseline, None)
    baseline.refresh_from_db()
    assert baseline.assessment is None


def test_lien_copie_dans_la_nouvelle_version(manager, rssi, study, baseline, nis2_assessment):
    link(manager, study, baseline, nis2_assessment)
    study_services.start_study(actor=manager, study=study)
    study_services.validate_study(actor=rssi, study=study)
    v2 = study_services.create_new_version(actor=manager, study=study)
    assert SecurityBaselineItem.objects.get(study=v2).assessment == nis2_assessment


# --------------------------------------------------------------------------- #
# Formulaire                                                                  #
# --------------------------------------------------------------------------- #


def test_formulaire_limite_aux_evaluations_actives_de_l_organisation(
    manager, study, baseline, nis2_assessment, org_b
):
    new_assessment(org_b[1][Role.RSSI], name="Évaluation B")
    archived = new_assessment(manager, name="Ancienne")
    compliance_services.set_archived(actor=manager, assessment=archived, archived=True)
    form = SecurityBaselineForm(study=study)
    assert list(form.fields["assessment"].queryset) == [nis2_assessment]


def test_formulaire_garde_l_evaluation_liee_meme_archivee(
    manager, study, baseline, nis2_assessment
):
    link(manager, study, baseline, nis2_assessment)
    compliance_services.set_archived(actor=manager, assessment=nis2_assessment, archived=True)
    baseline.refresh_from_db()
    form = SecurityBaselineForm(study=study, instance=baseline)
    assert nis2_assessment in form.fields["assessment"].queryset


def test_identifiant_force_d_une_autre_organisation_refuse(client, org_a, org_b, study):
    foreign = new_assessment(org_b[1][Role.RSSI], name="Évaluation B")
    client.force_login(org_a[1][Role.RISK_MANAGER].user)
    url = reverse(
        "ebios:item_create",
        kwargs={"org_id": study.organization_id, "study_id": study.id, "kind": "socle"},
    )
    response = client.post(
        url,
        {
            "name": "NIS2",
            "baseline_type": "REGULATION",
            "application_status": "PARTIAL",
            "assessment": str(foreign.pk),
        },
    )
    assert response.status_code == 200  # formulaire réaffiché avec une erreur
    assert not SecurityBaselineItem.objects.filter(name="NIS2").exists()


# --------------------------------------------------------------------------- #
# Affichage dans l'atelier 1                                                  #
# --------------------------------------------------------------------------- #


def test_taux_et_ecarts_calcules(manager, study, baseline, nis2_assessment):
    link(manager, study, baseline, nis2_assessment)
    (item,) = workshop1_content(study)["baseline"]
    # 10 exigences : 1 conforme + 1 partielle (0,5) = 1,5 / 10.
    assert item.rate_text == "15 %"
    assert item.gap_count == 2  # non conforme + partiellement conforme
    assert item.compliance.assessed == 3


def test_evaluation_d_une_autre_organisation_jamais_affichee(study, baseline, org_b):
    """Défense en profondeur : même un lien forcé en base n'est pas affiché."""
    foreign = new_assessment(org_b[1][Role.RSSI], name="Évaluation B")
    SecurityBaselineItem.objects.filter(pk=baseline.pk).update(assessment=foreign)
    (item,) = workshop1_content(study)["baseline"]
    assert item.compliance is None


def test_page_atelier_1(client, org_a, manager, study, baseline, nis2_assessment):
    link(manager, study, baseline, nis2_assessment)
    client.force_login(org_a[1][Role.READER].user)
    html = client.get(w1_url(study)).content.decode()
    detail = reverse(
        "compliance:detail",
        kwargs={"org_id": study.organization_id, "assessment_id": nis2_assessment.pk},
    )
    assert f'href="{detail}"' in html
    assert "15 %" in html
    assert "2 exigences en écart" in html


def test_page_atelier_1_sans_lien(client, org_a, study, baseline):
    client.force_login(org_a[1][Role.READER].user)
    assert "Non reliée" in client.get(w1_url(study)).content.decode()


def test_nombre_de_requetes_fixe(
    client, org_a, manager, study, baseline, nis2_assessment, django_assert_max_num_queries
):
    link(manager, study, baseline, nis2_assessment)
    for number in range(3):
        other = new_assessment(manager, name=f"Évaluation {number}")
        services.create_item(
            actor=manager,
            study=study,
            kind=SOCLE,
            data={
                "name": f"Référentiel {number}",
                "baseline_type": "STANDARD",
                "application_status": "APPLIED",
                "gaps": "",
                "assessment": other,
            },
        )
    client.force_login(org_a[1][Role.READER].user)
    with django_assert_max_num_queries(25):
        assert client.get(w1_url(study)).status_code == 200
