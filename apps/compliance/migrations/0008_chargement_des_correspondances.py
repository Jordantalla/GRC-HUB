"""
Charge les correspondances entre référentiels (EF-44), dossier
referentials/correspondances/. « python manage.py load_referentials » les resynchronise.
"""

from django.db import migrations


def load(apps, schema_editor):
    from apps.compliance.loader import load_all_mappings

    load_all_mappings(
        framework_model=apps.get_model("compliance", "Framework"),
        requirement_model=apps.get_model("compliance", "Requirement"),
        mapping_model=apps.get_model("compliance", "RequirementMapping"),
    )


class Migration(migrations.Migration):
    dependencies = [("compliance", "0007_correspondances")]

    # Retour arrière : la table disparaît avec la migration 0007.
    operations = [migrations.RunPython(load, migrations.RunPython.noop)]
