"""
Suggestion de statut par correspondance (EF-44) : FONCTION PURE.

Une exigence (ex. NIS2 21.2.b) correspond à plusieurs exigences d'un autre référentiel
(ex. ISO 27001 A.5.24 à A.5.28). Leur statut, dans une évaluation de ce référentiel,
SUGGÈRE le sien :

- « non applicable » est ignoré (comme pour le taux, RM-7) ;
- aucune correspondance applicable, ou au moins une « non évaluée » : pas de suggestion
  (on ne devine pas à partir d'une évaluation incomplète) ;
- toutes conformes → conforme ; toutes non conformes → non conforme ;
- sinon → partiellement conforme.
"""

from .models import ComplianceStatus as S


def suggest(statuses) -> str | None:
    applicable = [s for s in statuses if s != S.NOT_APPLICABLE]
    if not applicable or S.NOT_ASSESSED in applicable:
        return None
    if all(s == S.COMPLIANT for s in applicable):
        return S.COMPLIANT
    if all(s == S.NON_COMPLIANT for s in applicable):
        return S.NON_COMPLIANT
    return S.PARTIAL
