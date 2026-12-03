"""Fixtures partagées : étude EBIOS avec un vrai risque au registre."""

from apps.ebios.tests.conftest import (  # noqa: F401
    add,
    manager,
    rssi,
    strategic,
    study,
    workshop,
)
from apps.treatment.tests.conftest import contributor, risk  # noqa: F401
