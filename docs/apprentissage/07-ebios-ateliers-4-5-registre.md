# Étape 3d — EBIOS Risk Manager, ateliers 4 et 5 : scénarios opérationnels et registre des risques

> Guide pédagogique. Objectif : comprendre la fin de la méthode EBIOS RM (de la menace au
> risque traité) et quatre techniques : séparer « calculer » et « appliquer », stocker une
> valeur dérivée sans la laisser se périmer, trier avec `Case/When`, et le piège du
> verrouillage avec agrégat.

## Sommaire

1. [Les ateliers 4 et 5 en quelques mots](#1-les-ateliers-4-et-5-en-quelques-mots)
2. [Le modèle de données](#2-le-modèle-de-données)
3. [La vraisemblance d'un risque (RM-4)](#3-la-vraisemblance-dun-risque-rm-4)
4. [Mettre à jour le registre : calculer, montrer, puis appliquer](#4-mettre-à-jour-le-registre--calculer-montrer-puis-appliquer)
5. [Le traitement et l'évaluation résiduelle](#5-le-traitement-et-lévaluation-résiduelle)
6. [Stocker une valeur calculée sans qu'elle se périme](#6-stocker-une-valeur-calculée-sans-quelle-se-périme)
7. [Trier par niveau : le piège du zéro](#7-trier-par-niveau--le-piège-du-zéro)
8. [Verrouiller : le piège de PostgreSQL](#8-verrouiller--le-piège-de-postgresql)
9. [Tester les tests : la mutation](#9-tester-les-tests--la-mutation)
10. [Limites connues](#10-limites-connues)
11. [Exercices](#11-exercices)
12. [Questions d'entretien](#12-questions-dentretien)

---

## 1. Les ateliers 4 et 5 en quelques mots

| Atelier | Question | Résultat |
|---------|----------|----------|
| 4 | **Comment**, techniquement, l'attaquant procède-t-il ? Avec quelle **vraisemblance** ? | Scénarios opérationnels (mode opératoire, biens supports visés, V1 à V4 justifiée) |
| 5 | Quel est le **risque** ? Que **décide**-t-on ? | Registre des risques, cartographie gravité × vraisemblance, stratégie de traitement, risque résiduel |

Un scénario **stratégique** (atelier 3) dit « un groupe cybercriminel chiffre le dossier
patient en passant par l'éditeur ». Ses scénarios **opérationnels** (atelier 4) disent
« par un courriel piégé », « par une vulnérabilité du VPN »... Chacun a sa vraisemblance.

---

## 2. Le modèle de données

```
Scénario stratégique ──< Scénario opérationnel >──< Biens supports
        │ (un pour un)
        ▼
      Risque  (registre, application risk_core)
```

Choix important : le **risque** appartient au **noyau commun** (`risk_core`), pas à EBIOS.
C'est le scénario stratégique qui pointe vers son risque, et non l'inverse. Ainsi, le noyau
n'a jamais besoin de « connaître » EBIOS : une autre méthode (MEHARI, prévue en V2) pourra
alimenter le même registre. C'est l'**inversion de dépendance** (le « D » de SOLID).

Un risque a un **numéro** (R1, R2...) qui ne change pas d'une version de l'étude à l'autre :
c'est grâce à lui que la copie d'une version relie chaque scénario à **son** nouveau risque.

---

## 3. La vraisemblance d'un risque (RM-4)

> La vraisemblance d'un risque est celle de son scénario opérationnel **le plus vraisemblable**.

Pourquoi le maximum ? Il suffit qu'**un** chemin d'attaque réussisse. Le calcul est fait par
la base de données, en une seule requête pour tous les scénarios :

```python
StrategicScenario.objects.annotate(max_likelihood=Max("operational_scenarios__likelihood"))
```

L'analyste peut **retenir** une autre valeur (il sait par exemple qu'une double
authentification rend un scénario moins probable), mais il doit la **justifier**. Les deux
valeurs restent affichées : la valeur calculée n'est jamais cachée.

Le niveau du risque vient ensuite de la matrice de l'étude (RM-1) : G4 × V3 → « Critique ».

---

## 4. Mettre à jour le registre : calculer, montrer, puis appliquer

Quand les ateliers changent (nouveau scénario, vraisemblance modifiée, scénario supprimé), le
registre doit suivre. Deux façons de faire :

| Approche | Problème |
|----------|----------|
| Mettre à jour automatiquement à chaque saisie | L'analyste ne voit pas qu'un risque a été **supprimé** ou que son évaluation résiduelle a été effacée. |
| **Calculer un plan, l'afficher, l'appliquer sur demande** | ✅ Rien n'arrive sans que l'analyste l'ait vu et décidé. |

Le code est découpé en deux :

1. `plan_register_sync(scénarios, risques)` : une **fonction pure**. Elle compare et renvoie
   un plan : risques à créer, à mettre à jour (avec le détail : « gravité G4 → G2 »), à
   retirer. Aucun accès à la base : on la teste avec de simples objets.
2. `sync_register(...)` : le **service**. Il verrouille l'étude, recalcule le plan, l'applique
   en une transaction et écrit **une** trace d'audit qui liste chaque risque concerné.

La page de l'atelier 5 affiche le plan ; le bouton envoie une requête **POST** (une requête
GET ne doit jamais modifier de données : un simple lien, ou un robot qui suit les liens,
pourrait sinon déclencher la mise à jour).

---

## 5. Le traitement et l'évaluation résiduelle

Pour chaque risque, l'analyste choisit une **stratégie** :

| Stratégie | Sens | Exemple |
|-----------|------|---------|
| Réduire | Ajouter des mesures | Sauvegardes hors ligne, double authentification |
| Transférer | Faire porter par un tiers | Assurance cyber |
| Éviter | Supprimer l'activité risquée | Couper la télémaintenance |
| Accepter | Vivre avec, en connaissance de cause | **Justification obligatoire** |

Puis il évalue le **risque résiduel** (après mesures). Règles vérifiées par le service
(fonctions pures de `risk_core/risks.py`) :

- gravité **et** vraisemblance, ou aucune des deux (une contrainte SQL le vérifie aussi) ;
- une justification ;
- jamais **pire** que le risque initial : un traitement réduit le risque, il ne l'augmente pas.

Si une mise à jour du registre rend l'évaluation résiduelle incohérente (la gravité initiale
a baissé sous la gravité résiduelle), elle est **effacée et signalée** (« évaluation
résiduelle à refaire »), mais sa justification est conservée pour être relue.

---

## 6. Stocker une valeur calculée sans qu'elle se périme

À l'étape 3c, le niveau de menace était **calculé à l'affichage**. Ici, le niveau de risque
est **stocké** en base. Pourquoi cette différence ? Parce que le registre doit être **filtré
et trié** par niveau (EF-12), et la base ne peut filtrer que sur ce qu'elle stocke.

Le danger d'une valeur stockée : qu'elle devienne fausse. Une seule fonction,
`_refresh_levels`, la recalcule, et elle est appelée **partout** où une donnée source
change : décision de l'analyste, mise à jour du registre, **changement de la matrice** de
l'étude. Un test vérifie ce dernier cas, le plus facile à oublier.

---

## 7. Trier par niveau : le piège du zéro

Les niveaux sont des textes (`"LOW"`, `"CRITICAL"`...) : un tri alphabétique donnerait
« CRITICAL » avant « HIGH » avant « LOW »... sans rapport avec la gravité. On donne donc un
rang à chaque niveau avec `Case/When` :

```python
Case(
    *[When(level=level, then=Value(rank)) for level, rank in RISK_LEVEL_RANK.items()],
    default=Value(-1),  # « non évalué »
    output_field=IntegerField(),
)
```

Le piège : « Faible » a le rang **0**. Avec `default=Value(0)`, un risque non évalué serait
classé **comme** un risque faible. Le test de mutation l'a révélé (voir §9) : un test
compare maintenant précisément un risque « Faible » et un risque non évalué.

---

## 8. Verrouiller : le piège de PostgreSQL

Deux analystes qui cliquent en même temps sur « Mettre à jour le registre » ne doivent pas
créer deux fois le même risque. La première version verrouillait les scénarios avec
`select_for_update()`... sur une requête contenant un **agrégat** (`Max`). SQLite l'accepte,
mais **PostgreSQL le refuse** (`FOR UPDATE is not allowed with GROUP BY clause`).

Solution : toute écriture dans une étude verrouille **d'abord la ligne de l'étude**
(`lock_editable_study`). Ce verrou unique sérialise déjà tous les écrivains : le second
analyste attend, puis voit « Le registre est déjà à jour ». Le verrou sur les scénarios
était donc inutile, et a été retiré.

Leçon : la base de développement (SQLite) n'est pas la base de production (PostgreSQL) ;
certains comportements diffèrent.

---

## 9. Tester les tests : la mutation

17 règles ont été volontairement cassées (minimum au lieu de maximum pour RM-4, risque
résiduel pire accepté, acceptation sans justification, risque d'une autre étude
modifiable, copie qui relie le scénario à l'**ancien** risque...).

- Premier passage : 15/17 détectées. Les deux survivantes :
  - le tri « non évalué = Faible » (§7) ;
  - le sélecteur de risque non filtré par étude : les tests vérifiaient un accès depuis une
    **autre organisation** (bloqué plus tôt), pas depuis **une autre étude de la même
    organisation**.
- Après ajout de deux tests : 17/17.

---

## 10. Limites connues

| Limite | Parade actuelle | À faire |
|--------|-----------------|---------|
| Pas encore de plan de traitement (EF-24 CA3, EF-30) | Stratégie et justification par risque | Module « mesures » relié aux risques |
| L'acceptation n'est pas encore un acte formel daté et signé (`RiskAcceptance`) | Justification obligatoire, trace d'audit | Acceptation en ajout seul, avec date de revue |
| La mise à jour du registre est manuelle | Plan affiché, avertissement sur l'atelier 5 | Rappel sur le tableau de bord |
| Le registre ne mentionne qu'EBIOS RM | Modèle `Risk` indépendant de la méthode | MEHARI en V2 |

---

## 11. Exercices

1. **Méthode** — Pour le scénario stratégique « vol de données patients par un prestataire »,
   rédigez deux scénarios opérationnels et cotez leur vraisemblance. Quelle est la
   vraisemblance du risque selon RM-4 ?
2. **Code** — Dans `workshop5.py`, lisez `plan_register_sync` et écrivez sur papier le plan
   obtenu si l'on supprime l'unique scénario opérationnel d'un risque.
3. **Base de données** — Pourquoi le niveau de risque est-il stocké alors que le niveau de
   menace (étape 3c) ne l'est pas ? Donnez un cas où stocker serait une erreur.
4. **Sécurité** — Pourquoi la mise à jour du registre est-elle une requête POST, et pas un
   simple lien ?

---

## 12. Questions d'entretien

- « Quelles sont les quatre stratégies de traitement d'un risque ? Quand accepter un risque ? »
- « Qu'est-ce que le risque résiduel ? Peut-il être supérieur au risque initial ? »
- « Pourquoi séparer une fonction pure de calcul et un service qui écrit en base ? »
- « Avez-vous déjà rencontré une différence de comportement entre la base de développement et
  celle de production ? »
- « Comment garantir qu'une valeur dérivée stockée reste cohérente avec ses sources ? »
