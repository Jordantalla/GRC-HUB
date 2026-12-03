# Étape 4b — Acceptation formelle des risques résiduels

> Guide pédagogique. Objectif : comprendre pourquoi l'acceptation d'un risque est un acte
> formel, et trois techniques : l'enregistrement en ajout seul, l'instantané (photo d'un
> état passé), et la suppression « protégée » qui devient un archivage.

## Sommaire

1. [Accepter un risque : de quoi parle-t-on ?](#1-accepter-un-risque--de-quoi-parle-t-on-)
2. [Les règles (EF-31, RM-5)](#2-les-règles-ef-31-rm-5)
3. [Ajout seul : une preuve qu'on ne peut pas réécrire](#3-ajout-seul--une-preuve-quon-ne-peut-pas-réécrire)
4. [L'instantané : photographier ce qui a été accepté](#4-linstantané--photographier-ce-qui-a-été-accepté)
5. [Accepté, ou à réexaminer ?](#5-accepté-ou-à-réexaminer-)
6. [Quand le risque disparaît du registre](#6-quand-le-risque-disparaît-du-registre)
7. [Tester les tests : la mutation](#7-tester-les-tests--la-mutation)
8. [Limites connues](#8-limites-connues)
9. [Exercices](#9-exercices)
10. [Questions d'entretien](#10-questions-dentretien)

---

## 1. Accepter un risque : de quoi parle-t-on ?

Après traitement, il reste presque toujours un **risque résiduel**. La direction (ici, le
RSSI au nom de l'organisation) doit dire explicitement : « nous connaissons ce risque et nous
choisissons de vivre avec ». C'est ce que demandent l'ISO 27001 (exigence 6.1.3 : les
propriétaires de risques approuvent le plan de traitement et acceptent les risques
résiduels) et l'ISO 27005.

Sans acceptation formelle, en cas d'incident, personne n'a « décidé » : c'est le problème de
**répudiation** (« je n'ai jamais validé ça »).

---

## 2. Les règles (EF-31, RM-5)

| Règle | Mise en œuvre |
|-------|---------------|
| Seul le RSSI accepte | Permission `risk.accept`, double authentification obligatoire pour ce rôle |
| On accepte le risque **résiduel** | Niveau résiduel s'il est évalué, sinon niveau initial (risque accepté en l'état) |
| Date de revue | Obligatoire, dans le futur, au plus 3 ans (choix de conception) |
| Au-dessus du seuil : commentaire obligatoire | Vérifié par le formulaire, le service ET une contrainte SQL |
| Acte réfléchi | Case « Je confirme accepter ce risque... » |
| Traçabilité | Auteur, date, commentaire, trace dans le journal d'audit |

---

## 3. Ajout seul : une preuve qu'on ne peut pas réécrire

Une acceptation ne se modifie **jamais**. Pour la revoir, on en enregistre une nouvelle ;
l'historique complet reste visible. Trois barrières, comme pour le journal d'audit
(étape 2a) :

1. **Python** : `save()` refuse de modifier un objet existant, `delete()` refuse toujours ;
   les opérations en masse (`filter(...).update()`) sont bloquées.
2. **Base de données** : des **déclencheurs SQL** (*triggers*) refusent tout UPDATE ou
   DELETE sur la table, même lancé par un script SQL direct.
3. **Journal d'audit chaîné** : l'acceptation y est tracée ; une falsification serait
   détectée.

Un test exécute même une requête SQL brute (`UPDATE treatment_riskacceptance ...`) et
vérifie que la base la **refuse**.

---

## 4. L'instantané : photographier ce qui a été accepté

On n'enregistre pas seulement « le risque R1 est accepté », mais **ce qui a été accepté** :
gravité, vraisemblance, niveau, nature (résiduel ou initial) et seuil de l'étude **au moment
de la décision**.

Pourquoi ? Si l'analyste réévalue R1 le mois suivant (G4 V1 → G4 V3), l'acceptation ne doit
pas « suivre » silencieusement : le RSSI a accepté un risque Modéré, pas un risque Critique.
L'instantané permet de comparer.

C'est le même principe qu'une facture : on y recopie le prix du jour, pas un lien vers le
prix actuel du catalogue.

---

## 5. Accepté, ou à réexaminer ?

L'état est **calculé** (fonction pure `acceptance_state`) à partir de la dernière
acceptation :

| Situation | État |
|-----------|------|
| Aucune acceptation | Non accepté |
| Évaluation actuelle ≠ instantané | À réexaminer : évaluation modifiée |
| Date de revue atteinte (le jour même compris) | À réexaminer : revue à faire |
| Sinon | Accepté (revue le ...) |

Notez la différence avec le retard d'une mesure (étape 4a) : une mesure n'est en retard
qu'**après** son échéance, tandis qu'une revue est à faire **dès** sa date.

---

## 6. Quand le risque disparaît du registre

Problème découvert pendant la conception : si l'analyste supprime le scénario d'un risque
déjà accepté, la mise à jour du registre voudrait **supprimer** le risque... mais
l'acceptation, en ajout seul, le référence et ne peut pas être supprimée.

Solution :

1. Le noyau **tente** de supprimer le risque.
2. Si Django signale qu'une donnée protégée le référence (`ProtectedError`), le risque est
   **archivé** à la place : il sort du registre, mais la preuve reste reliée.

```python
try:
    with transaction.atomic():  # point de sauvegarde
        risk.delete()
except ProtectedError:
    risk.is_archived = True
    risk.save(...)
```

Le noyau ne sait même pas **ce qui** protège le risque : il n'importe pas l'application
`treatment`. C'est générique.

Pour ne pas modifier chaque requête, le modèle `Risk` a deux gestionnaires :

- `Risk.objects` : risques **actifs** (ce que voit l'application) ;
- `Risk.all_objects` : **tous** les risques, utilisé pour la numérotation (un numéro n'est
  jamais réutilisé) et pour les liens existants.

---

## 7. Tester les tests : la mutation

17 règles volontairement cassées (acceptation ouverte au risk manager, commentaire
facultatif au-dessus du seuil, réévaluation non détectée, modification possible, numéros
réutilisés, risque retiré visible...).

- 16/17 détectées au premier passage.
- La survivante : afficher le lien « Accepter » à tous les rôles. Le test vérifiait l'absence
  du lien... sur un risque **déjà accepté**, pour lequel le lien est de toute façon masqué.
  Nouveau test sur un risque non accepté : 17/17.

Leçon (déjà vue à l'étape 4a) : un test doit placer le système dans la situation où **seule**
la règle testée empêche le mauvais comportement.

---

## 8. Limites connues

| Limite | Parade actuelle | À faire |
|--------|-----------------|---------|
| Pas de rappel automatique à l'approche de la date de revue | État « à réexaminer » sur la page | Tableau de bord, puis notifications (V3) |
| Une acceptation ne peut pas être « révoquée » explicitement | Une réévaluation la rend « à réexaminer » ; une nouvelle acceptation la remplace | Révocation tracée si le besoin apparaît |
| Les filtres de la page sont calculés en Python | Volume faible (risques d'une organisation) | Annotations en base si le volume grandit |

---

## 9. Exercices

1. **Méthode** — Un risque résiduel « Élevé » dépasse le seuil « Modéré ». Rédigez le
   commentaire d'acceptation qu'attendrait un auditeur ISO 27001.
2. **Sécurité** — Ouvrez la base de développement avec un outil SQLite et tentez de modifier
   une acceptation. Quel message obtenez-vous ? Où est-il défini ?
3. **Code** — Écrivez sur papier `acceptance_state` pour : revue le 10/01, aujourd'hui le
   10/01, évaluation inchangée.
4. **Conception** — Pourquoi les acceptations ne sont-elles pas copiées dans une nouvelle
   version de l'étude ? Donnez un argument pour et un contre.

---

## 10. Questions d'entretien

- « Qui doit accepter les risques résiduels dans un SMSI ISO 27001 ? Que doit contenir la
  décision ? »
- « Comment garantir qu'un enregistrement ne pourra jamais être modifié, même par un
  administrateur de l'application ? »
- « Qu'est-ce qu'un instantané (snapshot) et pourquoi en conserver un ? »
- « Suppression ou archivage : comment choisissez-vous ? »
- « Qu'est-ce que la non-répudiation ? »
