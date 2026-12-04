"""
Construction du jeu de démonstration (EF-60 CA1).

Tout passe par les SERVICES de l'application, avec le rôle qui ferait l'action dans la
réalité (le risk manager mène l'étude, le RSSI valide et accepte, le contributeur met à
jour sa mesure). Conséquences :
- les règles métier sont appliquées (une donnée de démonstration incohérente échoue) ;
- chaque action laisse sa trace dans le journal d'audit chaîné, comme en vrai.

L'appelant fournit la transaction : en cas d'erreur, rien n'est créé (pas de demi-jeu).
"""

import datetime
from dataclasses import dataclass, field

from apps.accounts.models import User
from apps.accounts.services import create_user
from apps.audits import services as audit_services
from apps.compliance import services as compliance_services
from apps.compliance.models import Framework, RequirementAssessment
from apps.ebios import services as ebios_services
from apps.ebios.kinds import KINDS
from apps.ebios.models import SecurityBaselineItem, StrategicScenario
from apps.indicators import services as indicator_services
from apps.mehari import services as mehari_services
from apps.organizations import services as org_services
from apps.organizations.models import Membership, Organization, Role
from apps.risk_core import services as study_services
from apps.risk_core.models import RiskStudy
from apps.treatment import services as treatment_services
from apps.treatment.models import MeasureStatus

from . import content
from .credentials import Credential, generate_password


class DemoError(Exception):
    """Le jeu ne peut pas être chargé ; le message est destiné à l'utilisateur."""


@dataclass
class DemoResult:
    organization: Organization
    study: RiskStudy
    credentials: list[Credential] = field(default_factory=list)


def demo_emails() -> list[str]:
    return [f"{local}@{content.EMAIL_DOMAIN}" for _, local, _ in content.ACCOUNTS]


def check_absent() -> None:
    """Refuse un second chargement : on ne complète ni n'écrase jamais un jeu existant."""
    if Organization.objects.filter(name=content.ORGANIZATION["name"]).exists():
        raise DemoError("L'organisation de démonstration existe déjà.")
    taken = User.objects.filter(email__in=demo_emails()).values_list("email", flat=True)
    if taken:
        raise DemoError(f"Ces comptes de démonstration existent déjà : {', '.join(taken)}.")


def build(*, today: datetime.date) -> DemoResult:
    """Crée l'organisation fictive et tout son contenu. À appeler dans une transaction."""
    check_absent()
    members, credentials = _accounts()
    study = _study(members)
    risks = _risks(members, study)
    measures = _measures(members, risks, today)
    _accept(members, risks, today)
    assessments = {"iso": _iso(members, measures), "nis2": _nis2(members, measures)}
    _link_baseline(members[Role.RISK_MANAGER], study, assessments)
    _audits(members, assessments, today)
    _mehari(members)
    # Validation en dernier : l'étude validée est figée (RM-8).
    study = study_services.validate_study(actor=members[Role.RSSI], study=study)
    # Premier relevé mensuel des indicateurs (EF-91) : les suivants s'ajouteront chaque mois.
    indicator_services.record_snapshot(actor=members[Role.RSSI])
    return DemoResult(organization=members[Role.RSSI].organization, study=study,
                      credentials=credentials)  # fmt: skip


# --------------------------------------------------------------------------- #
# Organisation et comptes (CA2)                                               #
# --------------------------------------------------------------------------- #


def _accounts():
    users, credentials = {}, []
    for role, local, full_name in content.ACCOUNTS:
        email = f"{local}@{content.EMAIL_DOMAIN}"
        user = User(email=email, full_name=full_name)
        password = generate_password(user)
        users[role] = create_user(
            email=email, password=password, full_name=full_name, email_verified=True
        )
        credentials.append(Credential(role=role, email=email, password=password))

    organization = org_services.create_organization(
        first_rssi=users[Role.RSSI], created_by=users[Role.RSSI], **content.ORGANIZATION
    )
    rssi = Membership.objects.get(user=users[Role.RSSI], organization=organization)
    members = {Role.RSSI: rssi}
    for role, user in users.items():
        if role != Role.RSSI:
            members[role] = org_services.add_member(actor=rssi, email=user.email, role=role)
    return members, credentials


# --------------------------------------------------------------------------- #
# Étude EBIOS RM (ateliers 1 à 5)                                             #
# --------------------------------------------------------------------------- #


def _resolve(data: dict, refs: dict) -> dict:
    """Remplace les clés courtes (« dossier »...) par les objets déjà créés."""
    resolved = dict(data)
    for name, created in refs.items():
        if name in resolved:
            value = resolved[name]
            resolved[name] = [created[k] for k in value] if isinstance(value, list) else (
                created[value]
            )  # fmt: skip
    return resolved


