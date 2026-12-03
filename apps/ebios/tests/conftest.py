"""Fixtures de l'atelier 1 : une étude et un petit jeu d'éléments cohérent."""

import pytest

from apps.ebios import services
from apps.ebios.kinds import KINDS
from apps.ebios.models import AssetType, BusinessValueNature, SecurityCriterion
from apps.organizations.models import Role
from apps.risk_core import services as study_services


@pytest.fixture
def manager(org_a):
    return org_a[1][Role.RISK_MANAGER]


@pytest.fixture
def rssi(org_a):
    return org_a[1][Role.RSSI]


@pytest.fixture
def study(manager):
    return study_services.create_study(actor=manager, name="Étude urgences")


def add(actor, study, slug, **data):
    """Raccourci : ajoute un élément via le service (comme le ferait l'interface)."""
    return services.create_item(actor=actor, study=study, kind=KINDS[slug], data=data)


@pytest.fixture
def workshop(manager, study):
    """Atelier 1 complet : une mission, une valeur métier, un bien support, etc."""
    mission = add(manager, study, "missions", name="Prendre en charge les urgences", description="")
    value = add(
        manager,
        study,
        "valeurs-metier",
        name="Dossier patient",
        nature=BusinessValueNature.INFORMATION,
        owner="Direction des soins",
        mission=mission,
        description="",
    )
    asset = add(
        manager,
        study,
        "biens-supports",
        name="Serveur DPI",
        asset_type=AssetType.HARDWARE,
        owner="DSI",
        business_values=[value],
        description="",
    )
    event = add(
        manager,
        study,
        "evenements-redoutes",
        business_value=value,
        criterion=SecurityCriterion.AVAILABILITY,
        description="Indisponibilité du dossier patient plus de 4 h",
        impact_categories=["HUMAN", "MISSIONS"],
        impacts="Retard de prise en charge",
        gravity=4,
    )
    baseline = add(
        manager,
        study,
        "socle",
        name="ISO/IEC 27001:2022",
        baseline_type="STANDARD",
        application_status="PARTIAL",
        gaps="Gestion des accès à revoir",
    )
    return {
        "mission": mission,
        "value": value,
        "asset": asset,
        "event": event,
        "baseline": baseline,
    }
