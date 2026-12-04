# Traduire une application Django : marquer, extraire, traduire, compiler

> Guide pédagogique. Objectif : comprendre comment l'interface passe du français à
> l'anglais sans dupliquer une seule page, et pourquoi certaines choses, comme le journal
> d'audit, ne doivent **jamais** changer de langue.

## Sommaire

1. [Le principe : une seule page, plusieurs catalogues](#1-le-principe--une-seule-page-plusieurs-catalogues)
2. [Marquer les textes](#2-marquer-les-textes)
3. [`gettext` ou `gettext_lazy` ?](#3-gettext-ou-gettext_lazy-)
4. [Les variables : jamais de f-string](#4-les-variables--jamais-de-f-string)
5. [Les pluriels](#5-les-pluriels)
6. [Un mot, deux sens : le contexte](#6-un-mot-deux-sens--le-contexte)
7. [Ce qui ne se traduit pas](#7-ce-qui-ne-se-traduit-pas)
8. [Nombres et dates](#8-nombres-et-dates)
9. [Le cycle de travail](#9-le-cycle-de-travail)
10. [Exercices](#10-exercices)
11. [Questions d'entretien](#11-questions-dentretien)

---

## 1. Le principe : une seule page, plusieurs catalogues

Le code et les gabarits restent écrits **en français**. Chaque texte destiné à
l'utilisateur est « marqué ». Django cherche ensuite sa traduction dans un **catalogue**
de la langue active :

```
locale/en/LC_MESSAGES/django.po   ← fichier texte : français → anglais (on l'édite)
locale/en/LC_MESSAGES/django.mo   ← version compilée, lue par Django (on ne l'édite pas)
```

Une entrée du `.po` ressemble à ceci :

```po
#: .\templates\treatment\plan.html
msgid "Plan de traitement"
msgstr "Treatment plan"
```

`msgid` est le texte français (la **clé**), `msgstr` sa traduction. Si une traduction
manque, Django affiche le français : l'application ne casse jamais, elle est seulement
partiellement traduite.

La langue active vient de la préférence de l'utilisateur (sélecteur en haut de page,
enregistré dans son compte). Avant la connexion, un cookie la retient.

---

## 2. Marquer les textes

| Où | Comment |
|----|---------|
| Gabarit, texte simple | `{% translate "Enregistrer" %}` |
| Gabarit, texte avec variables | `{% blocktranslate with name=study.name %}Étude « {{ name }} »{% endblocktranslate %}` |
| Python (vue, service) | `_("Étude introuvable.")` avec `from django.utils.translation import gettext as _` |
| Modèle, formulaire | `verbose_name=_("échéance")` avec `gettext_lazy as _` |

Règle d'or : **une phrase entière par entrée**. Couper une phrase en morceaux
(« Revue du » + date + « enregistrée ») empêche le traducteur de changer l'ordre des
mots, et l'anglais ne met pas les mots dans le même ordre que le français.

---

## 3. `gettext` ou `gettext_lazy` ?

`gettext` traduit **tout de suite**, dans la langue active à cet instant.
`gettext_lazy` renvoie un objet « paresseux » qui ne se traduit qu'au moment de
l'affichage.

```python
class Measure(models.Model):
    due_date = models.DateField(_("échéance"))  # gettext_lazy
```

Cette ligne s'exécute **une seule fois**, au démarrage du serveur. Avec `gettext`, le
libellé serait figé dans la langue du démarrage (le français) pour tout le monde. Avec
`gettext_lazy`, chaque utilisateur le voit dans sa langue.

En résumé :

- code exécuté **à chaque requête** (vues, services) → `gettext` ;
- code exécuté **au chargement** (modèles, formulaires, constantes de module) →
  `gettext_lazy`.

---

## 4. Les variables : jamais de f-string

```python
# Faux : la phrase contient déjà la valeur, aucune clé ne peut correspondre au catalogue.
messages.success(request, _(f"La mesure {ref} a été créée."))

# Juste : la clé est fixe, la valeur est insérée APRÈS la traduction.
messages.success(request, _("La mesure %(ref)s a été créée.") % {"ref": ref})
```

Les variables sont **nommées** (`%(ref)s`) pour que le traducteur puisse les déplacer :
`"Measure %(ref)s has been created."`. L'outil `msgfmt --check` vérifie que chaque
traduction garde exactement les mêmes variables que l'original.

---

## 5. Les pluriels

Avant l'étape 17c, certains gabarits écrivaient :

```django
{{ n }} exigence{{ n|pluralize }} affichée{{ n|pluralize }}
```

Cela fonctionne en français (on ajoute un « s »), mais pas en anglais, ni dans les
langues qui ont plusieurs formes de pluriel. Le filtre `pluralize:"peut,peuvent"` était
encore pire : les mots français étaient **dans le gabarit**, donc intraduisibles.

La bonne forme donne au traducteur la phrase complète au singulier et au pluriel :

```django
{% blocktranslate count shown=shown %}{{ shown }} exigence affichée.{% plural %}{{ shown }} exigences affichées.{% endblocktranslate %}
```

Le catalogue anglais contient alors deux formes : `msgstr[0]` (singulier) et
`msgstr[1]` (pluriel). La règle de choix est dans l'en-tête du `.po` :
`Plural-Forms: nplurals=2; plural=(n != 1);`.

---

## 6. Un mot, deux sens : le contexte

« Conformité » désigne le **module** (en anglais *Compliance*) et un **type de constat
d'audit** (en anglais *Conformity*, vocabulaire de l'ISO 19011). Une même clé ne peut
avoir qu'une traduction. On ajoute donc un contexte :

```python
CONFORMITY = "CONFORMITY", pgettext_lazy("type de constat", "Conformité")
```

Dans le `.po`, l'entrée porte une ligne `msgctxt "type de constat"` : ce sont désormais
deux clés différentes. Le même procédé distingue les accords masculin et féminin des
messages EBIOS (« ajouté » / « ajoutée »), qui sont identiques en anglais (« added »).

---

## 7. Ce qui ne se traduit pas

| Contenu | Langue | Raison |
|---------|--------|--------|
| Interface (menus, boutons, messages, aides) | Langue de l'utilisateur | C'est l'objet de la traduction |
| Données saisies (études, risques, mesures, échelles d'une étude) | Langue de saisie | On ne traduit pas automatiquement ce qu'un humain a écrit |
| Intitulés des référentiels (ISO, NIS2) | Français | Reformulations de l'auteur (RM-PI-1) ; une version anglaise serait un nouveau travail de reformulation |
| Journal d'audit, instantanés de revue, textes générés et enregistrés | **Langue de référence (français)** | Une preuve ne doit pas dépendre de la personne qui agit |

Le dernier point est le plus subtil. Si un utilisateur anglophone valide une étude, le
journal d'audit doit tout de même enregistrer `"statut": "Validée"`. Sinon, le même
registre mélangerait les langues, et une recherche « Validée » manquerait des
événements. D'où `apps/i18n.py` :

```python
with reference_language():  # le français, quelle que soit la langue active
    changes = {"statut": study.get_status_display()}
```

Le test `test_journal_d_audit_en_langue_de_reference` vérifie cette règle.

---

## 8. Nombres et dates

« 62,5 % » en français s'écrit « 62.5% » en anglais. Le code d'origine écrivait la
virgule à la main (`.replace(".", ",")`), ce qui affichait « 1,00 » même en anglais.
`apps/i18n.py` fournit maintenant deux fonctions fondées sur `number_format` de Django,
qui suit la langue active :

```python
decimal_text(Decimal("2.25"), 2)  # « 2,25 » (fr) ; « 2.25 » (en)
percent_text(Decimal("62.5"))  # « 62,5 % » (fr, espace insécable) ; « 62.5% » (en)
```

L'espace avant « % » est **insécable** (`\u00a0` en Python) : en français, le « % » ne doit pas
se retrouver seul en début de ligne.

Les noms de mois suivent aussi la langue (`décembre 2026` / `December 2026`). Le format
`jj/mm/aaaa` est conservé en anglais britannique, qui l'utilise aussi.

### Les livrables PDF et Word (étape 17d)

Un livrable est rédigé dans la langue de **la personne qui l'exporte** : titres, colonnes,
mentions, dates (« 04/12/2026 at 10:30 »), montants (`amount_text` : « 12 500,00 € » ou
« €12,500.00 ») et même le nom du fichier (`risk-register-…`). Les données saisies et les
intitulés des référentiels restent tels quels.

Deux points méritent attention :

- **la SoA validée** est une preuve signée par son empreinte SHA-256. Son contenu figé
  enregistre des **codes** (« IMPLEMENTED »), pas des libellés : on peut donc l'imprimer en
  anglais sans que l'empreinte change ;
- **la langue est déclarée dans le fichier** (`/Lang (en-GB)` dans le PDF, propriété
  `language` dans le Word). Un lecteur d'écran choisit ainsi la bonne prononciation
  (WCAG 3.1.1), et Word la bonne correction orthographique.

---

## 9. Le cycle de travail

```powershell
# 1. Extraire les textes marqués vers le catalogue (ajoute les nouveaux, garde les traductions)
python manage.py makemessages -l en --ignore=.venv --ignore=node_modules --ignore=docs --ignore=*/tests/* --ignore=tests/* --no-obsolete --add-location=file

# 2. Traduire les entrées vides dans locale/en/LC_MESSAGES/django.po (éditeur de texte ou Poedit)

# 3. Vérifier et compiler
msgfmt --check --statistics -o NUL locale/en/LC_MESSAGES/django.po
python manage.py compilemessages --ignore=.venv
```

Les étapes 1 et 3 demandent les outils **GNU gettext** (sous Windows :
`winget install --id mlocati.GetText -e`). Le `.mo` compilé est versionné : l'application
fonctionne en anglais sans installer gettext ; il n'est nécessaire que pour **modifier**
les traductions.

Le test `test_catalogue_complet_et_sans_traduction_floue` échoue si une entrée du `.po`
n'a pas de traduction ou reste marquée `fuzzy` (traduction devinée par l'outil, à relire).

---

## 10. Exercices

1. Ajoutez un message de succès dans une vue avec une variable. Lancez `makemessages`,
   traduisez l'entrée, compilez, puis vérifiez la page en anglais.
2. Retirez la traduction d'une entrée du `.po` et lancez
   `python -m pytest tests/test_i18n.py`. Quel test échoue, et pourquoi est-ce utile ?
3. Écrivez `{% translate "Il y a " %}{{ n }}{% translate " risques" %}`. Pourquoi est-ce
   une mauvaise idée ? Réécrivez-le avec `blocktranslate count`.
4. Trouvez dans `apps/audit_log/services.py` l'endroit où la langue de référence est
   imposée. Que se passerait-il sans elle ?

---

## 11. Questions d'entretien

- **Différence entre `gettext` et `gettext_lazy` ?** Le premier traduit immédiatement,
  le second au moment de l'affichage ; indispensable pour le code exécuté au chargement
  (modèles, formulaires).
- **Pourquoi des variables nommées dans les messages ?** Pour que le traducteur puisse
  changer leur ordre ; `msgfmt --check` vérifie qu'elles sont toutes conservées.
- **Que contient un `.po` et un `.mo` ?** Le `.po` est le texte source des traductions,
  le `.mo` sa version binaire compilée lue à l'exécution.
- **Faut-il traduire un journal d'audit ?** Non : une preuve est enregistrée dans une
  langue de référence fixe, sinon sa recherche et sa comparaison deviennent peu fiables.
- **Comment gérer un mot qui a deux traductions ?** Avec un contexte (`pgettext`), qui
  crée deux clés distinctes dans le catalogue.
