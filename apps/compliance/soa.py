"""
Déclaration d'applicabilité (SoA, EF-42) : FONCTIONS PURES.

La SoA se construit à partir d'une évaluation ISO 27001, sur les seules mesures de
l'annexe A (les clauses 4 à 10, obligatoires, n'ont pas d'applicabilité à décider) :
- applicable = l'exigence n'est pas « non applicable » ;
- état de mise en œuvre = déduit du statut de conformité (pas de double saisie) ;
- justification = champ dédié, obligatoire pour TOUTE décision (inclusion comme
  exclusion, ISO 27001 §6.1.3 d) au moment de la validation.

Une version validée est un INSTANTANÉ (liste de lignes) et son empreinte SHA-256.
"""

import hashlib
import json

from django.utils.translation import gettext_lazy as _

from .models import ComplianceStatus

# Seuls ces référentiels ont une déclaration d'applicabilité (annexe A de l'ISO 27001).
SOA_FRAMEWORK_CODES = frozenset({"ISO27001"})

UNDECIDED = "UNDECIDED"
EXCLUDED = "EXCLUDED"
IMPLEMENTATION = {
    ComplianceStatus.COMPLIANT: ("IMPLEMENTED", _("Mise en œuvre")),
    ComplianceStatus.PARTIAL: ("PARTIAL", _("Partiellement mise en œuvre")),
    ComplianceStatus.NON_COMPLIANT: ("NOT_IMPLEMENTED", _("Non mise en œuvre")),
    ComplianceStatus.NOT_APPLICABLE: (EXCLUDED, _("Exclue")),
    ComplianceStatus.NOT_ASSESSED: (UNDECIDED, _("Applicabilité à décider")),
}
IMPLEMENTATION_LABELS = dict(IMPLEMENTATION.values())


class SoAState:
    NONE = "NONE"  # jamais validée
    VALID = "VALID"  # la dernière version correspond à l'évaluation actuelle
    CHANGED = "CHANGED"  # l'évaluation a changé depuis la dernière validation
    LABELS = {
        NONE: _("Jamais validée"),
        VALID: _("Validée, à jour"),
        CHANGED: _("Modifiée depuis la dernière validation"),
    }


def has_soa(framework) -> bool:
    return framework.code in SOA_FRAMEWORK_CODES


def build_row(item) -> dict:
    """Ligne de SoA (types JSON simples) depuis une RequirementAssessment chargée."""
    requirement = item.requirement
    code, _label = IMPLEMENTATION[item.status]
    return {
        "ref": requirement.ref,
        "title": requirement.title,
        "theme": f"{requirement.parent.ref} — {requirement.parent.title}",
        "applicable": None if code == UNDECIDED else code != EXCLUDED,
        "justification": item.justification,
        "implementation": code,
        "measures": [{"ref": m.reference, "title": m.title} for m in item.measures.all()],
    }


def blockers(rows) -> list[str]:
    """Raisons qui empêchent de valider (liste vide = SoA validable)."""
    undecided = [r["ref"] for r in rows if r["applicable"] is None]
    unjustified = [
        r["ref"] for r in rows if r["applicable"] is not None and not r["justification"].strip()
    ]
    problems = []
    if not rows:
        problems.append(_("Le référentiel ne contient aucune mesure."))
    if undecided:
        problems.append(
            _("Applicabilité non décidée (%(count)s) : %(refs)s.")
            % {"count": len(undecided), "refs": _short(undecided)}
        )
    if unjustified:
        problems.append(
            _("Justification manquante (%(count)s) : %(refs)s.")
            % {"count": len(unjustified), "refs": _short(unjustified)}
        )
    return problems


def _short(refs, limit=8) -> str:
    shown = ", ".join(refs[:limit])
    return shown + (f" et {len(refs) - limit} autre(s)" if len(refs) > limit else "")


def digest(rows) -> str:
    """Empreinte SHA-256 d'un contenu canonique (clés triées, UTF-8, sans espaces)."""
    canonical = json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def state(latest, rows) -> str:
    if latest is None:
        return SoAState.NONE
    return SoAState.VALID if latest.snapshot == rows else SoAState.CHANGED


def counts(rows) -> tuple[int, int]:
    """(applicables, exclues)."""
    applicable = sum(1 for r in rows if r["applicable"] is True)
    excluded = sum(1 for r in rows if r["applicable"] is False)
    return applicable, excluded


def measure_legend(rows) -> list[dict]:
    """Mesures du plan citées dans la SoA, sans doublon, dans l'ordre M1, M2..."""
    unique = {m["ref"]: m for row in rows for m in row["measures"]}
    return sorted(unique.values(), key=lambda m: int(m["ref"].lstrip("M") or 0))
