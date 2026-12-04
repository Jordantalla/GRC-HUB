"""
Oracle uniquement : unicités conditionnelles de django-allauth.

allauth déclare trois contraintes d'unicité CONDITIONNELLES (avertissement
models.W036 sous Oracle, qui ne les crée pas) :
- une seule adresse principale par utilisateur ;
- une adresse vérifiée n'appartient qu'à un seul compte ;
- un seul TOTP (et un seul jeu de codes de secours) par utilisateur.

Équivalent Oracle : un index UNIQUE sur une expression qui vaut NULL hors de la
condition. Oracle n'indexe pas une ligne dont toutes les valeurs de clé sont NULL :
seules les lignes concernées par la condition sont donc soumises à l'unicité.

Sous SQLite et PostgreSQL, allauth crée lui-même ces contraintes : rien à faire.
"""

from django.db import migrations

ORACLE_CREATE = [
    """CREATE UNIQUE INDEX grc_unique_primary_email ON "ACCOUNT_EMAILADDRESS" (
        CASE WHEN "PRIMARY" = 1 THEN "USER_ID" END
    )""",
    """CREATE UNIQUE INDEX grc_unique_verified_email ON "ACCOUNT_EMAILADDRESS" (
        CASE WHEN "VERIFIED" = 1 THEN "EMAIL" END
    )""",
    """CREATE UNIQUE INDEX grc_unique_authenticator ON "MFA_AUTHENTICATOR" (
        CASE WHEN "TYPE" IN ('totp', 'recovery_codes') THEN "USER_ID" END,
        CASE WHEN "TYPE" IN ('totp', 'recovery_codes') THEN "TYPE" END
    )""",
]
ORACLE_DROP = [
    "DROP INDEX grc_unique_primary_email",
    "DROP INDEX grc_unique_verified_email",
    "DROP INDEX grc_unique_authenticator",
]


def _run(schema_editor, statements):
    if schema_editor.connection.vendor != "oracle":
        return
    for sql in statements:
        schema_editor.execute(sql)


def create_indexes(apps, schema_editor):
    _run(schema_editor, ORACLE_CREATE)


def drop_indexes(apps, schema_editor):
    _run(schema_editor, ORACLE_DROP)


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
        ("account", "0009_emailaddress_unique_primary_email"),
        ("mfa", "0003_authenticator_type_uniq"),
    ]

    # atomic=False : Oracle ne crée pas d'index (DDL) dans une transaction.
    operations = [migrations.RunPython(create_indexes, drop_indexes, atomic=False)]
