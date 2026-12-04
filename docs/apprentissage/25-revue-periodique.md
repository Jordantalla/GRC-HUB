# Revue périodique des études : piloter le risque dans le temps

> Guide pédagogique. Objectif : comprendre pourquoi une appréciation des risques doit être
> **revue**, et comment l'application l'organise (échéance, compte rendu en ajout seul,
> instantané, tableau de bord).

## Sommaire

1. [Pourquoi revoir une étude validée ?](#1-pourquoi-revoir-une-étude-validée-)
2. [Ce que l'application enregistre](#2-ce-que-lapplication-enregistre)
3. [Calculer une échéance sans toucher à l'étude](#3-calculer-une-échéance-sans-toucher-à-létude)
4. [Quelle version revoir ?](#4-quelle-version-revoir-)
5. [Une preuve qui ne se modifie pas](#5-une-preuve-qui-ne-se-modifie-pas)
6. [Le piège de l'apostrophe dans le SQL](#6-le-piège-de-lapostrophe-dans-le-sql)
7. [Exercices](#7-exercices)
8. [Questions d'entretien](#8-questions-dentretien)

---

## 1. Pourquoi revoir une étude validée ?

Une étude de risques est une photographie : elle est juste **le jour de sa validation**.
Ensuite, le contexte change : nouvelles menaces, nouveau prestataire, déménagement d'un
serveur, incident survenu.

Les normes le demandent explicitement :

| Norme | Ce qu'elle demande |
|-------|--------------------|
| ISO 31000 §6.6 | Surveiller et revoir le processus de management du risque |
| ISO/IEC 27005 §10 | Surveiller les risques et leurs facteurs (menaces, actifs, vulnérabilités) |
| ISO/IEC 27001 §8.2 | Réapprécier les risques « à intervalles planifiés » et lors de changements importants, et **conserver des informations documentées** |

Un auditeur de certification demandera : « Quand cette appréciation a-t-elle été revue ? Par
qui ? Qu'a-t-on décidé ? » L'application répond à ces trois questions.

---

## 2. Ce que l'application enregistre

| Champ | Exemple |
|-------|---------|
| Date de la revue | 4 décembre 2026 (jamais dans le futur) |
| Participants | RSSI, DSI, directrice des soins |
| Évolutions du contexte | Nouvel hébergeur pour les sauvegardes |
| Conclusion | Étude toujours pertinente / Mise à jour nécessaire |
| Synthèse et décisions | Obligatoire : c'est la preuve de la revue |
| Prochaine revue | Au plus 3 ans plus tard ; 12 mois proposés |

S'y ajoute un **instantané** calculé automatiquement : nombre de risques par niveau, risques
au-dessus du seuil, acceptations à réexaminer. Si le registre change demain, on saura quand
même ce que les participants avaient sous les yeux.

> **Mise à jour nécessaire ≠ nouvelle version.** La conclusion n'ouvre pas de version
> automatiquement. Décider (la revue) et agir (créer la v2) sont deux actes distincts, avec
> des droits différents.

---

## 3. Calculer une échéance sans toucher à l'étude

Première idée : ajouter un champ « fréquence de revue » à l'étude. Problème : une étude
validée est **figée** (règle RM-8). La modifier exigerait une exception, et chaque exception
affaiblit la règle.

Solution retenue : l'échéance se **déduit** des données existantes :

```python
def next_due(validated_on, last_planned):
    """Celle fixée par la dernière revue, sinon 12 mois après la validation."""
    return last_planned or add_months(validated_on, DEFAULT_INTERVAL_MONTHS)
```

Ajouter des mois n'est pas trivial : que vaut le 31 janvier + 1 mois ? La fonction
`add_months` répond « le dernier jour de février » (28 ou 29). Un test couvre les fins de
mois et les années bissextiles.

L'état découle de l'échéance : **en retard** (dépassée), **à prévoir** (dans les 30 jours),
**à jour**. Les trois sont affichés avec une couleur **et** un texte (WCAG 1.4.1).

---

## 4. Quelle version revoir ?

Une étude a des versions : v1 validée, puis v2 en préparation, puis v2 validée.

| Situation | Étude à revoir |
|-----------|----------------|
| v1 validée seule | v1 |
| v1 validée, v2 en brouillon | **v1** : c'est encore elle qui s'applique |
| v1 et v2 validées | v2 seulement |
| Étude archivée | aucune |

C'est la règle **RM-13** (« étude de référence »). Elle est écrite une seule fois, comme
filtre de base de données, et réutilisée par le service, les pages et le tableau de bord :

```python
Q(status=VALIDATED, is_archived=False) & ~Q(next_version__status=VALIDATED)
```

---

## 5. Une preuve qui ne se modifie pas

Une revue sert de preuve. Si on pouvait la réécrire après coup, elle ne prouverait rien.
Elle est donc en **ajout seul**, à deux niveaux (défense en profondeur) :

1. **Python** : `save()` sur une revue existante, `delete()`, et les modifications en masse
   (`.update()`, `.delete()` sur une requête) lèvent `PermissionError` ;
2. **Base de données** : des déclencheurs (*triggers*) refusent `UPDATE` et `DELETE`, même
   depuis un outil SQL qui contournerait Django.

Une erreur se corrige par une **nouvelle** revue : l'historique garde les deux.

---

## 6. Le piège de l'apostrophe dans le SQL

Première version du message d'erreur du déclencheur :

```python
MESSAGE = "Revue d'étude en ajout seul : opération interdite"
... RAISE(ABORT, '{MESSAGE}') ...
```

Résultat à la migration : `near "étude": syntax error`. L'apostrophe de « d'étude » **ferme
la chaîne SQL** ouverte par `'`. C'est exactement le mécanisme d'une **injection SQL**, ici
déclenchée par accident.

Correction : un message sans apostrophe. Ce code n'est exécuté qu'à la migration, avec un
texte écrit par le développeur, jamais avec une saisie d'utilisateur. Pour les données des
utilisateurs, l'application utilise toujours l'ORM de Django, qui passe les valeurs en
**paramètres** et non par concaténation.

---

## 7. Exercices

1. Dans la démonstration, ouvrez le tableau de bord : quelle est l'échéance de la revue de
   l'étude EBIOS RM ? Pourquoi cette date ?
2. Dans `selectors.py`, retirez `organization=organization` du filtre de `schedule()` et
   lancez `pytest apps/reviews`. Quel test échoue ? Quel risque protège-t-il ? (Annulez
   ensuite avec `git checkout`.)
3. Créez une v2 de l'étude sans la valider. Sur quelle version le bouton « Enregistrer une
   revue » apparaît-il ? Validez la v2 : que devient la v1 ?
4. Ouvrez un shell SQLite (`python manage.py dbshell`) et essayez
   `DELETE FROM reviews_studyreview;`. Quel message obtenez-vous ?

---

## 8. Questions d'entretien

- **Que demande l'ISO/IEC 27001 sur la réappréciation des risques ?** De la faire à
  intervalles planifiés et lors de changements importants, et d'en conserver des
  informations documentées (§8.2).
- **Pourquoi ne pas stocker la fréquence de revue sur l'étude ?** Parce qu'une étude validée
  est figée ; l'échéance se déduit de la dernière revue, ce qui évite une exception à la
  règle.
- **Comment garantir qu'une preuve n'est pas modifiée ?** Ajout seul dans le code ET dans la
  base (déclencheurs), journal d'audit chaîné, correction par un nouvel enregistrement.
- **Qu'est-ce qu'une injection SQL ?** Une donnée qui ferme une chaîne SQL et ajoute ses
  propres instructions. On s'en protège avec des requêtes paramétrées ; l'apostrophe du
  message de déclencheur en est une illustration involontaire.
