"""
Clauses 4 à 10 de l'ISO/IEC 27001:2022 (EF-43).

1. Recharge les référentiels : les clauses, désormais dans referentials/iso27001-2022.json,
   sont créées et marquées « obligatoires ».
2. Ajoute à chaque évaluation EXISTANTE une ligne « non évaluée » par clause : une
   évaluation ISO 27001 couvre ainsi toute la norme.

Les SoA déjà validées restent « à jour » : elles ne portent que sur l'annexe A.
Retour arrière : rien à défaire (aucune donnée saisie n'est supprimée).
"""

from django.db import migrations


def load_clauses(apps, schema_editor):
    from apps.compliance.loader import load_all

    requirement_model = apps.get_model("compliance", "Requirement")
    load_all(
        framework_model=apps.get_model("compliance", "Framework"),
        requirement_model=requirement_model,
    )
    assessment_model = apps.get_model("compliance", "Assessment")
    item_model = apps.get_model("compliance", "RequirementAssessment")
    rows = []
    for assessment in assessment_model.objects.all():
        existing = set(
            item_model.objects.filter(assessment=assessment).values_list(
                "requirement_id", flat=True
            )
        )
        rows += [
            item_model(assessment=assessment, requirement_id=requirement_id)
            for requirement_id in requirement_model.objects.filter(
                framework_id=assessment.framework_id, assessable=True
            ).values_list("pk", flat=True)
            if requirement_id not in existing
        ]
    item_model.objects.bulk_create(rows)


class Migration(migrations.Migration):
    dependencies = [("compliance", "0005_exigence_obligatoire")]

    operations = [migrations.RunPython(load_clauses, migrations.RunPython.noop)]
