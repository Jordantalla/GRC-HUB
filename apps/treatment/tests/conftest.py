"""Fixtures partagées : étude EBIOS et vrai risque dans le registre."""

import pytest

from apps.ebios import services as ebios_services
from apps.ebios.tests.conftest import (  # noqa: F401
    add,
    manager,
    rssi,
    strategic,
    study,
    workshop,
)
from apps.organizations.models import Role
from apps.risk_core.models import Risk


@pytest.fixture
def contributor(org_a):
    return org_a[1][Role.CONTRIBUTOR]


@pytest.fixture
def risk(manager, study, strategic):  # noqa: F811 (fixtures pytest)
    add(
        manager, study, "scenarios-operationnels", name="Hameçonnage",
        strategic_scenario=strategic["scenario"], operating_mode="Courriel piégé",
        supporting_assets=[], likelihood=3, likelihood_justification="Fréquent",
    )  # fmt: skip
    ebios_services.sync_register(actor=manager, study=study)
    return Risk.objects.get(study=study)
