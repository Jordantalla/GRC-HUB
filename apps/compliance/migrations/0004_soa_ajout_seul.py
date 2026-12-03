"""
Déclencheurs SQL rendant les versions validées de la SoA « ajout seul » AU NIVEAU DE
LA BASE (même principe que le journal d'audit et les acceptations de risque).
"""

from django.db import migrations

TABLE = "compliance_soaversion"
MESSAGE = "SoA validée en ajout seul : opération interdite"

SQLITE_CREATE = [
    f"""CREATE TRIGGER soa_version_no_update BEFORE UPDATE ON {TABLE}
        BEGIN SELECT RAISE(ABORT, '{MESSAGE}'); END;""",
    f"""CREATE TRIGGER soa_version_no_delete BEFORE DELETE ON {TABLE}
        BEGIN SELECT RAISE(ABORT, '{MESSAGE}'); END;""",
]
SQLITE_DROP = [
    "DROP TRIGGER IF EXISTS soa_version_no_update;",
    "DROP TRIGGER IF EXISTS soa_version_no_delete;",
]

POSTGRES_CREATE = [
    f"""CREATE OR REPLACE FUNCTION soa_version_block_mutation() RETURNS trigger AS $$
       BEGIN RAISE EXCEPTION '{MESSAGE}'; END;
       $$ LANGUAGE plpgsql;""",
    f"""CREATE TRIGGER soa_version_no_update_delete BEFORE UPDATE OR DELETE ON {TABLE}
        FOR EACH ROW EXECUTE FUNCTION soa_version_block_mutation();""",
    f"""CREATE TRIGGER soa_version_no_truncate BEFORE TRUNCATE ON {TABLE}
        FOR EACH STATEMENT EXECUTE FUNCTION soa_version_block_mutation();""",
]
POSTGRES_DROP = [
    f"DROP TRIGGER IF EXISTS soa_version_no_update_delete ON {TABLE};",
    f"DROP TRIGGER IF EXISTS soa_version_no_truncate ON {TABLE};",
    "DROP FUNCTION IF EXISTS soa_version_block_mutation();",
]


def _run(schema_editor, statements_by_vendor):
    statements = statements_by_vendor.get(schema_editor.connection.vendor)
    if statements is None:
        raise RuntimeError(
            f"Moteur '{schema_editor.connection.vendor}' non pris en charge pour les "
            "déclencheurs des versions de SoA."
        )
    for sql in statements:
        schema_editor.execute(sql)


def create_triggers(apps, schema_editor):
    _run(schema_editor, {"sqlite": SQLITE_CREATE, "postgresql": POSTGRES_CREATE})


def drop_triggers(apps, schema_editor):
    _run(schema_editor, {"sqlite": SQLITE_DROP, "postgresql": POSTGRES_DROP})


class Migration(migrations.Migration):
    dependencies = [("compliance", "0003_declaration_d_applicabilite")]

    operations = [migrations.RunPython(create_triggers, drop_triggers)]
