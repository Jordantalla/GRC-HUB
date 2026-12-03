"""
Charge les référentiels fournis (referentials/*.json) à l'installation (EF-40 CA1).

Les fichiers évoluent : relancer « python manage.py load_referentials » applique les
corrections d'intitulés et ajoute les nouveaux référentiels sans rien supprimer.
"""

from django.db import migrations


def load_referentials(apps, schema_editor):
    from apps.compliance.loader import load_all

    load_all(
        framework_model=apps.get_model("compliance", "Framework"),
        requirement_model=apps.get_model("compliance", "Requirement"),
    )


class Migration(migrations.Migration):
    dependencies = [("compliance", "0001_referentiels_et_evaluations")]

    # Retour arrière : on garde les référentiels (aucune donnée de l'utilisateur).
    operations = [migrations.RunPython(load_referentials, migrations.RunPython.noop)]
