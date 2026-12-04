"""Fixtures MEHARI : une étude conduite selon MEHARI et un scénario type."""

import pytest

from apps.mehari import services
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
    return study_services.create_study(actor=manager, name="Étude MEHARI", method="MEHARI")


def scenario_data(**overrides):
    data = {
        "name": "Vol d'un portable de consultation",
        "asset": "Portables des médecins",
        "criterion": "CONFIDENTIALITY",
        "description": "",
        "natural_exposure": 4,
        "intrinsic_impact": 3,
        "dissuasion": None,
        "prevention": 4,  # chiffrement du disque : -2
        "confinement": None,
        "palliation": None,
        "recovery": 3,  # sauvegardes : -1
        "existing_measures": "Chiffrement intégral des disques, sauvegarde quotidienne.",
    }
    data.update(overrides)
    return data


@pytest.fixture
def scenario(manager, study):
    return services.create_scenario(actor=manager, study=study, data=scenario_data())
