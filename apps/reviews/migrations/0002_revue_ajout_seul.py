"""
Déclencheurs (triggers) SQL rendant les revues d'étude « ajout seul » AU NIVEAU DE
LA BASE DE DONNÉES (RM-14), comme les acceptations de risque et le journal d'audit.

Une revue engage le RSSI et sert de preuve à l'auditeur : elle ne doit jamais être
modifiée ni supprimée, même par une requête SQL qui contournerait le code Django.
"""

from django.db import migrations

TABLE = "reviews_studyreview"
MESSAGE = "Revue en ajout seul : opération interdite"  # sans apostrophe (chaîne SQL)

SQLITE_CREATE = [
    f"""CREATE TRIGGER study_review_no_update BEFORE UPDATE ON {TABLE}
        BEGIN SELECT RAISE(ABORT, '{MESSAGE}'); END;""",
    f"""CREATE TRIGGER study_review_no_delete BEFORE DELETE ON {TABLE}
        BEGIN SELECT RAISE(ABORT, '{MESSAGE}'); END;""",
]
SQLITE_DROP = [
    "DROP TRIGGER IF EXISTS study_review_no_update;",
    "DROP TRIGGER IF EXISTS study_review_no_delete;",
]

POSTGRES_CREATE = [
    f"""CREATE OR REPLACE FUNCTION study_review_block_mutation() RETURNS trigger AS $$
       BEGIN RAISE EXCEPTION '{MESSAGE}'; END;
       $$ LANGUAGE plpgsql;""",
    f"""CREATE TRIGGER study_review_no_update_delete BEFORE UPDATE OR DELETE ON {TABLE}
        FOR EACH ROW EXECUTE FUNCTION study_review_block_mutation();""",
    f"""CREATE TRIGGER study_review_no_truncate BEFORE TRUNCATE ON {TABLE}
        FOR EACH STATEMENT EXECUTE FUNCTION study_review_block_mutation();""",
]
POSTGRES_DROP = [
    f"DROP TRIGGER IF EXISTS study_review_no_update_delete ON {TABLE};",
    f"DROP TRIGGER IF EXISTS study_review_no_truncate ON {TABLE};",
    "DROP FUNCTION IF EXISTS study_review_block_mutation();",
]


# Oracle : déclencheurs « ligne par ligne » (FOR EACH ROW), comme SQLite. Les blocs
# PL/SQL se terminent par « END; » suivi de « / » : Django retire le « / » final et
# garde le « ; » qu'exige PL/SQL. TRUNCATE n'est pas bloqué ici : sous Oracle c'est
# une commande de structure (DDL), réservée au propriétaire de la table (voir
# docs/ARCHITECTURE.md, base de données Oracle).
ORACLE_CREATE = [
    f"""CREATE OR REPLACE TRIGGER study_review_no_update BEFORE UPDATE ON {TABLE}
        FOR EACH ROW
        BEGIN RAISE_APPLICATION_ERROR(-20001, '{MESSAGE}'); END;
/""",
    f"""CREATE OR REPLACE TRIGGER study_review_no_delete BEFORE DELETE ON {TABLE}
        FOR EACH ROW
        BEGIN RAISE_APPLICATION_ERROR(-20001, '{MESSAGE}'); END;
/""",
]
ORACLE_DROP = [
    "DROP TRIGGER study_review_no_update",
    "DROP TRIGGER study_review_no_delete",
]


def _run(schema_editor, statements_by_vendor):
    statements = statements_by_vendor.get(schema_editor.connection.vendor)
    if statements is None:
        raise RuntimeError(
            f"Moteur '{schema_editor.connection.vendor}' non pris en charge pour les "
            "déclencheurs des revues d'étude."
        )
    for sql in statements:
        schema_editor.execute(sql)


def create_triggers(apps, schema_editor):
    _run(
        schema_editor,
        {"sqlite": SQLITE_CREATE, "postgresql": POSTGRES_CREATE, "oracle": ORACLE_CREATE},
    )


def drop_triggers(apps, schema_editor):
    _run(schema_editor, {"sqlite": SQLITE_DROP, "postgresql": POSTGRES_DROP, "oracle": ORACLE_DROP})


class Migration(migrations.Migration):
    dependencies = [("reviews", "0001_revues_periodiques")]

    # atomic=False : Oracle ne sait pas annuler une création de déclencheur (DDL) et
    # refuse donc de l'exécuter dans une transaction. SQLite et PostgreSQL gardent
    # la transaction de la migration entière.
    operations = [migrations.RunPython(create_triggers, drop_triggers, atomic=False)]
