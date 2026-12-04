"""
Garde-fous de portabilité entre moteurs (SQLite, PostgreSQL, Oracle).

Sous Oracle, l'avertissement models.W036 (unicités conditionnelles non créées) est
rendu silencieux (config/settings/base.py) car les trois contraintes d'allauth sont
remplacées par des index Oracle. Ce test garantit que la liste reste exacte : une
nouvelle contrainte conditionnelle (mise à jour d'allauth ou code du projet) le fait
échouer, au lieu d'être silencieusement absente sous Oracle.
"""

from django.apps import apps
from django.db.models import UniqueConstraint

# Contraintes compensées par apps/accounts/migrations/0002_oracle_unicite_allauth.py
COMPENSATED_FOR_ORACLE = {
    ("account", "unique_primary_email"),
    ("account", "unique_verified_email"),
    ("mfa", "unique_authenticator_type"),
}


def test_unicites_conditionnelles_toutes_compensees_sous_oracle():
    conditional = {
        (model._meta.app_label, constraint.name)
        for model in apps.get_models()
        for constraint in model._meta.constraints
        if isinstance(constraint, UniqueConstraint) and constraint.condition is not None
    }
    assert conditional == COMPENSATED_FOR_ORACLE
