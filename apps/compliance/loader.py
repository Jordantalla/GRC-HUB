"""
Chargement des référentiels depuis referentials/*.json (EF-40 CA1).

Le chargement est IDEMPOTENT : on peut le relancer autant de fois qu'on veut.
- une exigence nouvelle est créée ;
- un intitulé corrigé est mis à jour ;
- une exigence DISPARUE du fichier n'est jamais supprimée en silence : le chargement
  s'arrête avec une erreur (des évaluations peuvent y faire référence). Une nouvelle
  version de norme se charge comme un NOUVEAU référentiel (autre « version »).
"""

import json
from pathlib import Path

from django.conf import settings
from django.db import transaction

from .models import Framework, Requirement, SourceType

SCHEMA_VERSION = 1
FRAMEWORK_KEYS = {"code", "version", "name", "source_type", "source_url", "license_note"}


class ReferentialError(Exception):
    """Fichier de référentiel invalide ou incompatible avec la base."""


def referentials_dir() -> Path:
    return Path(settings.BASE_DIR) / "referentials"


def _text(data: dict, key: str, where: str, max_length: int) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ReferentialError(f"{where} : « {key} » manquant ou vide.")
    if len(value) > max_length:
        raise ReferentialError(f"{where} : « {key} » dépasse {max_length} caractères.")
    return value.strip()


def parse(data) -> tuple[dict, list[dict]]:
    """
    Valide la structure et renvoie (référentiel, lignes). Chaque ligne :
    {ref, title, order, parent_ref (None pour un thème), assessable, mandatory}.

    « mandatory » (facultatif, sur un THÈME) : ses exigences sont obligatoires, donc
    jamais « non applicables » (EF-43, clauses 4 à 10 de l'ISO 27001).
    """
    if not isinstance(data, dict):
        raise ReferentialError("Le fichier doit contenir un objet JSON.")
    if data.get("schema_version") != SCHEMA_VERSION:
        raise ReferentialError(f"Version de schéma attendue : {SCHEMA_VERSION}.")
    framework = {
        "code": _text(data, "code", "Référentiel", 30),
        "version": _text(data, "version", "Référentiel", 30),
        "name": _text(data, "name", "Référentiel", 200),
        "source_type": _text(data, "source_type", "Référentiel", 20),
        "source_url": _text(data, "source_url", "Référentiel", 200),
        "license_note": _text(data, "license_note", "Référentiel", 2000),
    }
    if framework["source_type"] not in SourceType.values:
        raise ReferentialError("Référentiel : type de source inconnu.")
    if not framework["source_url"].startswith("https://"):
        raise ReferentialError("Référentiel : la source officielle doit être une adresse https.")
    themes = data.get("themes")
    if not isinstance(themes, list) or not themes:
        raise ReferentialError("Référentiel : aucun thème.")

    rows, seen = [], set()

    def add(item, parent_ref, assessable, mandatory):
        if not isinstance(item, dict):
            raise ReferentialError("Thème ou exigence mal formé.")
        ref = _text(item, "ref", "Exigence", 30)
        if ref in seen:
            raise ReferentialError(f"Identifiant en double : {ref}.")
        seen.add(ref)
        title = _text(item, "title", ref, 300)
        rows.append(
            {
                "ref": ref,
                "title": title,
                "order": len(rows) + 1,
                "parent_ref": parent_ref,
                "assessable": assessable,
                "mandatory": mandatory,
            }
        )
        return ref

    for theme in themes:
        if not isinstance(theme, dict):
            raise ReferentialError("Thème mal formé.")
        mandatory = theme.get("mandatory", False)
        if not isinstance(mandatory, bool):
            raise ReferentialError("« mandatory » doit valoir true ou false.")
        theme_ref = add(theme, None, False, mandatory)
        requirements = theme.get("requirements")
        if not isinstance(requirements, list) or not requirements:
            raise ReferentialError(f"Thème {theme_ref} : aucune exigence.")
        for requirement in requirements:
            add(requirement, theme_ref, True, mandatory)
    return framework, rows


def _check_becomes_mandatory(requirement, requirement_model) -> None:
    """Une exigence devenue obligatoire ne doit être « non applicable » nulle part."""
    item_model = requirement_model._meta.apps.get_model("compliance", "RequirementAssessment")
    if item_model.objects.filter(requirement=requirement, status="NOT_APPLICABLE").exists():
        raise ReferentialError(
            f"{requirement.ref} : déclarée « non applicable » dans une évaluation, elle ne "
            "peut pas devenir obligatoire. Corrigez d'abord ces évaluations."
        )


