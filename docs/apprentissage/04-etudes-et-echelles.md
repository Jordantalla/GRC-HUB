# Étape 3a — Le noyau commun : études de risques et échelles de cotation

> Guide pédagogique. Objectif : comprendre comment traduire en code les notions de
> base de l'appréciation des risques (ISO 31000, ISO/IEC 27005, EBIOS RM) et comment
> protéger une décision une fois qu'elle a été validée.

## Sommaire

1. [Ce que l'on construit, et pourquoi d'abord](#1-ce-que-lon-construit-et-pourquoi-dabord)
2. [Les notions métier](#2-les-notions-métier)
3. [Un modèle de base pour toutes les données métier](#3-un-modèle-de-base-pour-toutes-les-données-métier)
4. [Les fonctions pures : le cœur des calculs](#4-les-fonctions-pures--le-cœur-des-calculs)
5. [Une matrice cohérente : la monotonie](#5-une-matrice-cohérente--la-monotonie)
6. [Le cycle de vie d'une étude](#6-le-cycle-de-vie-dune-étude)
7. [Figer une étude validée sans faille](#7-figer-une-étude-validée-sans-faille)
8. [Les versions : une chaîne sans embranchement](#8-les-versions--une-chaîne-sans-embranchement)
9. [Bogues trouvés par les tests](#9-bogues-trouvés-par-les-tests)
10. [Limites connues](#10-limites-connues)
11. [Exercices](#11-exercices)
12. [Questions d'entretien](#12-questions-dentretien)

---

## 1. Ce que l'on construit, et pourquoi d'abord

L'étape 3 complète (cinq ateliers EBIOS RM) est trop grosse pour être livrée et vérifiée
d'un bloc. Elle est découpée en incréments : **3a** (ce guide) pose le **socle** sur
lequel tous les ateliers s'appuieront :

- l'**étude de risques** : le conteneur de toute l'analyse ;
- les **échelles de cotation** et la **matrice de risque** : l'outil de mesure.

Ce socle est **indépendant de la méthode** : MEHARI (V2) réutilisera les mêmes études,
échelles et matrice. C'est l'ADR-002 de `docs/ARCHITECTURE.md`.

---

## 2. Les notions métier

| Notion | Définition | Dans le code |
|--------|------------|--------------|
| **Gravité** (G1 à G4) | Importance des conséquences si le risque se réalise. | `gravity_levels` |
| **Vraisemblance** (V1 à V4) | Probabilité que le risque se réalise. | `likelihood_levels` |
| **Matrice de risque** | Tableau qui associe à chaque couple (gravité, vraisemblance) un niveau de risque. | `matrix` (4 × 4) |
| **Niveau de risque** | Faible, modéré, élevé, critique. | `RiskLevel` |
| **Seuil d'acceptation** | Niveau maximal acceptable sans justification renforcée (EF-31). | `acceptance_threshold` |

Dans ISO/IEC 27005, définir ces échelles fait partie de l'établissement des **critères
de risque** : sans critères communs, deux analystes ne coteraient pas un même risque de
la même façon.

---

## 3. Un modèle de base pour toutes les données métier

`OrganizationScopedModel` (`apps/organizations/models.py`) est un modèle **abstrait** :
Django ne crée pas de table pour lui, mais recopie ses champs dans chaque modèle qui en hérite.

```python
class RiskStudy(OrganizationScopedModel):  # hérite de id, organization, created_by...
    name = models.CharField("nom", max_length=200)
```

Ainsi, **impossible d'oublier** l'organisation propriétaire (cloisonnement), l'identifiant
UUID (non devinable), le « qui a créé / modifié » et l'archivage (suppression logique).

---

## 4. Les fonctions pures : le cœur des calculs

`apps/risk_core/scales.py` ne lit ni n'écrit dans la base :

```python
def risk_level(matrix, gravity: int, likelihood: int) -> RiskLevel:
    _check_rating(gravity, "La gravité")
    _check_rating(likelihood, "La vraisemblance")
    return RiskLevel(matrix[gravity - 1][likelihood - 1])
```

Pourquoi `gravity - 1` ? En Python, les listes commencent à l'indice **0** : le niveau G1
est à la position 0. Et pourquoi `_check_rating` ? Parce que `matrix[-1]` ne provoque
**pas** d'erreur en Python : il renvoie le **dernier** élément. Une gravité « 0 » donnerait
silencieusement le résultat de G4 ! Valider les entrées évite ce piège.

> **Détail amusant** — `_check_rating` refuse aussi `True`. En Python, `bool` est un
> sous-type de `int` : `True == 1`. Sans ce contrôle, `risk_level(matrix, True, 1)`
> fonctionnerait.

Les tests (`tests/test_scales.py`) vérifient **les 16 cases** de la matrice par défaut,
avec des valeurs attendues écrites à la main, et toutes les valeurs hors échelle.

---

## 5. Une matrice cohérente : la monotonie

Imaginez une matrice où un risque **plus grave** obtient un niveau **plus faible** : elle
produirait des priorités absurdes. `validate_matrix` impose donc la **monotonie** :
en se déplaçant vers une gravité ou une vraisemblance plus forte, le niveau ne peut
jamais baisser.

```
        V1      V2      V3      V4
G2   Faible  Modéré  Modéré  Faible   ← refusé : baisse de V3 à V4
```

Le message d'erreur indique **la case fautive**, pour que l'utilisateur sache quoi corriger.

Un test « de propriété » (`test_toute_matrice_validee_est_monotone`) génère 256 matrices
et vérifie que la fonction accepte **exactement** les matrices monotones, en comparant
avec un calcul indépendant.

---

## 6. Le cycle de vie d'une étude

```
Brouillon ──démarrer──> En cours ──valider (RSSI)──> Validée (FIGÉE)
                                                        │
                           nouvelle version (v+1) <─────┘
```

- **Brouillon** : on cadre l'étude et on ajuste les échelles.
- **En cours** : on conduit les ateliers.
- **Validée** : le RSSI valide ; l'étude devient une **référence** (preuve d'audit).
- **Archivée** : indépendant du statut ; masque l'étude sans jamais l'effacer.

La validation passe par une **page de confirmation** : une action aux conséquences
importantes ne doit pas partir d'un clic involontaire.

---

## 7. Figer une étude validée sans faille

Règle RM-8 : une étude validée n'est plus modifiable. Naïvement, on écrirait :

```python
if study.status == "VALIDATED":  # study a été chargé par la vue...
    raise StudyError(...)
```

Problème : `study` est une **copie en mémoire**, chargée au début de la requête. Si le
RSSI valide l'étude entre-temps, la copie est **périmée** et le contrôle passe à tort.
C'est une faille de type **TOCTOU** (*Time Of Check to Time Of Use*).

Solution, dans chaque service :

```python
study = _lock(actor, study)  # relit l'étude en base ET la verrouille
_ensure_editable(study)  # le contrôle porte sur l'état réel
```

`select_for_update()` verrouille la ligne jusqu'à la fin de la transaction : personne ne
peut la valider pendant qu'on la modifie. Le test `test_meme_objet_perime_refuse` le prouve.

En complément, une **contrainte SQL** garantit qu'une étude « validée » a toujours un
auteur et une date de validation : même une écriture directe en base ne peut pas créer
une validation anonyme.

---

## 8. Les versions : une chaîne sans embranchement

Pour faire évoluer une étude validée, on crée la **version suivante** : une copie de
travail (v2) qui pointe vers la précédente (v1). Les échelles sont **copiées**, pas
partagées : modifier la v2 ne touche jamais la v1 figée.

```python
previous_version = models.OneToOneField("self", ...)
```

`OneToOneField` (et non `ForeignKey`) : une version ne peut avoir **qu'une seule**
suivante. Si deux personnes cliquent en même temps sur « Créer une nouvelle version »,
la base refuse la seconde (contrainte d'unicité) ; le service transforme cette erreur
technique en message clair grâce à un **point de sauvegarde** (`transaction.atomic()` imbriqué).

---

## 9. Bogues trouvés par les tests

1. **Unicité du nom et accents.** Le premier code utilisait `name__iexact` (comparaison
   insensible à la casse). Le test avec « Étude » et « étude » a échoué : sous SQLite,
   `iexact` ne gère que les lettres **ASCII**. Correction : comparaison en Python avec
   `str.casefold()`, qui connaît toutes les lettres Unicode.
2. **Mise en page mobile.** Dans le navigateur, la page des échelles débordait
   horizontalement : un `<fieldset>` refuse par défaut de rétrécir sous la largeur de son
   contenu (`min-width: min-content`). Correction CSS : `min-width: 0`.

**Tests par mutation** : 10 défauts ont été introduits volontairement dans le code
(filtre d'organisation retiré, gel désactivé, validation ouverte au risk manager,
relecture en base supprimée, seuil `<=` changé en `<`...). Chacun a été détecté par au
moins un test.

---

## 10. Limites connues

| Limite | Parade actuelle | À faire |
|--------|-----------------|---------|
| Nombre de niveaux fixé à 4. | Libellés, matrice et seuil modifiables. | Le rendre configurable si un besoin réel apparaît. |
| Gel appliqué par l'application, pas par la base (RR10). | Relecture verrouillée, tests, journal d'audit. | Déclencheur SQL si le modèle de menace l'exige. |
| Sur mobile, le menu latéral précède le contenu : un message d'erreur n'est pas visible sans défiler. | Les erreurs sont annoncées aux lecteurs d'écran (`role="alert"`). | Revoir la navigation mobile (guide UI/UX). |
| La copie d'une version ne reprend que les échelles. | Les ateliers n'existent pas encore. | Étendre `create_new_version` à chaque nouvel atelier (3b à 3d). |

---

## 11. Exercices

1. **Lecture** — Dans `scales.py`, que renvoie `risk_level(DEFAULT_MATRIX, 3, 2)` ?
   Vérifiez avec `python manage.py shell`.
2. **Piège Python** — Dans le shell, tapez `[10, 20, 30][-1]`. Pourquoi est-ce dangereux
   pour une matrice de risque ? Quelle ligne de `scales.py` nous en protège ?
3. **Nouveau test** — Écrivez un test vérifiant qu'un **contributeur** ne peut pas
   démarrer une étude (`services.start_study` doit lever `PermissionDenied`).
4. **Réflexion** — Pourquoi la validation est-elle réservée au RSSI et non au risk manager
   qui a conduit l'étude ? (Indice : séparation des tâches, ISO/IEC 27001 A.5.3.)

---

## 12. Questions d'entretien

- « Comment définissez-vous les critères de risque dans ISO/IEC 27005 ? »
- « Qu'est-ce qu'une matrice de risque monotone, et pourquoi l'imposer ? »
- « Qu'est-ce qu'une faille TOCTOU ? Comment l'évitez-vous dans une application web ? »
- « Comment garantissez-vous qu'un livrable validé n'est plus modifié ? »
- « Qu'est-ce qu'un test par mutation, et qu'apporte-t-il par rapport à la couverture de code ? »
