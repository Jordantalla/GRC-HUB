# Rapport d'audit et plan de traitement : une permission par livrable

> Guide pédagogique. Objectif : ajouter deux livrables en réutilisant le moteur de l'étape 13,
> et comprendre une question de sécurité fréquente : **comment donner un droit précis à un
> rôle sans lui en donner d'autres ?**

## Sommaire

1. [Les deux livrables](#1-les-deux-livrables)
2. [Le problème des droits de l'auditeur](#2-le-problème-des-droits-de-lauditeur)
3. [Un document ne doit pas en dire plus que la page](#3-un-document-ne-doit-pas-en-dire-plus-que-la-page)
4. [Réutiliser plutôt que réécrire](#4-réutiliser-plutôt-que-réécrire)
5. [Un piège de test : les parenthèses dans un PDF](#5-un-piège-de-test--les-parenthèses-dans-un-pdf)
6. [Exercices](#6-exercices)
7. [Questions d'entretien](#7-questions-dentretien)

---

## 1. Les deux livrables

| Livrable | Pour qui | Référence |
|----------|----------|-----------|
| Rapport de campagne d'audit | Direction, audités, auditeur de certification | ISO 19011 (contenu d'un rapport d'audit), ISO/IEC 27001 §9.2 |
| Plan de traitement des risques | Direction, responsables de mesures | ISO/IEC 27001 §6.1.3 e) |

Le rapport suit l'ordre recommandé par l'ISO 19011 : objectifs, périmètre, critères,
constats, conclusion. Tant que la campagne n'est pas clôturée, il porte la mention
**« document de travail »** : un document lu hors de l'application doit dire lui-même s'il
est définitif.

---

## 2. Le problème des droits de l'auditeur

À l'étape 13, la permission `deliverable.export` était donnée au RSSI, au risk manager et au
lecteur, **pas à l'auditeur**. Or l'auditeur est le premier intéressé par son rapport.

Trois options étaient possibles :

| Option | Conséquence |
|--------|-------------|
| Donner `deliverable.export` à l'auditeur | Il exporte aussi le registre des risques, la SoA et le plan : **plus que nécessaire** |
| Ne rien changer | L'auditeur doit demander son propre rapport au RSSI : peu pratique |
| **Créer une permission dédiée** `audits.report_export` | L'auditeur exporte son rapport, et rien d'autre |

La troisième option a été choisie par l'utilisateur. C'est le principe du **moindre
privilège** : chaque rôle reçoit exactement les droits dont il a besoin.

Dans le code, une seule ligne change par rôle, dans la **source unique de vérité** :

```python
# apps/organizations/permissions.py
AUDITS_REPORT_EXPORT = "audits.report_export"

Role.AUDITOR: frozenset({..., Perm.AUDITS_REPORT_EXPORT}),
```

Et le test de la matrice, écrit **indépendamment** du code, reçoit la ligne attendue :

```python
Perm.AUDITS_REPORT_EXPORT: {R, M, A, L},  # pas le contributeur
```

> **Piège de nommage.** Dans les gabarits, `can.audits_report_export` est transformé en
> `audits.report_export` en remplaçant le **premier** `_` par un point. Un nom comme
> `audit_report.export` serait donc devenu `audit.report_export` : permission introuvable,
> bouton jamais affiché. D'où un nom dans l'espace `audits.`.

---

## 3. Un document ne doit pas en dire plus que la page

Sur la page d'une campagne, la liste des preuves (noms de fichiers compris) n'est montrée
qu'aux rôles qui peuvent les **télécharger** ; le lecteur n'en voit que le nombre. Un nom de
fichier peut être sensible (« audit-paie-salaires-direction.xlsx »).

Le rapport applique **la même règle** :

```python
can_see_evidence = role_has_permission(self.membership.role, Perm.AUDITS_EVIDENCE_DOWNLOAD)
evidence = list(selectors.evidence_of(campaign)) if can_see_evidence else None
```

Le même rapport est donc légèrement différent selon le rôle de la personne qui l'exporte.
Un test le vérifie : le lecteur voit « 1 preuve(s) jointe(s) », mais ni l'intitulé ni le nom
du fichier.

> **Règle générale.** Un export est une autre porte vers les mêmes données. Il doit
> appliquer **les mêmes contrôles** que l'écran, sinon il devient le chemin de contournement.

Pour qui peut les voir, chaque preuve est listée avec son **empreinte SHA-256** : un
lecteur du rapport peut vérifier que le fichier conservé est bien celui qui a été déposé.

---

## 4. Réutiliser plutôt que réécrire

Ces deux livrables n'ont demandé **aucun nouveau mécanisme de sécurité** :

| Besoin | Réutilisé de |
|--------|--------------|
| Trouver la campagne dans l'organisation courante (anti-IDOR) | `CampaignMixin` (module d'audit) |
| Vérifier la connexion, l'organisation et la permission | `OrganizationAccessMixin` |
| Tracer l'export, interdire le cache | `_DeliverableMixin` (étape 13) |
| Produire le PDF et le Word | `pdf.py`, `word.py` (étape 13) |
| Calculer le retard d'une mesure | `treatment.rules.days_overdue` (même règle que l'écran) |

Seuls les deux livrables (`audit_report`, `treatment_plan` dans `deliverables.py`) sont
nouveaux. Moins de code nouveau, c'est moins de risques d'erreur.

---

## 5. Un piège de test : les parenthèses dans un PDF

Un test cherchait « R1 — Étude « SI clinique » (v1) » dans le texte du PDF, sans le trouver.
Raison : dans un fichier PDF, le texte est écrit entre parenthèses, `(Bonjour) Tj` ; une
parenthèse **du texte** est donc échappée : `\(v1\)`.

L'utilitaire de test `pdf_text` déséchappe désormais ces caractères :

```python
return text.replace(r"\(", "(").replace(r"\)", ")")
```

Leçon : quand un test échoue, il faut regarder **la donnée réelle** (ici le flux PDF
décompressé) avant de modifier le code de l'application.

---

## 6. Exercices

1. Dans la démonstration, exportez le rapport de l'audit interne en tant que risk manager,
   puis en tant que lecteur. Quelle section diffère ? Pourquoi ?
2. Ouvrez le plan de traitement exporté : quelles mesures sont « en retard » ? Vérifiez sur
   l'écran du plan avec le filtre « En retard uniquement ».
3. Dans `apps/exports/views.py`, remplacez `Perm.AUDITS_REPORT_EXPORT` par
   `Perm.DELIVERABLE_EXPORT` et lancez `pytest apps/exports`. Quels tests échouent ? Quelle
   décision protègent-ils ? (Annulez ensuite avec `git checkout`.)
4. Clôturez une campagne : que devient la mention « document de travail » du rapport ?

---

## 7. Questions d'entretien

- **Comment donner un droit à un rôle sans lui en donner trop ?** En découpant les
  permissions par action ou par livrable sensible, et en gardant une matrice unique, testée
  par un tableau écrit indépendamment du code.
- **Pourquoi le rapport d'audit ne liste-t-il pas toujours les preuves ?** Parce qu'un export
  ne doit pas révéler plus que l'écran : le lecteur ne voit pas les noms de fichiers sur la
  page, il ne les voit pas non plus dans le document.
- **Que contient un rapport d'audit selon l'ISO 19011 ?** Objectifs, périmètre, critères,
  constats, conclusion, et l'identification de l'audit (dates, auditeurs, audités).
- **Comment avez-vous évité de dupliquer la règle de retard ?** Le livrable appelle la même
  fonction pure que l'écran (`days_overdue`) : une seule règle, un seul endroit à corriger.