def _create_all(actor, study, slug: str, items: dict, refs: dict | None = None) -> dict:
    return {
        key: ebios_services.create_item(
            actor=actor, study=study, kind=KINDS[slug], data=_resolve(data, refs or {})
        )
        for key, data in items.items()
    }


def _study(members) -> RiskStudy:
    manager = members[Role.RISK_MANAGER]
    study = study_services.create_study(actor=manager, **content.STUDY)
    study = study_services.start_study(actor=manager, study=study)

    missions = _create_all(manager, study, "missions", content.MISSIONS)
    values = _create_all(
        manager, study, "valeurs-metier", content.BUSINESS_VALUES, {"mission": missions}
    )
    assets = _create_all(
        manager, study, "biens-supports", content.SUPPORTING_ASSETS, {"business_values": values}
    )
    events = _create_all(
        manager, study, "evenements-redoutes", content.FEARED_EVENTS, {"business_value": values}
    )
    _create_all(manager, study, "socle", dict(enumerate(content.BASELINE)))
    pairs = _create_all(manager, study, "sources-de-risque", content.RISK_ORIGIN_PAIRS)
    stakeholders = _create_all(manager, study, "parties-prenantes", content.STAKEHOLDERS)
    scenarios = _create_all(
        manager,
        study,
        "scenarios-strategiques",
        content.STRATEGIC_SCENARIOS,
        {"risk_origin_pair": pairs, "feared_event": events, "stakeholders": stakeholders},
    )
    _create_all(
        manager,
        study,
        "scenarios-operationnels",
        dict(enumerate(content.OPERATIONAL_SCENARIOS)),
        {"strategic_scenario": scenarios, "supporting_assets": assets},
    )
    ebios_services.sync_register(actor=manager, study=study)
    return study


def _mehari(members) -> RiskStudy:
    """Seconde étude, selon MEHARI, laissée EN COURS (le registre se remplit seul)."""
    manager = members[Role.RISK_MANAGER]
    study = study_services.create_study(actor=manager, **content.MEHARI_STUDY)
    study = study_services.start_study(actor=manager, study=study)
    for data in content.MEHARI_SCENARIOS:
        mehari_services.create_scenario(actor=manager, study=study, data=dict(data))
    return study


def _risks(members, study: RiskStudy) -> dict:
    """Décisions de l'atelier 5 ; renvoie les risques par clé de scénario stratégique."""
    manager = members[Role.RISK_MANAGER]
    names = {data["name"]: key for key, data in content.STRATEGIC_SCENARIOS.items()}
    risks = {}
    for scenario in StrategicScenario.objects.filter(study=study).select_related("risk"):
        key = names[scenario.name]
        risks[key] = study_services.update_risk(
            actor=manager, study=study, risk=scenario.risk, data=content.RISK_DECISIONS[key]
        )
    return risks


# --------------------------------------------------------------------------- #
# Plan de traitement                                                          #
# --------------------------------------------------------------------------- #


def _measures(members, risks: dict, today: datetime.date) -> dict:
    manager = members[Role.RISK_MANAGER]
    measures = {}
    for key, spec in content.MEASURES.items():
        data = {k: v for k, v in spec.items() if k not in ("owner", "due_in_days", "risks")}
        data["owner"] = members[spec["owner"]]
        data["due_date"] = today + datetime.timedelta(days=spec["due_in_days"])
        data["risks"] = [risks[k] for k in spec["risks"]]
        measures[key] = treatment_services.create_measure(actor=manager, data=data)

    update = content.CONTRIBUTOR_UPDATE
    measures[update["measure"]] = treatment_services.update_progress(
        actor=members[Role.CONTRIBUTOR], measure=measures[update["measure"]], data=update["data"]
    )
    return measures


def _accept(members, risks: dict, today: datetime.date) -> None:
    spec = content.ACCEPTANCE
    treatment_services.accept_risk(
        actor=members[Role.RSSI],
        risk=risks[spec["risk"]],
        data={
            "review_date": today + datetime.timedelta(days=spec["review_in_days"]),
            "comment": spec["comment"],
        },
    )


# --------------------------------------------------------------------------- #
# Conformité                                                                  #
# --------------------------------------------------------------------------- #


def _assessment(manager, spec: dict):
    framework = Framework.objects.filter(code=spec["framework"]).order_by("-version").first()
    if framework is None:
        raise DemoError(
            f"Référentiel {spec['framework']} absent : lancez d'abord « load_referentials »."
        )
    data = {**spec, "framework": framework}
    return compliance_services.create_assessment(actor=manager, data=data)


