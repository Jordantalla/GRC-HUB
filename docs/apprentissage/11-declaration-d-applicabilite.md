# Étape 5b — Déclaration d'applicabilité (SoA)

> Guide pédagogique. Objectif : comprendre la déclaration d'applicabilité de
> l'ISO 27001, et deux techniques : la **version figée** (instantané en ajout seul) et
> l'**empreinte cryptographique** (SHA-256) pour détecter une altération.

## Sommaire

1. [La SoA : de quoi parle-t-on ?](#1-la-soa--de-quoi-parle-t-on-)
2. [Ce que fait l'application (EF-42)](#2-ce-que-fait-lapplication-ef-42)
3. [Ne rien saisir deux fois : déduire au lieu de recopier](#3-ne-rien-saisir-deux-fois--déduire-au-lieu-de-recopier)
4. [Valider = figer une version](#4-valider--figer-une-version)
5. [L'empreinte SHA-256](#5-lempreinte-sha-256)
6. [Faire évoluer une donnée existante : la migration en trois temps](#6-faire-évoluer-une-donnée-existante--la-migration-en-trois-temps)
7. [Tester les tests : la mutation](#7-tester-les-tests--la-mutation)
8. [Limites connues](#8-limites-connues)
9. [Exercices](#9-exercices)
10. [Questions d'entretien](#10-questions-dentretien)

---

## 1. La SoA : de quoi parle-t-on ?

La **déclaration d'applicabilité** (*Statement of Applicability*) est un document
**obligatoire** de l'ISO/IEC 27001 (§6.1.3 d). Pour chacune des 93 mesures de l'annexe A,
elle indique :

| Colonne | Exemple |
|---------|---------|
| La mesure est-elle retenue ? | Oui |
| Pourquoi (ou pourquoi pas) ? | « Risque R3 (rançongiciel) », « Exigence légale (RGPD) », « Aucun local : hébergement externalisé » |
| Est-elle mise en œuvre ? | Partiellement |

C'est souvent le **premier document** qu'un auditeur de certification demande : il
relie l'analyse de risques (pourquoi) aux mesures (quoi).

---

## 2. Ce que fait l'application (EF-42)

1. Depuis une évaluation ISO 27001 : bouton « Déclaration d'applicabilité (SoA) ».
2. La page affiche la SoA **de travail** (elle suit l'évaluation) et la liste de ce qui
   empêche encore de la valider (mesures non décidées, justifications manquantes).
3. Le RSSI clique sur « Valider la SoA », coche la confirmation : une **version 1** est
   figée, horodatée, à son nom.
4. Si l'évaluation change ensuite, la page indique « Modifiée depuis la dernière
   validation » ; une nouvelle validation crée la version 2. La version 1 reste
   consultable, identique.

---

## 3. Ne rien saisir deux fois : déduire au lieu de recopier

Le statut de conformité contient déjà l'information :

| Statut de l'exigence | Applicable | Mise en œuvre |
|----------------------|------------|---------------|
| Conforme | Oui | Mise en œuvre |
| Partiellement conforme | Oui | Partiellement mise en œuvre |
| Non conforme | Oui | Non mise en œuvre |
| Non applicable | Non | Exclue |
| Non évaluée | À décider | — |

Si l'on demandait de saisir aussi « applicable : oui/non » dans la SoA, les deux
pourraient se contredire (exigence « conforme » mais « exclue » de la SoA). Une
information = **un seul endroit**. Seule la **justification** est une nouvelle donnée :
elle a son propre champ, distinct du commentaire (le constat d'audit).

---

## 4. Valider = figer une version

La SoA de travail change à chaque modification de l'évaluation. Ce que le RSSI a
**signé**, en revanche, ne doit jamais changer. D'où le modèle `SoAVersion` :

- le contenu est **copié** (instantané JSON) au moment de la validation ;
- la table est en **ajout seul**, comme le journal d'audit (étape 2a) et les acceptations
  de risque (étape 4b) : `save()` refuse une modification, `delete()` refuse toujours, et
  des **déclencheurs SQL** bloquent UPDATE et DELETE même en SQL direct ;
- l'état est **calculé** en comparant la dernière version au contenu actuel :
  « jamais validée », « à jour », « modifiée depuis la validation ».

Règles de validation (dans le service, pas seulement dans la page) :

- RSSI uniquement (permission `soa.validate`, double authentification obligatoire) ;
- toutes les mesures décidées et justifiées (inclusion comme exclusion) ;
- évaluation non archivée ;
- refus si rien n'a changé depuis la dernière version (pas de doublon).

---

## 5. L'empreinte SHA-256

Une **fonction de hachage** transforme un contenu de n'importe quelle taille en une
empreinte de taille fixe (64 caractères hexadécimaux pour SHA-256). Changer une seule
lettre du contenu change complètement l'empreinte.

```python
canonical = json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
hashlib.sha256(canonical.encode("utf-8")).hexdigest()
```

Le mot important est **canonique** : le même contenu doit toujours produire le même
texte. `sort_keys=True` trie les clés : `{"a": 1, "b": 2}` et `{"b": 2, "a": 1}` donnent
la même empreinte. Sans cela, l'empreinte dépendrait d'un détail sans importance.

L'empreinte est :

1. stockée avec la version ;
2. **recalculée** à chaque affichage : « Contenu intact » ou « Contenu altéré » ;
3. inscrite dans le **journal d'audit chaîné**. Même un administrateur qui contournerait
   les déclencheurs pour modifier la version ET son empreinte serait trahi par le journal.

> Une empreinte n'est pas une signature électronique : elle prouve que le contenu n'a pas
> changé, pas **qui** l'a produit. Ici, le « qui » est assuré par l'authentification
> (double facteur) et le journal d'audit.

---

## 6. Faire évoluer une donnée existante : la migration en trois temps

À l'étape 5a, une exclusion était justifiée dans le **commentaire**. À l'étape 5b, la
règle porte sur la nouvelle colonne **justification**. Si l'on ajoutait directement la
nouvelle contrainte, les exclusions existantes (justification vide) la violeraient et la
migration échouerait.

D'où trois temps, dans une seule migration :

1. retirer l'ancienne contrainte et ajouter la colonne `justification` ;
2. **recopier** le commentaire dans la justification pour les exclusions existantes
   (`RunPython`) ;
3. ajouter la nouvelle contrainte.

C'est le schéma classique « élargir → migrer les données → resserrer ».

---

## 7. Tester les tests : la mutation

16 règles volontairement cassées (inclusion sans justification, justification « vide »
faite d'espaces, empreinte dépendant de l'ordre des clés, changement jamais détecté,
validation ouverte au risk manager, version figée modifiable, intégrité jamais
contrôlée...).

- 15/16 détectées au premier passage.
- La survivante : afficher « Valider la SoA » à tous les rôles. Le test vérifiait que le
  risk manager ne voyait pas le bouton... sur une SoA **incomplète**, où il est de toute
  façon masqué. Le test complète désormais la SoA d'abord : 16/16.

Troisième fois que cette leçon revient (4a, 4b, 5a) : c'est le piège le plus fréquent
des tests d'interface.

---

## 8. Limites connues

| Limite | Parade actuelle | À faire |
|--------|-----------------|---------|
| Pas d'export (PDF, tableur) de la SoA | Page imprimable, version consultable | Livrables (permission `deliverable.export`) |
| Justifications saisies une par une (93 mesures) | Lien « Modifier » sur chaque ligne | Saisie groupée si le besoin apparaît |
| La recopie commentaire → justification n'est pas testée automatiquement | Base de développement migrée sans erreur | Outil de test de migrations si les migrations de données se multiplient |
| Empreinte ≠ signature électronique | Authentification forte + journal chaîné | Signature qualifiée hors du périmètre V1 |

---

## 9. Exercices

1. **Méthode** — Rédigez trois justifications d'inclusion de styles différents (risque,
   obligation légale, bonne pratique) et une justification d'exclusion acceptable.
2. **Code** — Dans un terminal Python, calculez l'empreinte de `[{"a": 1}]` puis de
   `[{"a": 2}]`. Combien de caractères diffèrent ?
3. **Sécurité** — Pourquoi recalculer l'empreinte à l'affichage si la table est déjà en
   ajout seul ? Contre quel acteur cela protège-t-il ?
4. **Conception** — Pourquoi la SoA validée n'est-elle pas simplement l'évaluation
   « verrouillée » ? Donnez un avantage et un inconvénient des deux approches.

---

## 10. Questions d'entretien

- « Qu'est-ce qu'une déclaration d'applicabilité ? Que doit-elle contenir ? »
- « Faut-il justifier les mesures retenues, ou seulement les exclusions ? »
- « Qu'est-ce qu'une fonction de hachage ? Différence avec un chiffrement ? Avec une
  signature ? »
- « Comment faire évoluer une contrainte de base de données quand des données existantes
  ne la respectent pas ? »
- « Comment prouver qu'un document validé il y a un an n'a pas été modifié ? »
