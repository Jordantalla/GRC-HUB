"""
Déclencheurs (triggers) SQL rendant les acceptations de risque « ajout seul » AU
NIVEAU DE LA BASE DE DONNÉES (même principe que le journal d'audit, étape 2a).

Une acceptation formelle engage le RSSI : elle ne doit jamais être modifiée ni
supprimée, même par un script ou une requête SQL qui contournerait le code Django.
"""

from django.db import migrations

TABLE = "treatment_riskacceptance"
MESSAGE = "Acceptation de risque en ajout seul : opération interdite"

SQLITE_CREATE = [
    f"""CREATE TRIGGER risk_acceptance_no_update BEFORE UPDATE ON {TABLE}
        BEGIN SELECT RAISE(ABORT, '{MESSAGE}'); END;""",
    f"""CREATE TRIGGER risk_acceptance_no_delete BEFORE DELETE ON {TABLE}
        BEGIN SELECT RAISE(ABORT, '{MESSAGE}'); END;""",
]
SQLITE_DROP = [
    "DROP TRIGGER IF EXISTS risk_acceptance_no_update;",
    "DROP TRIGGER IF EXISTS risk_acceptance_no_delete;",
]

POSTGRES_CREATE = [
    f"""CREATE OR REPLACE FUNCTION risk_acceptance_block_mutation() RETURNS trigger AS $$
       BEGIN RAISE EXCEPTION '{MESSAGE}'; END;
       $$ LANGUAGE plpgsql;""",
    f"""CREATE TRIGGER risk_acceptance_no_update_delete BEFORE UPDATE OR DELETE ON {TABLE}
        FOR EACH ROW EXECUTE FUNCTION risk_acceptance_block_mutation();""",
    f"""CREATE TRIGGER risk_acceptance_no_truncate BEFORE TRUNCATE ON {TABLE}
        FOR EACH STATEMENT EXECUTE FUNCTION risk_acceptance_block_mutation();""",
]
POSTGRES_DROP = [
    f"DROP TRIGGER IF EXISTS risk_acceptance_no_update_delete ON {TABLE};",
    f"DROP TRIGGER IF EXISTS risk_acceptance_no_truncate ON {TABLE};",
    "DROP FUNCTION IF EXISTS risk_acceptance_block_mutation();",
]


def _run(schema_editor, statements_by_vendor):
    statements = statements_by_vendor.get(schema_editor.connection.vendor)
    if statements is None:
        raise RuntimeError(
            f"Moteur '{schema_editor.connection.vendor}' non pris en charge pour les "
            "déclencheurs des acceptations de risque."
        )
    for sql in statements:
        schema_editor.execute(sql)


def create_triggers(apps, schema_editor):
    _run(schema_editor, {"sqlite": SQLITE_CREATE, "postgresql": POSTGRES_CREATE})


def drop_triggers(apps, schema_editor):
    _run(schema_editor, {"sqlite": SQLITE_DROP, "postgresql": POSTGRES_DROP})


class Migration(migrations.Migration):
    dependencies = [("treatment", "0002_acceptation_des_risques")]

    operations = [migrations.RunPython(create_triggers, drop_triggers)]