def _assess(
    manager,
    assessment,
    specs: dict,
    measures: dict,
    default: dict | None,
    mandatory_default: dict | None = None,
) -> None:
    """`mandatory_default` : valeur par défaut des clauses obligatoires (EF-43)."""
    items = {item.requirement.ref: item for item in assessment.items.select_related("requirement")}
    unknown = set(specs) - set(items)
    if unknown:  # le contenu ne correspond plus au référentiel chargé
        raise DemoError(f"Exigences inconnues dans le jeu de démonstration : {sorted(unknown)}.")
    for ref, item in items.items():
        fallback = mandatory_default if item.requirement.mandatory else default
        spec = specs.get(ref, fallback)
        if spec is None:
            continue  # laissée « non évaluée »
        data = dict(spec)
        if "measures" in data:
            data["measures"] = [measures[k] for k in data["measures"]]
        compliance_services.assess_requirement(actor=manager, item=item, data=data)


def _iso(members, measures: dict):
    manager = members[Role.RISK_MANAGER]
    assessment = _assessment(manager, content.ISO_ASSESSMENT)
    _assess(
        manager,
        assessment,
        {**content.ISO_CLAUSE_EXCEPTIONS, **content.ISO_EXCEPTIONS},
        measures,
        content.ISO_DEFAULT,
        content.ISO_CLAUSE_DEFAULT,
    )
    compliance_services.validate_soa(
        actor=members[Role.RSSI], assessment=assessment, data={"comment": content.SOA_COMMENT}
    )
    return assessment


def _nis2(members, measures: dict):
    manager = members[Role.RISK_MANAGER]
    assessment = _assessment(manager, content.NIS2_ASSESSMENT)
    _assess(manager, assessment, content.NIS2_ITEMS, measures, None)
    return assessment


def _link_baseline(manager, study: RiskStudy, assessments: dict) -> None:
    """Relie le socle de sécurité de l'atelier 1 aux évaluations (EF-20 CA3)."""
    kind = KINDS["socle"]
    for item in SecurityBaselineItem.objects.filter(study=study, name__in=content.BASELINE_LINKS):
        ebios_services.update_item(
            actor=manager,
            study=study,
            kind=kind,
            item=item,
            data={"assessment": assessments[content.BASELINE_LINKS[item.name]]},
        )


# --------------------------------------------------------------------------- #
# Audits (V2)                                                                 #
# --------------------------------------------------------------------------- #


def _audits(members, assessments: dict, today: datetime.date) -> None:
    """Campagnes menées par l'auditeur : une clôturée avec ses constats, une planifiée."""
    auditor = members[Role.AUDITOR]
    for spec in content.AUDIT_CAMPAIGNS:
        assessment = assessments[spec["assessment"]] if spec["assessment"] else None
        campaign = audit_services.create_campaign(
            actor=auditor,
            data={
                "name": spec["name"],
                "audit_type": spec["audit_type"],
                "scope": spec["scope"],
                "objectives": spec["objectives"],
                "assessment": assessment,
                "lead_auditor": auditor,
                "planned_start": today + datetime.timedelta(days=spec["start_in_days"]),
                "planned_end": today + datetime.timedelta(days=spec["end_in_days"]),
            },
        )
        if not spec["findings"]:
            continue  # campagne seulement planifiée
        campaign = audit_services.start_campaign(actor=auditor, campaign=campaign)
        follow_ups = []
        for finding in spec["findings"]:
            data = dict(finding)
            follow_up = data.pop("follow_up", None)
            if "requirement" in data:
                data["requirement"] = _requirement(assessment, data["requirement"])
            created = audit_services.create_finding(actor=auditor, campaign=campaign, data=data)
            if follow_up:
                follow_ups.append((created, follow_up))
        audit_services.close_campaign(
            actor=auditor, campaign=campaign, data={"conclusion": spec["conclusion"]}
        )
        for finding, follow_up in follow_ups:  # le suivi continue après la clôture (RM-9)
            _follow_up(members, finding, follow_up)


def _follow_up(members, finding, spec: dict) -> None:
    """Risk manager : cause et mesure ; auditeur : vérification et clôture si réalisée."""
    manager, auditor = members[Role.RISK_MANAGER], members[Role.AUDITOR]
    measure = audit_services.create_measure_for_nonconformity(actor=manager, finding=finding)
    audit_services.define_corrective_action(
        actor=manager,
        finding=finding,
        data={"root_cause": spec["root_cause"], "measures": [measure]},
    )
    if spec["done"]:
        treatment_services.update_progress(
            actor=manager, measure=measure, data={"status": MeasureStatus.DONE}
        )
        audit_services.close_nonconformity(
            actor=auditor, finding=finding, data={"comment": spec["verification"]}
        )


def _requirement(assessment, ref: str) -> RequirementAssessment:
    item = RequirementAssessment.objects.filter(assessment=assessment, requirement__ref=ref)
    item = item.first()
    if item is None:
        raise DemoError(f"Exigence inconnue dans le jeu de démonstration : {ref}.")
    return item
