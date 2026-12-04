# Suivi des non-conformités : de l'écart à la preuve d'efficacité

> Guide pédagogique. Objectif : comprendre le cycle « non-conformité → action corrective
> → vérification » de l'ISO/IEC 27001 (§10.2), et trois notions de conception : la
> **séparation des tâches**, une **machine à états** protégée par la base de données, et
> une **migration de données** sûre.

## Sommaire

1. [Le cycle d'une non-conformité](#1-le-cycle-dune-non-conformité)
2. [Séparer celui qui corrige et celui qui vérifie](#2-séparer-celui-qui-corrige-et-celui-qui-vérifie)
3. [Une machine à états gardée par la base](#3-une-machine-à-états-gardée-par-la-base)
4. [Une règle de clôture qui explique ses refus](#4-une-règle-de-clôture-qui-explique-ses-refus)
5. [Migrer des données existantes sans casser les contraintes](#5-migrer-des-données-existantes-sans-casser-les-contraintes)
6. [Mutants équivalents](#6-mutants-équivalents)
7. [Exercices](#7-exercices)
8. [Questions d'entretien](#8-questions-dentretien)

---

## 1. Le cycle d'une non-conformité

L'ISO/IEC 27001 (§10.2) demande, face à une non-conformité, de :

1. **réagir** et en **analyser la cause** ;
2. mettre en œuvre des **actions correctives** ;
3. **vérifier leur efficacité**.

L'application suit exactement ces trois étapes :

```
OUVERTE ──cause + mesures──▶ ACTION CORRECTIVE DÉFINIE ──vérification──▶ CLOSE
```

Les actions correctives ne sont pas une nouvelle liste à gérer : ce sont des **mesures du
plan de traitement**, avec un responsable, une échéance et un avancement. On réutilise
ce qui existe au lieu de créer un second système de suivi.

Le suivi continue **après la clôture de la campagne** : le rapport d'audit est figé, mais
corriger un écart prend souvent des mois.

---

## 2. Séparer celui qui corrige et celui qui vérifie

| Étape | Qui | Permission |
|-------|-----|------------|
| Analyser la cause, choisir les mesures | RSSI, risk manager | `treatment.edit` |
| Vérifier l'efficacité, clore | Auditeur, RSSI | `audits.manage` |

Pourquoi ? Si la même personne choisit la correction puis déclare qu'elle a marché, elle
évalue son propre travail : c'est un **conflit d'intérêts**. Ce principe s'appelle la
**séparation des tâches** (*segregation of duties*).

Le code ne contient aucun `if role == "AUDITOR"` : la règle tient tout entière dans la
matrice des permissions. Pour changer qui fait quoi, on modifie une seule ligne.

> Le RSSI possède toutes les permissions : il peut faire les deux. C'est un choix assumé,
> noté au modèle de menace (E5). Chaque action reste tracée dans le journal chaîné.

---

## 3. Une machine à états gardée par la base

Un champ `nc_status` peut valoir « Ouverte », « Action corrective définie » ou « Close ».
Des **contraintes de base de données** rendent impossibles les états absurdes :

| Contrainte | Interdit |
|------------|----------|
| `finding_nc_status_valid` | une non-conformité sans statut, ou une observation avec un statut |
| `finding_nc_cause_known` | une action définie sans cause |
| `finding_nc_closed_complete` | une NC close sans vérification, date ou auteur |

Le service vérifie déjà tout cela et affiche des messages clairs. La base est le
**dernier rempart**, contre un script ou une erreur de programmation futurs.

Autre garde-fou : une NC dont le traitement a commencé ne peut plus être **requalifiée**
en observation. Sinon, son suivi (cause, mesures) disparaîtrait discrètement.

---

## 4. Une règle de clôture qui explique ses refus

Règle RM-12 : on ne clôt pas sur une promesse d'action. Il faut au moins une mesure
**terminée**, et aucune encore « à faire » ou « en cours ».

La fonction `closure_blockers` ne renvoie pas un simple vrai ou faux, mais la **liste des
raisons** :

```python
["Actions correctives non terminées : M8."]
```

La même fonction sert à deux endroits :

- **le service** refuse la clôture si la liste n'est pas vide ;
- **la page** affiche cette liste, pour que l'auditeur sache ce qui manque, au lieu de lui
  montrer un bouton qui échouerait.

Une seule source de vérité : l'interface ne peut pas promettre ce que le service refuse.

---

## 5. Migrer des données existantes sans casser les contraintes

Des non-conformités existaient déjà (étape 8a), sans statut de suivi. Ajouter
directement la contrainte « une NC a un statut » échouerait sur ces lignes.

La migration procède donc dans cet ordre :

1. ajouter les colonnes (vides) ;
2. `RunPython` : passer les NC existantes à « Ouverte » ;
3. **ensuite seulement**, ajouter les contraintes.

```python
(migrations.RunPython(open_existing_nonconformities, migrations.RunPython.noop),)
(migrations.AddConstraint(...),)
```

> Dans une migration, on utilise `apps.get_model(...)` et pas l'import direct du modèle.
> Le modèle importé reflète le code d'**aujourd'hui** ; celui de `apps.get_model` reflète
> la base **à ce stade** de l'historique des migrations.

---

## 6. Mutants équivalents

Les tests de mutation ont laissé survivre deux « mutants ». En les analysant, on constate
qu'ils ne changent **aucun comportement observable** : ce sont des **mutants équivalents**.

Exemple : retirer le contrôle de permission de la création de mesure en un clic. La
fonction appelée ensuite (`create_measure` du plan de traitement) exige la même
permission. Le refus a donc toujours lieu.

On garde quand même ce contrôle : c'est de la défense en profondeur. Si un jour la
fonction appelée changeait, la protection resterait en place. Un mutant survivant n'est
pas forcément un bug, mais il faut **toujours l'expliquer**.

---

## 7. Exercices

1. Connecté en risk manager, ouvrez une non-conformité et cliquez sur « Créer une mesure
   dans le plan ». Où retrouvez-vous la mesure ? Qui en est responsable ?
2. Essayez de clore une NC dont la mesure est « En cours » (en RSSI). Quelle raison
   s'affiche ?
3. Dans le shell Django, tentez :
   `AuditFinding.objects.filter(finding_type="OBSERVATION").update(nc_status="OPEN")`.
   Quelle erreur obtenez-vous, et quelle contrainte l'a levée ?
4. Pourquoi l'auditeur n'a-t-il pas le bouton « Définir l'action corrective » ?

---

## 8. Questions d'entretien

- **Qu'est-ce qu'une action corrective, par opposition à une correction ?** La correction
  traite l'écart constaté (restaurer la sauvegarde manquante). L'action corrective traite
  la **cause**, pour que l'écart ne se reproduise pas (instaurer un test de restauration
  mensuel).
- **Pourquoi séparer définition et clôture ?** Pour éviter qu'une personne valide son
  propre travail : c'est la séparation des tâches.
- **Pourquoi des contraintes en base si le service vérifie déjà ?** Défense en
  profondeur : la base protège aussi contre les écritures qui ne passent pas par le
  service.
- **Comment ajouter une contrainte sur une table qui contient déjà des données ?** Mettre
  d'abord les données en conformité (migration de données), puis ajouter la contrainte.
