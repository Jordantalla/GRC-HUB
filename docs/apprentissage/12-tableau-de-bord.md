# Étape 6 — Tableau de bord

> Guide pédagogique. Objectif : comprendre ce qu'un tableau de bord GRC doit montrer,
> et trois techniques : une application **sans modèle** qui ne fait que lire, des
> **indicateurs purs** faciles à tester, et des graphiques **accessibles** sans
> JavaScript ni style en ligne.

## Sommaire

1. [À quoi sert le tableau de bord ?](#1-à-quoi-sert-le-tableau-de-bord-)
2. [Ce qu'il affiche (EF-50)](#2-ce-quil-affiche-ef-50)
3. [Une application sans modèle](#3-une-application-sans-modèle)
4. [Avant / après traitement : quel niveau retenir ?](#4-avant--après-traitement--quel-niveau-retenir-)
5. [Des graphiques accessibles (EF-50 CA4)](#5-des-graphiques-accessibles-ef-50-ca4)
6. [Réutiliser au lieu de copier](#6-réutiliser-au-lieu-de-copier)
7. [Tester les tests : la mutation](#7-tester-les-tests--la-mutation)
8. [Limites connues](#8-limites-connues)
9. [Exercices](#9-exercices)
10. [Questions d'entretien](#10-questions-dentretien)

---

## 1. À quoi sert le tableau de bord ?

Le RSSI doit pouvoir répondre en une minute, par exemple devant la direction, à trois
questions :

1. **Où en sont nos risques ?** Avant et après les mesures de sécurité.
2. **Le plan avance-t-il ?** Combien de mesures sont faites, lesquelles sont en retard.
3. **Sommes-nous conformes ?** Taux par référentiel, déclaration d'applicabilité validée.

Le tableau de bord n'invente aucune donnée : il **résume** les autres modules et renvoie
vers eux par des liens.

---

## 2. Ce qu'il affiche (EF-50)

| Section | Contenu | Exigence |
|---------|---------|----------|
| Risques | Deux matrices côte à côte (avant / après traitement), nombre de risques par niveau, risques au-dessus du seuil | CA1 |
| Plan de traitement | Mesures par statut (nombre et pourcentage), 5 mesures en retard les plus anciennes | CA3 |
| Conformité | Taux par évaluation (donc par référentiel), exigences évaluées, dernière SoA validée | CA2 |

Tous les membres le consultent (permission `org.view`).

---

## 3. Une application sans modèle

`apps/dashboard` n'a **aucune table** : pas de `models.py`, pas de migration. Elle se
compose de :

- `metrics.py` : **fonctions pures** (répartition par niveau, par statut, pourcentage) ;
- `selectors.py` : lectures, **toujours filtrées par organisation** ;
- `views.py` : une seule vue, qui assemble le tout.

Pourquoi ne pas stocker les indicateurs ? Une donnée stockée en double finit toujours
par diverger de l'originale. Ici, le volume (quelques centaines de lignes par
organisation) permet de tout recalculer à chaque affichage, avec un **nombre de requêtes
fixe** (moins de 20, vérifié par un test).

---

## 4. Avant / après traitement : quel niveau retenir ?

Un risque **non réévalué** après traitement : faut-il le cacher de la matrice
« après traitement » ? Non. Tant qu'aucun traitement n'est évalué, c'est le risque
**initial** qui subsiste. C'est la même règle que pour l'acceptation formelle (étape 4b).

Le tableau de bord le place donc à son niveau initial, avec un **astérisque** (R3*) et
une note : « 1 risque sans évaluation résiduelle ». L'information n'est pas cachée, elle
est signalée.

> L'atelier 5 d'EBIOS, lui, n'affiche que les risques réévalués : c'est un outil de
> travail de l'analyste. Le tableau de bord est un outil de **pilotage** : il doit
> montrer tous les risques.

---

## 5. Des graphiques accessibles (EF-50 CA4)

Un graphique « image » est muet pour une personne qui utilise un lecteur d'écran. Trois
choix :

1. **Les matrices sont de vrais tableaux HTML** : chaque case donne le niveau **en
   texte** (« Critique ») en plus de sa couleur, et la liste des risques.
2. **Les barres sont des éléments `<progress>`**, marqués `aria-hidden="true"`, avec la
   **valeur écrite juste à côté** : « 3 (60 %) ». La personne qui voit a la barre ; celle
   qui écoute entend la valeur, une seule fois.
3. **Aucun style en ligne** (`style="width: 60%"`) : la politique de sécurité du contenu
   (CSP) l'interdit. L'élément `<progress>` porte sa valeur dans un **attribut**, sans
   CSS calculé.

---

## 6. Réutiliser au lieu de copier

La matrice de synthèse existait déjà dans l'atelier 5. Plutôt que de la recopier :

- la fonction `risk_map` a été **déplacée** dans le noyau commun (`risk_core.risks`), avec
  une option `fallback_to_initial` pour le cas du tableau de bord ;
- le gabarit a été déplacé dans `templates/risk_core/_risk_map.html`.

L'atelier 5 et le tableau de bord utilisent maintenant le même code. Les 232 tests
d'EBIOS ont été relancés après le déplacement : c'est le filet de sécurité d'un
**refactoring**.

---

## 7. Tester les tests : la mutation

17 règles volontairement cassées (risque non réévalué oublié, astérisque absent, seuil
calculé sur le niveau initial, études archivées incluses, étude d'une autre organisation
acceptée par l'URL, mesures terminées comptées en retard, valeur absente à côté de la
barre...) : **17/17 détectées au premier passage**.

La leçon des étapes précédentes a été appliquée **dès l'écriture** des tests : chaque
test place le système dans la situation où seule la règle testée fait la différence
(par exemple, une mesure terminée **avec une échéance passée** pour vérifier qu'elle
n'est pas comptée en retard).

---

## 8. Limites connues

| Limite | Parade actuelle | À faire |
|--------|-----------------|---------|
| Une étude à la fois pour les matrices | Sélecteur d'étude | Vue consolidée si les échelles sont communes |
| Pas d'historique (évolution dans le temps) | Versions d'étude et de SoA | Instantanés périodiques des indicateurs (V2) |
| Pas d'export du tableau de bord | Page imprimable | Livrables PDF (permission `deliverable.export`) |

---

## 9. Exercices

1. **Calcul** — 8 mesures : 2 à faire, 3 en cours, 3 terminées. Quels pourcentages
   affiche le tableau de bord ? (Réponse : 25 %, 38 %, 38 % ; la somme des arrondis peut
   dépasser 100 %.)
2. **Accessibilité** — Activez le lecteur d'écran de votre système (Narrateur sous
   Windows) et parcourez le tableau « Mesures par statut ». Qu'est-ce qui est lu ?
3. **Sécurité** — Modifiez à la main l'adresse `?etude=` avec l'identifiant d'une étude
   d'une autre organisation. Que se passe-t-il, et où est-ce codé ?
4. **Conception** — Pourquoi calculer les indicateurs à chaque affichage plutôt que les
   stocker ? À partir de quel volume changeriez-vous d'avis ?

---

## 10. Questions d'entretien

- « Quels indicateurs présenteriez-vous à un comité de direction sur la sécurité ? »
- « Différence entre risque initial et risque résiduel ? »
- « Comment rendre un graphique accessible ? Qu'est-ce que le critère WCAG 1.4.1 ? »
- « Qu'est-ce qu'un refactoring ? Comment s'assurer qu'il ne casse rien ? »
- « Qu'est-ce qu'une requête N+1 et comment l'éviter avec Django ? »
