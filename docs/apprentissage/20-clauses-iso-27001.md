# Clauses 4 à 10 de l'ISO 27001 : une règle métier, quatre endroits

> Guide pédagogique. Objectif : ajouter au référentiel les exigences du **système de
> management** (clauses 4 à 10) et comprendre comment une seule règle (« jamais non
> applicable ») se traduit dans le fichier de données, le modèle, le formulaire, le
> service et la migration.

## Sommaire

1. [Clauses ou annexe A : quelle différence ?](#1-clauses-ou-annexe-a--quelle-différence-)
2. [Un champ, déclaré dans le fichier JSON](#2-un-champ-déclaré-dans-le-fichier-json)
3. [La règle à chaque étage](#3-la-règle-à-chaque-étage)
4. [Ne rien casser : SoA et évaluations existantes](#4-ne-rien-casser--soa-et-évaluations-existantes)
5. [Le piège de la migration 0002](#5-le-piège-de-la-migration-0002)
6. [Décision R3 : l'auditeur lit le journal](#6-décision-r3--lauditeur-lit-le-journal)
7. [Exercices](#7-exercices)
8. [Questions d'entretien](#8-questions-dentretien)

---

## 1. Clauses ou annexe A : quelle différence ?

L'ISO/IEC 27001 a deux parties :

| Partie | Contenu | Peut-on l'exclure ? |
|--------|---------|---------------------|
| Clauses 4 à 10 | Le **système de management** (SMSI) : contexte, direction, appréciation des risques, audit interne, revue de direction, amélioration | **Non** : toutes sont exigées pour la certification |
| Annexe A | 93 **mesures de sécurité** (contrôle d'accès, sauvegardes…) | Oui, si on le justifie dans la **SoA** |

Jusqu'ici, l'application ne connaissait que l'annexe A. Or un audit de certification
commence par les clauses : un organisme qui n'a jamais tenu de revue de direction (9.3)
n'est pas certifiable, même avec d'excellentes sauvegardes.

> **Droit d'auteur.** Comme pour l'annexe A, le fichier ne contient que les numéros et des
> intitulés **reformulés** (RM-PI-1). Le texte de la norme reste à consulter chez l'ISO.

---

## 2. Un champ, déclaré dans le fichier JSON

Les clauses sont ajoutées **dans le même référentiel** que l'annexe A
(`referentials/iso27001-2022.json`), en tête. Une évaluation couvre donc toute la norme,
et un constat d'audit peut viser une clause.

Pour les distinguer, chaque thème de clause porte un drapeau :

```json
{
  "ref": "9",
  "title": "Évaluation des performances",
  "mandatory": true,
  "requirements": [
    {"ref": "9.2.1", "title": "Conduire des audits internes à intervalles planifiés"}
  ]
}
```

Le chargeur (`apps/compliance/loader.py`) recopie ce drapeau sur chaque exigence du thème,
dans un nouveau champ du modèle :

```python
mandatory = models.BooleanField("obligatoire", default=False)
```

`default=False` : NIS2 et l'annexe A, qui n'ont pas le drapeau, ne changent pas.

---

## 3. La règle à chaque étage

« Une exigence obligatoire n'est jamais non applicable » apparaît à quatre endroits, et
chacun a sa raison :

| Étage | Fichier | Rôle |
|-------|---------|------|
| Formulaire | `forms.py` | **Confort** : le choix « Non applicable » et la justification de SoA disparaissent |
| Service | `services.py` | **Sécurité** : refuse même une requête forgée qui contournerait le formulaire |
| Chargeur | `loader.py` | **Cohérence** : refuse de rendre obligatoire une exigence déjà « non applicable » |
| Tests | `test_clauses.py` | **Preuve** : chaque étage est vérifié, y compris une valeur forgée |

Le formulaire ne suffit jamais : un utilisateur peut envoyer n'importe quelle requête HTTP.
C'est pourquoi le service refait la vérification :

```python
if merged["status"] == ComplianceStatus.NOT_APPLICABLE and item.requirement.mandatory:
    raise ComplianceError("L'exigence … est obligatoire : …")
```

> **Pourquoi pas une contrainte SQL ?** La règle mêle deux tables : le statut est sur la
> ligne d'évaluation, le drapeau sur l'exigence. Une contrainte `CHECK` ne voit qu'une
> ligne d'une table. Il faudrait un déclencheur ; pour un projet de cette taille, le
> service (seule porte d'écriture) et ses tests suffisent.

---

## 4. Ne rien casser : SoA et évaluations existantes

**La SoA.** Elle ne concerne que l'annexe A. Le sélecteur filtre donc les clauses :

```python
items = _items(assessment).filter(requirement__mandatory=False)
```

Conséquence vérifiée par un test : une SoA validée avant l'étape 10 a **exactement** le
même contenu après, son empreinte SHA-256 est inchangée, elle reste « à jour ».

**Les évaluations existantes.** La migration `0006_clauses_4_a_10` recharge le référentiel,
puis ajoute à chaque évaluation une ligne « non évaluée » par clause manquante. Elle ne
modifie et ne supprime rien. On la teste en l'appelant **deux fois** : la seconde ne doit
rien ajouter (on dit qu'elle est *idempotente*).

**Les taux.** Le taux global couvre toute l'évaluation. Deux taux s'y ajoutent :
« système de management » et « annexe A ». Sans eux, 95 % de mesures conformes pourraient
masquer un SMSI à 0 %.

---

## 5. Le piège de la migration 0002

Sur une base neuve, Django applique les migrations dans l'ordre :

1. `0002` charge le fichier JSON (qui contient déjà les clauses) ;
2. `0005` ajoute le champ `mandatory` ;
3. `0006` recharge le fichier et marque les clauses.

À l'étape 1, le modèle *historique* (le modèle tel qu'il était à la migration 0002) n'a pas
encore le champ. Écrire `mandatory=True` provoquerait une erreur. Le chargeur vérifie donc
que le champ existe :

```python
has_mandatory = any(f.name == "mandatory" for f in requirement_model._meta.fields)
```

Leçon : une migration de données qui appelle du code de l'application doit fonctionner avec
**tous** les états passés du modèle.

---

## 6. Décision R3 : l'auditeur lit le journal

La recette V2 avait relevé que l'auditeur ne pouvait pas consulter le journal d'audit.
Décision : il le peut désormais, en lecture seule. Le changement tient en une ligne de
`apps/organizations/permissions.py` (`Perm.AUDIT_VIEW` ajoutée au rôle `AUDITOR`).

Ce qui reste protégé : l'adresse IP et le navigateur ne sont pas affichés (minimisation des
données), et la page n'accepte aucune écriture (un test vérifie qu'un `POST` est refusé).

---

## 7. Exercices

1. Ouvrez l'évaluation ISO 27001 de démonstration. Quelles clauses sont en écart ? Le taux
   « système de management » vous paraît-il cohérent avec le taux global ?
2. Ouvrez la clause 9.3.1 : le choix « Non applicable » est-il proposé ? Et pour A.7.1 ?
3. Dans `services.py`, remplacez `and item.requirement.mandatory` par `and False`, puis
   lancez `pytest apps/compliance/tests/test_clauses.py`. Quel test échoue ? Pourquoi le
   test du formulaire, lui, passe-t-il encore ? (Remettez la ligne ensuite.)
4. Ajoutez `"mandatory": true` au thème `A.7` du fichier JSON et lancez
   `python manage.py load_referentials`. Que se passe-t-il si une évaluation a déclaré
   A.7.1 « non applicable » ? (Annulez ensuite la modification avec `git checkout`.)

---

## 8. Questions d'entretien

- **Quelle est la différence entre les clauses 4 à 10 et l'annexe A ?** Les clauses
  décrivent le système de management, toujours exigé ; l'annexe A liste des mesures, dont
  certaines peuvent être exclues si la SoA le justifie.
- **Pourquoi valider la même règle dans le formulaire ET dans le service ?** Le formulaire
  guide l'utilisateur ; le service protège les données, car une requête peut être forgée.
- **Qu'est-ce qu'une migration idempotente ?** Une migration qu'on peut relancer sans
  effet supplémentaire : elle n'ajoute que ce qui manque.
- **Pourquoi l'auditeur peut-il lire le journal, mais pas le lecteur ?** L'examen des
  traces fait partie de l'audit (ISO 27001 §8.15), et l'auditeur a la double
  authentification obligatoire ; le lecteur n'en a pas besoin (moindre privilège).
