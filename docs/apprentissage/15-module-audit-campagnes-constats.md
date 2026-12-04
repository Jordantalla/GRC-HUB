# Module d'audit : campagnes et constats

> Guide pédagogique. Objectif : comprendre comment on ajoute un **nouveau rôle** sans
> casser les autres, comment on modélise un **cycle de vie** (planifiée → en cours →
> clôturée), et comment on numérote des objets sans doublon même quand deux personnes
> cliquent en même temps.

## Sommaire

1. [Le vocabulaire de l'audit](#1-le-vocabulaire-de-laudit)
2. [Un nouveau rôle : l'Auditeur](#2-un-nouveau-rôle--lauditeur)
3. [Un cycle de vie en trois états](#3-un-cycle-de-vie-en-trois-états)
4. [Numéroter sans doublon](#4-numéroter-sans-doublon)
5. [Une règle à deux étages : service et base](#5-une-règle-à-deux-étages--service-et-base)
6. [Ne citer que ce qui est audité](#6-ne-citer-que-ce-qui-est-audité)
7. [Exercices](#7-exercices)
8. [Questions d'entretien](#8-questions-dentretien)

---

## 1. Le vocabulaire de l'audit

| Terme | Sens dans l'application |
|-------|-------------------------|
| **Campagne** | Un audit précis : un périmètre, des dates, un auditeur responsable. |
| **Critère d'audit** | Ce à quoi on compare la réalité : une exigence d'ISO 27001, une procédure interne… |
| **Constat** | Ce que l'auditeur a observé, comparé au critère. |
| **Non-conformité (NC)** | Un constat où le critère n'est pas respecté. *Majeure* : le système ne remplit plus son rôle. *Mineure* : un manquement ponctuel. |
| **Observation / piste de progrès** | Pas un écart, mais un risque d'écart ou une amélioration possible. |

Une campagne peut auditer une **évaluation de conformité** de l'application : ses
exigences deviennent alors les critères proposés pour les constats.

---

## 2. Un nouveau rôle : l'Auditeur

Tout passe par la **matrice des permissions** (`apps/organizations/permissions.py`),
la seule source de vérité :

```python
Role.AUDITOR: frozenset({Perm.ORG_VIEW, Perm.STUDY_VIEW, Perm.AUDITS_MANAGE}),
```

L'auditeur **voit** les études et la conformité, mais ne peut pas les modifier : c'est
le principe d'**indépendance**. On ne s'audite pas soi-même.

Ses constats engagent l'organisation : on ajoute donc son rôle à ceux qui exigent la
double authentification :

```python
ROLES_REQUIRING_MFA = frozenset({Role.RSSI, Role.AUDITOR})
```

Aucune vue n'a été modifiée pour cela. Le mixin `OrganizationAccessMixin` lit déjà cet
ensemble. C'est l'intérêt d'avoir **une seule source de vérité** : un changement à un
endroit s'applique partout.

> **Piège évité** : `audit.view` existait déjà et désigne le **journal d'audit**
> (l'historique des actions). La nouvelle permission s'appelle `audits.manage`. Deux mots
> qui se ressemblent, deux notions différentes : on les distingue dès le nommage.

---

## 3. Un cycle de vie en trois états

```
PLANIFIÉE ──démarrer──▶ EN COURS ──clôturer (conclusion)──▶ CLÔTURÉE (figée)
```

Chaque transition est une **fonction de service** qui vérifie l'état de départ :

```python
if campaign.status != CampaignStatus.PLANNED:
    raise AuditError("Cette campagne est déjà démarrée.")
```

Les constats ne s'enregistrent que **pendant** la campagne. Une fois clôturée, plus rien
ne bouge (règle RM-9) : un rapport d'audit remis ne doit pas changer après coup.

Le gabarit masque les boutons inutiles (« Démarrer » n'apparaît que si la campagne est
planifiée), **mais** le service refait la vérification. Masquer un bouton n'est pas une
sécurité : un utilisateur peut toujours envoyer la requête à la main.

---

## 4. Numéroter sans doublon

Les constats s'appellent C1, C2, C3… Idée naïve : `nombre de constats + 1`. Deux défauts :

1. Si un constat est archivé puis restauré, ou si un numéro manque, on peut retomber sur
   un numéro existant.
2. Si deux auditeurs valident **au même instant**, ils lisent le même maximum et
   produisent le même numéro.

La solution utilise trois protections :

```python
campaign = _lock_campaign(actor, campaign)  # SELECT … FOR UPDATE : un à la fois
number = (campaign.findings.aggregate(top=Max("number"))["top"] or 0) + 1
```

- `Max` plutôt que `count` : on part du plus grand numéro, pas du nombre d'éléments.
- Le **verrou** sur la campagne fait attendre la deuxième requête que la première ait
  fini.
- Une **contrainte d'unicité** en base (`number` unique par campagne) attrape tout ce qui
  aurait échappé aux deux premières.

---

## 5. Une règle à deux étages : service et base

Règle RM-10 : une non-conformité doit avoir une description **et** un critère.

- Le **service** la vérifie et renvoie un message clair à l'utilisateur.
- La **base de données** la vérifie aussi, par une `CheckConstraint`. Elle protège contre
  un futur script ou une erreur de programmation qui contournerait le service.

C'est la **défense en profondeur** : deux barrières indépendantes valent mieux qu'une.

---

## 6. Ne citer que ce qui est audité

Le formulaire ne propose que les exigences de l'évaluation auditée. Mais un formulaire
n'est qu'une suggestion : on peut envoyer n'importe quel identifiant. Le service relit
donc l'exigence en base **avec un filtre** :

```python
RequirementAssessment.objects.filter(pk=requirement.pk, assessment_id=campaign.assessment_id)
```

Si l'exigence appartient à une autre évaluation (ou à une autre organisation), le
résultat est vide et la requête est refusée (403). C'est la protection contre l'**IDOR**
(Insecure Direct Object Reference), déjà vue pour le socle de sécurité (guide 14).

Même logique pour l'auditeur responsable : il est relu en base, filtré par organisation,
puis on vérifie qu'il est actif et habilité (RM-11).

---

## 7. Exercices

1. Dans `apps/audits/tests/test_audits.py`, trouvez le test qui vérifie qu'un auditeur
   sans double authentification est redirigé. Pourquoi est-il dans un test à part ?
2. Remplacez `Max("number")` par `count()` dans le service, puis lancez
   `pytest apps/audits`. Quel test échoue ? Remettez le code.
3. Essayez de créer, dans le shell Django, un `AuditFinding` de type `MAJOR_NC` sans
   description, directement avec `objects.create`. Quelle erreur obtenez-vous, et qui
   l'a levée ?

---

## 8. Questions d'entretien

- **Pourquoi l'auditeur ne peut-il pas modifier les risques ?** Indépendance : il évalue
  le travail des autres ; s'il pouvait le corriger, il auditerait son propre travail.
- **Masquer un bouton suffit-il ?** Non. La vérification côté serveur est la seule qui
  compte ; le masquage améliore seulement l'expérience.
- **Comment éviter deux numéros identiques en cas d'accès simultané ?** Verrou de ligne
  (`select_for_update`) dans une transaction, plus une contrainte d'unicité en base en
  dernier recours.
- **Pourquoi archiver plutôt que supprimer un constat ?** Un audit est une preuve : on
  doit pouvoir montrer ce qui a été constaté, même si c'était une erreur corrigée ensuite.
