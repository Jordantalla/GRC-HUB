# Recette de la V1

> Guide pédagogique. Objectif : comprendre ce qu'est une **recette**, comment relier
> chaque exigence à une preuve (**traçabilité**), et deux corrections issues de la recette :
> une donnée relue en base plutôt que crue sur parole, et un tableau rendu accessible au
> clavier.

## Sommaire

1. [Qu'est-ce qu'une recette ?](#1-quest-ce-quune-recette-)
2. [La matrice de traçabilité](#2-la-matrice-de-traçabilité)
3. [Ce que la recette a trouvé](#3-ce-que-la-recette-a-trouvé)
4. [Ne pas croire l'objet reçu](#4-ne-pas-croire-lobjet-reçu)
5. [Un tableau qu'on peut faire défiler au clavier](#5-un-tableau-quon-peut-faire-défiler-au-clavier)
6. [Exercices](#6-exercices)
7. [Questions d'entretien](#7-questions-dentretien)

---

## 1. Qu'est-ce qu'une recette ?

Les tests automatiques vérifient ce que **le développeur** a pensé à tester. La recette
part de l'autre bout : on reprend **le cahier des charges** (`REQUIREMENTS.md`), critère
par critère, et on cherche la preuve que chacun est satisfait.

Ce changement de point de vue trouve des oublis qu'aucun test ne signale. Un test ne peut
pas échouer pour une fonctionnalité qui n'a jamais été écrite.

---

## 2. La matrice de traçabilité

Un tableau à trois colonnes : **exigence**, **résultat**, **preuve**. La preuve est un
fichier de tests, une commande ou une vérification manuelle décrite. Voir
[`docs/RECETTE_V1.md`](../RECETTE_V1.md).

Une astuce pour la construire vite : les tests citent les exigences dans leurs
docstrings (« EF-30 CA3 »). Une recherche de texte montre immédiatement quelle exigence
n'est citée nulle part :

```powershell
Select-String -Path apps\*\*.py, apps\*\*\*.py -Pattern "EF-20" | Measure-Object
```

C'est une piste, pas une preuve : une exigence peut être citée sans être testée. Il faut
ensuite lire chaque critère.

---

## 3. Ce que la recette a trouvé

| Écart | Cause | Leçon |
|-------|-------|-------|
| Le socle de sécurité (atelier 1) n'était pas relié au module Conformité (EF-20 CA3) | Reporté à l'étape 3b (module inexistant), puis **oublié** à l'étape 5a | Un report doit être inscrit à un endroit qu'on relit, ici la liste des limites du guide de l'étape concernée |
| Tableaux larges impossibles à faire défiler au clavier sur mobile | Vérifié à la souris uniquement | Tester aussi au clavier seul, et sur petit écran |
| Textes non préparés pour la traduction | Exigence oubliée depuis l'étape 1 | Plus le correctif est tardif, plus il coûte : ici, tous les gabarits sont concernés |
| PostgreSQL jamais essayé | Pas de base PostgreSQL en local | « Compatible » doit vouloir dire « essayé », pas « écrit pour » |

---

## 4. Ne pas croire l'objet reçu

Le service qui relie le socle à une évaluation vérifiait d'abord
`assessment.is_archived` sur l'objet qu'on lui passait. Un test a montré le piège :
l'objet avait été lu **avant** l'archivage, il disait donc « non archivée ». Le service
acceptait un lien interdit.

Correction : le service **relit l'évaluation en base**, filtrée par organisation :

```python
assessment = Assessment.objects.filter(
    pk=assessment.pk, organization_id=study.organization_id
).first()
```

Deux protections d'un coup : l'état est **frais**, et une évaluation d'une autre
organisation n'est même pas trouvée (anti-IDOR). C'est la même règle que pour les
entrées d'un formulaire : **ce qui vient de l'extérieur du service ne fait pas foi**.

---

## 5. Un tableau qu'on peut faire défiler au clavier

Sur un téléphone, un tableau de 6 colonnes ne tient pas : il défile dans son cadre. Avec
une souris ou un doigt, aucun souci. Au clavier seul, le cadre n'est pas atteignable par
Tab : les colonnes de droite restent invisibles (critère WCAG 2.1.1 « Clavier »).

La correction, dans `static/js/app.js` :

- seuls les cadres qui **débordent vraiment** deviennent atteignables (`tabindex="0"`) :
  sur grand écran, inutile d'ajouter un arrêt de tabulation par tableau ;
- ils reçoivent un rôle (`region`) et un nom tiré de la légende du tableau, pour que le
  lecteur d'écran annonce « Biens supports (tableau défilant) » ;
- le calcul est refait quand la fenêtre change de taille et après une mise à jour htmx.

Sans JavaScript, rien ne casse : le tableau défile toujours à la souris et au doigt
(amélioration progressive).

---

## 6. Exercices

1. **Recette** — Choisissez une exigence de `REQUIREMENTS.md` et retrouvez le test qui la
   prouve. Le test échouerait-il si la règle était supprimée ?
2. **Clavier** — Réduisez la fenêtre à la largeur d'un téléphone, ouvrez l'atelier 1 et
   parcourez la page avec Tab seulement. Faites défiler un tableau avec les flèches.
3. **Sécurité** — Pourquoi relire l'évaluation en base au lieu de comparer
   `assessment.organization_id` ? Imaginez qui pourrait fournir un objet trompeur.

---

## 7. Questions d'entretien

- « Différence entre tests automatisés et recette ? »
- « Qu'est-ce qu'une matrice de traçabilité des exigences ? »
- « Qu'est-ce qu'une vulnérabilité IDOR ? Comment l'éviter dans un service ? »
- « Comment rendre une zone défilante accessible au clavier ? »