@transaction.atomic
def load(data, *, framework_model=Framework, requirement_model=Requirement) -> Framework:
    """
    Crée ou met à jour un référentiel. Les modèles sont paramétrables pour pouvoir
    être appelé depuis une migration (modèles « historiques »).
    """
    values, rows = parse(data)
    # La migration 0002 charge les référentiels AVANT l'ajout du champ « mandatory »
    # (modèle historique) : on ne l'écrit que s'il existe.
    has_mandatory = any(f.name == "mandatory" for f in requirement_model._meta.fields)
    framework, _ = framework_model.objects.update_or_create(
        code=values["code"], version=values["version"], defaults=values
    )
    existing = {r.ref: r for r in requirement_model.objects.filter(framework=framework)}
    missing = set(existing) - {row["ref"] for row in rows}
    if missing:
        raise ReferentialError(
            f"{framework.code} {framework.version} : exigences absentes du fichier "
            f"({', '.join(sorted(missing))}). Une exigence n'est jamais supprimée ; "
            "chargez une nouvelle version du référentiel."
        )
    by_ref = {}
    for row in rows:  # les thèmes précèdent leurs exigences (ordre du fichier)
        fields = {
            "title": row["title"],
            "order": row["order"],
            "assessable": row["assessable"],
            "parent": by_ref.get(row["parent_ref"]),
        }
        if has_mandatory:
            fields["mandatory"] = row["mandatory"]
        current = existing.get(row["ref"])
        if current is None:
            current = requirement_model.objects.create(
                framework=framework, ref=row["ref"], **fields
            )
        else:
            changed = [f for f, v in fields.items() if getattr(current, f) != v]
            if row["assessable"] != current.assessable:
                raise ReferentialError(
                    f"{row['ref']} : un thème ne peut pas devenir une exigence (et inversement)."
                )
            if "mandatory" in changed and row["mandatory"]:
                _check_becomes_mandatory(current, requirement_model)
            if changed:
                for field in changed:
                    setattr(current, field, fields[field])
                current.save(update_fields=changed)
        by_ref[row["ref"]] = current
    return framework


def load_file(path: Path, **models) -> Framework:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ReferentialError(f"{Path(path).name} : lecture impossible ({error}).") from error
    return load(data, **models)


def load_all(**models) -> list[Framework]:
    return [load_file(path, **models) for path in sorted(referentials_dir().glob("*.json"))]


# --------------------------------------------------------------------------- #
# Correspondances entre référentiels (EF-44)                                  #
# --------------------------------------------------------------------------- #


def mappings_dir() -> Path:
    return referentials_dir() / "correspondances"


def _framework_key(data: dict, key: str) -> tuple[str, str]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise ReferentialError(f"Correspondances : « {key} » manquant.")
    return _text(value, "code", key, 30), _text(value, "version", key, 30)


def parse_mappings(data) -> tuple[tuple, tuple, str, dict[str, list[str]]]:
    """Valide la structure : (source, cible, note, {exigence source: [exigences cibles]})."""
    if not isinstance(data, dict):
        raise ReferentialError("Le fichier doit contenir un objet JSON.")
    if data.get("schema_version") != SCHEMA_VERSION:
        raise ReferentialError(f"Version de schéma attendue : {SCHEMA_VERSION}.")
    source, target = _framework_key(data, "source"), _framework_key(data, "target")
    if source == target:
        raise ReferentialError("Correspondances : la source et la cible doivent différer.")
    note = _text(data, "note", "Correspondances", 2000)
    links = data.get("links")
    if not isinstance(links, dict) or not links:
        raise ReferentialError("Correspondances : aucun lien.")
    for ref, targets in links.items():
        if (
            not isinstance(targets, list)
            or not targets
            or not all(isinstance(t, str) and t.strip() for t in targets)
        ):
            raise ReferentialError(f"Correspondances de {ref} : liste d'identifiants attendue.")
        if len(set(targets)) != len(targets):
            raise ReferentialError(f"Correspondances de {ref} : identifiant en double.")
    return source, target, note, links


def _requirements_of(framework_model, requirement_model, key) -> dict:
    code, version = key
    framework = framework_model.objects.filter(code=code, version=version).first()
    if framework is None:
        raise ReferentialError(f"Correspondances : référentiel {code} {version} non chargé.")
    return {
        r.ref: r for r in requirement_model.objects.filter(framework=framework, assessable=True)
    }


@transaction.atomic
def load_mappings(
    data,
    *,
    framework_model=Framework,
    requirement_model=Requirement,
    mapping_model=None,
) -> int:
    """
    Synchronise les correspondances d'un fichier : liens ajoutés, liens retirés du
    fichier supprimés (donnée de référence : aucune saisie n'en dépend). Tout ou rien.
    Renvoie le nombre de liens.
    """
    if mapping_model is None:
        from .models import RequirementMapping as mapping_model
    source_key, target_key, _, links = parse_mappings(data)
    sources = _requirements_of(framework_model, requirement_model, source_key)
    targets = _requirements_of(framework_model, requirement_model, target_key)
    wanted = set()
    for ref, target_refs in links.items():
        if ref not in sources:
            raise ReferentialError(f"Correspondances : exigence source inconnue ({ref}).")
        unknown = [t for t in target_refs if t not in targets]
        if unknown:
            raise ReferentialError(
                f"Correspondances de {ref} : exigence(s) cible(s) inconnue(s) "
                f"({', '.join(unknown)})."
            )
        wanted |= {(sources[ref].pk, targets[t].pk) for t in target_refs}
    current = mapping_model.objects.filter(source__in=sources.values(), target__in=targets.values())
    existing = set(current.values_list("source_id", "target_id"))
    for source_id, target_id in existing - wanted:
        current.filter(source_id=source_id, target_id=target_id).delete()
    mapping_model.objects.bulk_create(
        mapping_model(source_id=s, target_id=t) for s, t in sorted(wanted - existing)
    )
    return len(wanted)


def load_mappings_file(path: Path, **models) -> int:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ReferentialError(f"{Path(path).name} : lecture impossible ({error}).") from error
    return load_mappings(data, **models)


def load_all_mappings(**models) -> int:
    return sum(load_mappings_file(p, **models) for p in sorted(mappings_dir().glob("*.json")))
