"""
Déclencheurs (triggers) SQL rendant le journal d'audit « ajout seul » AU NIVEAU
DE LA BASE DE DONNÉES.

Pourquoi en plus des protections dans le code Python ? Défense en profondeur :
un script, une requête SQL directe ou un bug qui contournerait le code Django
serait quand même bloqué par la base. (Le chaînage HMAC détecte en outre toute
falsification faite par quelqu'un qui supprimerait ces déclencheurs.)

Le SQL diffère selon le moteur : on détecte donc SQLite, PostgreSQL ou Oracle.
"""

from django.db import migrations

TABLE = "audit_log_auditevent"

SQLITE_CREATE = [
    f"""CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON {TABLE}
        BEGIN SELECT RAISE(ABORT, 'Journal d''audit en ajout seul : modification interdite'); END;""",
    f"""CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON {TABLE}
        BEGIN SELECT RAISE(ABORT, 'Journal d''audit en ajout seul : suppression interdite'); END;""",
]
SQLITE_DROP = [
    "DROP TRIGGER IF EXISTS audit_log_no_update;",
    "DROP TRIGGER IF EXISTS audit_log_no_delete;",
]

POSTGRES_CREATE = [
    """CREATE OR REPLACE FUNCTION audit_log_block_mutation() RETURNS trigger AS $$
       BEGIN RAISE EXCEPTION 'Journal d''audit en ajout seul : opération interdite'; END;
       $$ LANGUAGE plpgsql;""",
    f"""CREATE TRIGGER audit_log_no_update_delete BEFORE UPDATE OR DELETE ON {TABLE}
        FOR EACH ROW EXECUTE FUNCTION audit_log_block_mutation();""",
    f"""CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON {TABLE}
        FOR EACH STATEMENT EXECUTE FUNCTION audit_log_block_mutation();""",
]
POSTGRES_DROP = [
    f"DROP TRIGGER IF EXISTS audit_log_no_update_delete ON {TABLE};",
    f"DROP TRIGGER IF EXISTS audit_log_no_truncate ON {TABLE};",
    "DROP FUNCTION IF EXISTS audit_log_block_mutation();",
]


# Oracle : déclencheurs « ligne par ligne » (FOR EACH ROW), comme SQLite. Les blocs
# PL/SQL se terminent par « END; » suivi de « / » : Django retire le « / » final et
# garde le « ; » qu'exige PL/SQL. TRUNCATE n'est pas bloqué ici : sous Oracle c'est
# une commande de structure (DDL), réservée au propriétaire de la table (voir
# docs/ARCHITECTURE.md, base de données Oracle).
ORACLE_CREATE = [
    f"""CREATE OR REPLACE TRIGGER audit_log_no_update BEFORE UPDATE ON {TABLE}
        FOR EACH ROW
        BEGIN RAISE_APPLICATION_ERROR(-20001, 'Journal d''audit en ajout seul : modification interdite'); END;
/""",
    f"""CREATE OR REPLACE TRIGGER audit_log_no_delete BEFORE DELETE ON {TABLE}
        FOR EACH ROW
        BEGIN RAISE_APPLICATION_ERROR(-20001, 'Journal d''audit en ajout seul : suppression interdite'); END;
/""",
]
ORACLE_DROP = [
    "DROP TRIGGER audit_log_no_update",
    "DROP TRIGGER audit_log_no_delete",
]


def _run(schema_editor, statements_by_vendor):
    statements = statements_by_vendor.get(schema_editor.connection.vendor)
    if statements is None:
        raise RuntimeError(
            f"Moteur '{schema_editor.connection.vendor}' non pris en charge pour les "
            "déclencheurs du journal d'audit."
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
    dependencies = [("audit_log", "0001_initial")]

    # atomic=False : Oracle ne sait pas annuler une création de déclencheur (DDL) et
    # refuse donc de l'exécuter dans une transaction. SQLite et PostgreSQL gardent
    # la transaction de la migration entière.
    operations = [migrations.RunPython(create_triggers, drop_triggers, atomic=False)]
