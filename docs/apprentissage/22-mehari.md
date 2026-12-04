# MEHARI : une seconde méthode sur le même registre

> Guide pédagogique. Objectif : ajouter la méthode MEHARI à côté d'EBIOS RM **sans modifier
> le noyau des risques**, comprendre sa logique (exposition, impact, mesures) et voir comment
> un même registre sert deux méthodes.

## Sommaire

1. [MEHARI en quelques lignes](#1-mehari-en-quelques-lignes)
2. [Ce que l'application reprend, et ce qu'elle ne reprend pas](#2-ce-que-lapplication-reprend-et-ce-quelle-ne-reprend-pas)
3. [La règle de calcul, une fonction pure](#3-la-règle-de-calcul-une-fonction-pure)
4. [Un scénario, un risque : le registre se met à jour seul](#4-un-scénario-un-risque--le-registre-se-met-à-jour-seul)
5. [Deux méthodes, un noyau : l'ADR-002 mise à l'épreuve](#5-deux-méthodes-un-noyau--ladr-002-mise-à-lépreuve)
6. [Ne pas mélanger les méthodes](#6-ne-pas-mélanger-les-méthodes)
7. [Exercices](#7-exercices)
8. [Questions d'entretien](#8-questions-dentretien)

---

## 1. MEHARI en quelques lignes

MEHARI est une méthode d'analyse des risques publiée par le CLUSIF (Club de la sécurité de
l'information français). Là où EBIOS RM part de l'**attaquant** (qui ? dans quel but ? par
quel chemin ?), MEHARI part des **scénarios** et des **mesures déjà en place**.

Chaque scénario est coté deux fois :

| Étape | Cotation | Question posée |
|-------|----------|----------------|
| Sans aucune mesure | **Exposition naturelle** (1 à 4) | Ce scénario arrive-t-il souvent dans notre situation ? |
| | **Impact intrinsèque** (1 à 4) | À quel point ferait-il mal ? |
| Avec les mesures en place | **Potentialité** | Dissuasion et prévention le rendent moins probable. |
| | **Impact** | Confinement, palliation et récupération limitent les dégâts. |

Exemple : le vol d'un portable de médecin est fréquent (exposition 4) et grave (impact 3).
Si le disque est chiffré (prévention très efficace) et les documents sauvegardés
(récupération efficace), la potentialité descend à 2 et l'impact à 2.

---

## 2. Ce que l'application reprend, et ce qu'elle ne reprend pas

La règle **RM-PI-3** du projet impose de vérifier la licence d'un contenu avant de l'intégrer.
La licence de la **base de connaissances** MEHARI (catalogue de scénarios, questionnaires
d'audit, grilles de calcul) n'a pas pu être confirmée. Décision prise avec l'utilisateur :

- **repris** : les principes de la méthode, publics et non protégeables (les cinq types de
  mesures, la logique « avant / après mesures ») ;
- **non repris** : tout le contenu du CLUSIF. L'utilisateur saisit ses propres scénarios, et
  la règle de réduction est une **simplification de l'auteur**, annoncée comme telle dans
  l'aide de la page.

> **Leçon professionnelle.** « C'est en ligne » ne veut pas dire « c'est libre ». Dans un
> projet réel, on vérifie la licence d'une norme, d'une base de données ou d'une bibliothèque
> **avant** de l'intégrer, et on documente la décision.

---

## 3. La règle de calcul, une fonction pure

`apps/mehari/rules.py` ne lit pas la base de données : comme `scales.py` ou `mapping.py`, il
reçoit des nombres et rend des nombres.

```python
REDUCTION = {1: 0, 2: 0, 3: 1, 4: 2}


def reduced(intrinsic, efficacies, *, name):
    return max(1, _rating(intrinsic, name) - reduction(efficacies))
```

| Efficacité de la meilleure mesure | Niveaux retirés |
|-----------------------------------|-----------------|
| aucune, 1 (insuffisante), 2 (moyenne) | 0 |
| 3 (efficace) | 1 |
| 4 (très efficace) | 2 |

Trois choix à remarquer :

- **la meilleure mesure compte, pas la somme** : trois mesures moyennes ne valent pas une
  mesure très efficace ;
- **plancher à 1** (`max(1, …)`) : le risque zéro n'existe pas ;
- **`bool` refusé** : en Python, `True` vaut `1`. Sans le test `isinstance(value, bool)`,
  une case à cocher mal branchée deviendrait une cotation.

Une règle métier s'ajoute : si une mesure **réduit** une cotation, sa description est
obligatoire (`existing_measures`). Sans preuve, un auditeur ne peut pas vérifier le calcul.

---

## 4. Un scénario, un risque : le registre se met à jour seul

Avec EBIOS RM, le registre se remplit à l'atelier 5, par un bouton « Mettre à jour le
registre » : un risque dépend de plusieurs objets (scénario stratégique, événement redouté,
scénarios opérationnels), qu'on termine dans des ateliers différents.

Avec MEHARI, un scénario contient **tout** ce qui définit son risque. Le service met donc le
registre à jour dans la **même transaction** que l'enregistrement :

| Action sur le scénario | Effet sur le registre (fonction du noyau) |
|------------------------|-------------------------------------------|
| Création | `create_method_risk` : nouveau risque R1, R2… |
| Modification | `refresh_method_risk` : gravité et vraisemblance recalculées ; traitement et propriétaire conservés |
| Suppression | `withdraw_method_risk` : risque supprimé, ou **archivé** s'il a été accepté formellement |

Correspondance des axes : **impact → gravité**, **potentialité → vraisemblance**. La matrice,
les échelles et le seuil d'acceptation de l'étude servent sans changement : le noyau ne sait
même pas qu'il travaille pour MEHARI.

> **Transaction.** Si la trace d'audit ou le risque ne peut pas être écrit, le scénario ne
> l'est pas non plus : un test vérifie qu'une erreur de validation ne laisse aucun risque
> orphelin dans le registre.

---

## 5. Deux méthodes, un noyau : l'ADR-002 mise à l'épreuve

L'ADR-002 avait été écrite à l'étape 3 : « le registre des risques est indépendant de la
méthode ». Elle était **proposée** ; MEHARI est le test qui la valide. Bilan des
modifications du noyau `risk_core` :

- une valeur ajoutée à `StudyMethod` (`MEHARI`) ;
- un choix de méthode à la création de l'étude ;
- un garde-fou contre le mélange des méthodes (section suivante).

Aucune ligne du noyau n'importe `apps.mehari`. La copie des scénarios lors d'une nouvelle
version passe par le même mécanisme qu'EBIOS RM :

```python
# apps/mehari/apps.py
register_version_copier(copy_mehari_content)
```

C'est le principe d'**inversion des dépendances** : le noyau définit un point d'extension, et
chaque méthode s'y branche.

---

## 6. Ne pas mélanger les méthodes

Que se passe-t-il si quelqu'un tape à la main l'adresse de l'atelier 1 EBIOS RM d'une étude
MEHARI ? Ou envoie un formulaire de scénario MEHARI vers une étude EBIOS RM ? Deux barrières :

| Couche | Mécanisme | Résultat |
|--------|-----------|----------|
| Page | `StudyMixin.study_method` : chaque page de méthode déclare la sienne | 404, comme une étude inexistante |
| Service | `lock_editable_study(actor, study, method=…)` : paramètre **obligatoire** | `PermissionDenied` |

Le paramètre est volontairement **obligatoire** (sans valeur par défaut) : un futur
développeur qui ajouterait un service sans y penser obtiendrait une erreur immédiate, pas une
faille silencieuse. Les contre-épreuves de l'étape le confirment : retirer l'une ou l'autre
barrière fait échouer des tests.

---

## 7. Exercices

1. Chargez la démonstration et ouvrez l'étude MEHARI. Pourquoi l'hameçonnage reste-t-il
   « critique » alors que deux mesures sont déclarées ?
2. Dans le scénario « Panne de climatisation », passez la palliation de 3 à 4. Que deviennent
   l'impact, le niveau de risque et la ligne R3 du registre ?
3. Dans `rules.py`, remplacez `max(...)` par une somme des réductions dans `reduction()`,
   puis lancez `pytest apps/mehari/tests/test_rules.py`. Quel test échoue, et quelle règle
   métier protège-t-il ? (Annulez ensuite avec `git checkout`.)
4. Ouvrez à la main l'adresse `…/atelier-1/` d'une étude MEHARI. Quel code HTTP obtenez-vous,
   et quelle ligne de `risk_core/views.py` le produit ?

---

## 8. Questions d'entretien

- **Quelle différence entre EBIOS RM et MEHARI ?** EBIOS RM part des sources de risque et des
  chemins d'attaque ; MEHARI part des scénarios et mesure l'effet des mesures en place.
  Toutes deux sont compatibles avec l'ISO/IEC 27005.
- **Pourquoi ne pas reprendre la base de connaissances MEHARI ?** Sa licence n'a pas été
  vérifiée ; intégrer un contenu protégé sans droit exposerait le projet. On a gardé les
  principes et documenté la simplification.
- **Comment avez-vous ajouté une méthode sans modifier le noyau ?** Le registre ne connaît
  aucune méthode : chaque méthode pointe vers le risque (lien un pour un) et s'enregistre
  auprès du noyau pour la copie des versions (inversion des dépendances).
- **Pourquoi un paramètre obligatoire plutôt qu'une valeur par défaut ?** Un oubli doit
  provoquer une erreur visible pendant le développement, pas une faille en production
  (*fail securely*).
