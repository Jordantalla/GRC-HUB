# Indicateurs de pilotage : mesurer pour décider

> Guide pédagogique. Objectif : comprendre ce qu'est un bon indicateur de sécurité, comment
> l'application les calcule sans contredire ses propres écrans, et pourquoi il faut des
> **relevés** pour parler de tendance.

## Sommaire

1. [Pourquoi des indicateurs ?](#1-pourquoi-des-indicateurs-)
2. [La fiche d'un indicateur](#2-la-fiche-dun-indicateur)
3. [Les dix indicateurs](#3-les-dix-indicateurs)
4. [« Non disponible » n'est pas « zéro »](#4-non-disponible-nest-pas-zéro)
5. [Une tendance exige des relevés](#5-une-tendance-exige-des-relevés)
6. [Ne jamais contredire l'écran](#6-ne-jamais-contredire-lécran)
7. [Exercices](#7-exercices)
8. [Questions d'entretien](#8-questions-dentretien)

---

## 1. Pourquoi des indicateurs ?

L'ISO/IEC 27001 §9.1 exige de déterminer **ce qui est mesuré, comment, quand, et qui
l'analyse**. Un comité de direction ne lit pas un registre de 80 risques : il regarde
quelques chiffres et leur évolution. « Les risques critiques non acceptés sont passés de 4 à
1 en trois mois » est une phrase qui déclenche (ou rassure) une décision.

---

## 2. La fiche d'un indicateur

L'ISO/IEC 27004 recommande de décrire chaque indicateur par une **fiche**. Dans
l'application, elles sont dans `apps/indicators/definitions.py` :

```python
Indicator(
    "measures_overdue",
    "Traitement",
    "Mesures en retard",
    COUNT,
    LOWER_IS_BETTER,
    "Mesures à faire ou en cours dont l'échéance est dépassée.",
)
```

| Élément | Pourquoi |
|---------|----------|
| Code | Clé stable, utilisée dans les relevés enregistrés |
| Unité | Nombre ou pourcentage : change l'affichage et l'écart (« +2 » ou « +5,0 pt ») |
| Sens souhaité | Sans lui, impossible de dire si « +2 » est une bonne nouvelle |
| Formule | Affichée à l'utilisateur (« Définition ») : un chiffre sans formule ne se discute pas |

C'est une **source unique** : la page, les relevés et les tests lisent la même liste.

---

## 3. Les dix indicateurs

| Rubrique | Indicateur | Souhaité |
|----------|------------|----------|
| Risques | Risques des études de référence | ↓ |
| Risques | Risques élevés ou critiques | ↓ |
| Risques | Au-dessus du seuil **sans acceptation valide** | ↓ |
| Risques | Acceptations à réexaminer | ↓ |
| Traitement | Réalisation du plan (terminées / non abandonnées) | ↑ |
| Traitement | Mesures en retard | ↓ |
| Conformité | ISO/IEC 27001, NIS2 (évaluation la plus récente) | ↑ |
| Audits | Non-conformités non closes | ↓ |
| Pilotage | Revues d'étude en retard | ↓ |

Remarquez le troisième : un risque au-dessus du seuil n'est pas un problème en soi s'il a été
**formellement accepté** par le RSSI. L'indicateur utile, c'est le risque **non maîtrisé ET
non assumé**.

Les indicateurs de risque ne comptent que les **études de référence** (validées, en
vigueur) : une étude en brouillon n'est pas encore une appréciation des risques.

---

## 4. « Non disponible » n'est pas « zéro »

Sans aucune mesure dans le plan, quel est le taux de réalisation ? Ni 0 % (rien n'aurait été
fait) ni 100 % (tout serait fait) : la question n'a pas de sens. La fonction renvoie `None`,
affiché « Non disponible » :

```python
def ratio(part, total):
    return Fraction(part, total) if total else None
```

Même chose pour la conformité NIS2 d'une organisation qui n'a pas d'évaluation NIS2. Afficher
0 % serait une **fausse information**, et un lecteur pressé en tirerait une mauvaise
conclusion.

---

## 5. Une tendance exige des relevés

Les données de l'application sont « vivantes » : quand une mesure passe à « terminée », son
ancien statut disparaît. Impossible donc de savoir, après coup, combien de mesures étaient en
retard il y a trois mois.

D'où le **relevé mensuel** : une photographie des dix valeurs, enregistrée une fois par mois
(contrainte d'unicité en base) et jamais modifiée.

Deux façons de l'enregistrer :

- un **bouton** pour le RSSI ou le risk manager ;
- une **commande** à planifier (Planificateur de tâches Windows), qui traite toutes les
  organisations :

```
python manage.py capture_indicators
```

> Afficher une page ne crée **jamais** de donnée. Un relevé « automatique à la première
> visite du mois » aurait été tentant, mais une requête GET doit rester sans effet (principe
> HTTP) : sinon un robot d'indexation ou un préchargement du navigateur pourrait la
> déclencher.

L'évolution compare la valeur actuelle au dernier relevé, et la qualifie selon le sens
souhaité : « +1 · Évolution défavorable » pour une mesure en retard de plus. Le texte
accompagne la couleur (WCAG 1.4.1).

---

## 6. Ne jamais contredire l'écran

Si le tableau de bord affiche « 94,6 % » de conformité ISO 27001 et la page des indicateurs
« 95 % », la confiance disparaît. Le calcul des indicateurs **réutilise** donc les fonctions
des écrans :

| Indicateur | Fonction réutilisée |
|------------|---------------------|
| Acceptations | `treatment.rules.acceptance_state` |
| Taux de conformité | `compliance.selectors.summaries` (même formule, mêmes fractions exactes) |
| Revues en retard | `reviews.selectors.schedule` |
| Études de référence | `reviews.selectors.reference_filter` |

La vérification dans le navigateur l'a confirmé : 94,6 % sur les deux pages.

---

## 7. Exercices

1. Chargez la démonstration et ouvrez « Indicateurs ». Pourquoi le taux de réalisation est-il
   de 25 % ? (Indice : comptez les mesures terminées et abandonnées dans le plan.)
2. Dans `collect.py`, comptez les mesures abandonnées dans le dénominateur et lancez
   `pytest apps/indicators`. Quel test échoue ? Pourquoi exclure une mesure abandonnée ?
   (Annulez ensuite avec `git checkout`.)
3. Lancez deux fois `python manage.py capture_indicators`. Que répond la commande la seconde
   fois ? Quelle contrainte de la base l'explique ?
4. Proposez un onzième indicateur (par exemple « preuves d'audit déposées ce mois »). Que
   faut-il ajouter, et dans quels fichiers ?

---

## 8. Questions d'entretien

- **Qu'est-ce qu'un bon indicateur de sécurité ?** Une formule explicite, une source fiable,
  un sens d'évolution souhaité, un responsable, une fréquence de mesure, et un lien avec une
  décision.
- **Pourquoi enregistrer des relevés plutôt que recalculer l'historique ?** Parce que les
  données courantes n'ont pas de mémoire : un statut remplacé est perdu.
- **Pourquoi « non disponible » plutôt que 0 ?** Un 0 est une affirmation ; sans donnée, on
  ne peut rien affirmer.
- **Comment garantir la cohérence entre écrans ?** En réutilisant les mêmes fonctions de
  calcul plutôt qu'en réécrivant la règle, et en le vérifiant (tests, comparaison visuelle).
