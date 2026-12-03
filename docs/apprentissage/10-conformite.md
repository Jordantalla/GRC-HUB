# Étape 5a — Conformité : référentiels et évaluations

> Guide pédagogique. Objectif : comprendre ce qu'est une évaluation de conformité, et
> trois techniques : charger des données de référence depuis des fichiers (migration de
> données, chargement idempotent), calculer un taux sans erreur d'arrondi, et réutiliser
> le service d'une autre application au lieu de dupliquer ses règles.

## Sommaire

1. [Conformité : de quoi parle-t-on ?](#1-conformité--de-quoi-parle-t-on-)
2. [Ce que fait l'application (EF-40, EF-41)](#2-ce-que-fait-lapplication-ef-40-ef-41)
3. [Droit d'auteur : pourquoi des intitulés reformulés](#3-droit-dauteur--pourquoi-des-intitulés-reformulés)
4. [Charger un référentiel : idempotent et sans suppression silencieuse](#4-charger-un-référentiel--idempotent-et-sans-suppression-silencieuse)
5. [Le taux de conformité (RM-7)](#5-le-taux-de-conformité-rm-7)
6. [Une mesure en un clic : réutiliser un service](#6-une-mesure-en-un-clic--réutiliser-un-service)
7. [Tester les tests : la mutation](#7-tester-les-tests--la-mutation)
8. [Limites connues](#8-limites-connues)
9. [Exercices](#9-exercices)
10. [Questions d'entretien](#10-questions-dentretien)

---

## 1. Conformité : de quoi parle-t-on ?

L'**analyse de risques** (EBIOS RM, étapes 3) part des menaces : « que peut-il nous
arriver ? ». La **conformité** part d'un référentiel : « respectons-nous ce que la norme
ou la loi demande ? ». Les deux se rejoignent dans le **plan de traitement** : une même
mesure (ex. « sauvegardes hors ligne ») réduit un risque ET répond à une exigence.

| Référentiel | Nature | Contenu chargé |
|-------------|--------|----------------|
| ISO/IEC 27001:2022, annexe A | Norme (volontaire, certifiable) | 93 mesures en 4 thèmes : organisationnelles (A.5), liées aux personnes (A.6), physiques (A.7), technologiques (A.8) |
| Directive NIS2 (UE) 2022/2555, art. 21 §2 | Loi européenne (obligatoire pour les entités concernées) | 10 points a) à j) : analyse de risques, incidents, continuité, chaîne d'approvisionnement... |

---

## 2. Ce que fait l'application (EF-40, EF-41)

1. Les référentiels sont présents dès l'installation (`python manage.py migrate`).
2. Le RSSI ou le risk manager crée une **évaluation** : un nom, un périmètre, un
   référentiel. Une ligne « non évaluée » est créée pour chaque exigence.
3. Pour chaque exigence : un **statut**, un **commentaire** (obligatoire si « non
   applicable ») et les **mesures associées**.
4. La page affiche le **taux** global et par thème, et des filtres (statut, thème).
5. Sur une exigence non conforme : « Créer une mesure » (en un clic).
6. Chaque action est tracée dans le journal d'audit, en phrase lisible :
   « 21.2.b : Non évaluée → Partiellement conforme ».

Tous les membres consultent ; seuls le RSSI et le risk manager modifient
(permission `compliance.edit`).

---

## 3. Droit d'auteur : pourquoi des intitulés reformulés

Le texte des normes ISO est **protégé** et vendu. Copier les intitulés officiels de
l'annexe A dans un dépôt public serait une contrefaçon. Le projet stocke donc
uniquement (RM-PI-1) :

- les **identifiants** (A.5.1, A.8.13...), qui sont des faits ;
- des **intitulés reformulés** par l'auteur ;
- un lien vers la source officielle et une mention (`license_note`) affichée sur la page
  « Référentiels ».

La directive NIS2 est un texte de **droit de l'Union** : sa réutilisation est autorisée
(RM-PI-3). Les points a) à j) sont tout de même résumés, pour rester lisibles.

---

## 4. Charger un référentiel : idempotent et sans suppression silencieuse

Les référentiels sont des fichiers JSON dans `referentials/` :

```json
{
  "schema_version": 1,
  "code": "NIS2",
  "version": "2022/2555",
  "themes": [
    {"ref": "21.2", "title": "...", "requirements": [{"ref": "21.2.a", "title": "..."}]}
  ]
}
```

Le chargeur (`apps/compliance/loader.py`) est appelé deux fois :

- par une **migration de données** (`0002_chargement_des_referentiels.py`), pour que les
  référentiels existent dès l'installation ;
- par la commande `python manage.py load_referentials`, après une correction de fichier.

Trois propriétés importantes :

| Propriété | Signification | Mise en œuvre |
|-----------|---------------|---------------|
| **Idempotent** | Relancer le chargement ne crée pas de doublons | `update_or_create` sur (code, version), comparaison exigence par exigence |
| **Tout ou rien** | Un fichier invalide ne laisse rien à moitié chargé | `@transaction.atomic` : la moindre erreur annule tout |
| **Pas de suppression silencieuse** | Une exigence disparue du fichier n'est pas effacée | Le chargement s'arrête avec un message ; une nouvelle version de norme se charge comme un **nouveau** référentiel |

Pourquoi ne pas supprimer ? Des évaluations font référence à l'exigence : la supprimer
effacerait des constats d'audit. C'est la même philosophie que l'archivage (étape 4b).

> **Astuce Django** : dans une migration, on n'utilise pas les modèles importés
> directement, mais les modèles « historiques » fournis par `apps.get_model(...)`
> (l'état de la base à ce moment-là). Le chargeur accepte donc les modèles en paramètre.

---

## 5. Le taux de conformité (RM-7)

```
taux = (conformes + ½ × partiellement conformes) ÷ exigences applicables
```

Exemple : 4 conformes, 2 partielles, 1 non conforme, 1 non applicable, 1 non évaluée.

- Applicables : 9 − 1 (non applicable) = **8**
- Points : 4 + 2 × ½ = **5**
- Taux : 5 ÷ 8 = **62,5 %**

Deux choix de conception :

1. **« Non évaluée » compte pour 0.** Sinon, une évaluation où l'on n'a renseigné qu'une
   exigence conforme afficherait 100 %. Le nombre d'exigences évaluées est affiché à côté.
2. **Calcul exact en fractions** (`fractions.Fraction`), arrondi seulement à l'affichage,
   « au plus proche » : 1/16 = 6,25 % devient 6,3 %. Avec les nombres à virgule
   flottante, `round(6.25, 1)` donne 6.2 (arrondi « bancaire » et approximation binaire).

La fonction `summarize` est **pure** : elle reçoit une liste de statuts et renvoie un
résumé, sans toucher à la base. Elle se teste donc en quelques lignes.

---

## 6. Une mesure en un clic : réutiliser un service

Le bouton « Créer une mesure » appelle `create_measure_for`, qui :

1. vérifie que l'exigence est non conforme ou partiellement conforme ;
2. appelle **le service du plan de traitement** (`treatment.services.create_measure`) avec
   des valeurs proposées : intitulé de l'exigence, responsable = vous, échéance à 90 jours ;
3. associe la mesure à l'exigence et trace l'action ;
4. vous redirige vers la page de modification de la mesure, pour la compléter.

Pourquoi ne pas créer la mesure directement avec `SecurityMeasure.objects.create(...)` ?
Parce que toutes les règles du plan de traitement (numérotation verrouillée, responsable
valide, trace d'audit...) seraient contournées ou dupliquées. **Une règle = un seul
endroit.**

Le sens des dépendances est aussi voulu : `compliance` importe `treatment`, jamais
l'inverse. La fiche d'une mesure affiche ses exigences grâce au lien inverse
`measure.requirement_assessments`, sans importer `compliance`.

---

## 7. Tester les tests : la mutation

23 règles volontairement cassées (partielle comptée pour 1, « non applicable » incluse,
arrondi bancaire, exigence disparue tolérée, évaluation ouverte aux contributeurs, verrou
sans filtre d'organisation, mesure d'une autre organisation acceptée...).

- 22/23 détectées au premier passage.
- La survivante : afficher « Créer une mesure » sur **toutes** les exigences. Le test
  vérifiait l'absence du bouton... pour un **lecteur**, qui de toute façon ne voit aucun
  bouton. Nouveau test avec un risk manager et une exigence conforme : 23/23.

Même leçon qu'aux étapes 4a et 4b : placez le système dans la situation où **seule** la
règle testée empêche le mauvais comportement.

---

## 8. Limites connues

| Limite | Parade actuelle | À faire |
|--------|-----------------|---------|
| Pas de déclaration d'applicabilité (SoA) | Statut « non applicable » justifié | Étape 5b : SoA validée par le RSSI, figée |
| Pas de correspondance ISO 27001 ↔ NIS2 | Une mesure peut être associée aux deux | V2 (modèle prévu dans l'architecture) |
| Pas de saisie du texte officiel par l'utilisateur (RM-PI-2) | Lien vers la source officielle | Si le besoin apparaît |
| Pas d'historique par exigence à l'écran | Journal d'audit (chaque changement de statut) | Historique filtré par exigence |

---

## 9. Exercices

1. **Calcul** — Thème de 8 exigences : 3 conformes, 2 partielles, 1 non conforme,
   2 non applicables. Calculez le taux. (Réponse : 4 ÷ 6 = 66,7 %.)
2. **Code** — Ajoutez au fichier NIS2 une exigence fictive « 21.2.k » dans une copie de
   test, lancez `load_referentials` : que se passe-t-il pour une évaluation NIS2
   existante ? Supprimez-la ensuite du fichier : quel message obtenez-vous ?
3. **Sécurité** — Pourquoi la ligne d'évaluation est-elle cherchée **dans** l'évaluation
   elle-même déjà cherchée **dans** l'organisation ? Que se passerait-il sinon ?
4. **Méthode** — Rédigez la justification d'une exigence « non applicable » (ex. A.7.x
   pour une organisation entièrement hébergée dans le nuage) qu'accepterait un auditeur.

---

## 10. Questions d'entretien

- « Quelle différence entre analyse de risques et évaluation de conformité ? Comment les
  relier ? »
- « Qu'est-ce que l'annexe A de l'ISO 27001:2022 ? Combien de mesures, quels thèmes ? »
- « À qui s'applique NIS2 ? Que demande l'article 21 ? »
- « Qu'est-ce qu'une opération idempotente ? Pourquoi est-ce important pour un import ? »
- « Pourquoi éviter les nombres à virgule flottante pour un pourcentage affiché dans un
  rapport d'audit ? »
