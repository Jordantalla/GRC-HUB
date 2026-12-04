# Livrables PDF et Word : un document, deux formats

> Guide pédagogique. Objectif : produire le registre des risques et la SoA en PDF et en Word,
> comprendre le découpage « données → document neutre → rendu », et voir les pièges de
> sécurité d'un export (droits, traçabilité, intégrité, ordre d'héritage).

## Sommaire

1. [Le besoin](#1-le-besoin)
2. [Choisir une bibliothèque](#2-choisir-une-bibliothèque)
3. [Trois couches](#3-trois-couches)
4. [Les pièges du texte](#4-les-pièges-du-texte)
5. [Sécurité d'un export](#5-sécurité-dun-export)
6. [Le piège de l'ordre d'héritage (MRO)](#6-le-piège-de-lordre-dhéritage-mro)
7. [Tester un PDF](#7-tester-un-pdf)
8. [Exercices](#8-exercices)
9. [Questions d'entretien](#9-questions-dentretien)

---

## 1. Le besoin

Un RSSI ne présente pas une application à son comité de direction ou à un auditeur de
certification : il présente des **documents**. Deux livrables sont indispensables :

| Livrable | Pour qui | Pourquoi |
|----------|----------|----------|
| Registre des risques | Direction, propriétaires de risques | Décider du traitement, suivre le risque résiduel |
| Déclaration d'applicabilité (SoA) | Auditeur de certification ISO 27001 | Document **exigé** par la norme (§6.1.3 d) |

Deux formats : le **PDF** pour diffuser une version figée, le **Word** pour que
l'organisation puisse l'intégrer à ses propres documents.

---

## 2. Choisir une bibliothèque

| Bibliothèque | Avantage | Inconvénient | Choix |
|--------------|----------|--------------|-------|
| WeasyPrint | Transforme du HTML + CSS en PDF | Exige GTK/Pango, pénible sous Windows | Non |
| ReportLab | Très complète | API lourde | Non |
| **fpdf2** | Python pur, tableaux intégrés | Mise en page plus manuelle | **Oui** (PDF) |
| **python-docx** | Référence pour le format .docx | — | **Oui** (Word) |

Avant d'ajouter une dépendance, on a vérifié trois choses :

1. **Installation** : un paquet précompilé existe pour Python 3.15 (sinon il faudrait un
   compilateur C) ;
2. **Licence** : fpdf2 est sous LGPL-3.0 (utilisable telle quelle dans un projet), python-docx
   sous MIT ;
3. **Vulnérabilités** : `pip-audit` ne signale rien.

Les versions sont **épinglées** dans `requirements.txt` (`fpdf2==2.9.0`).

---

## 3. Trois couches

```
données (sélecteurs)  →  deliverables.py  →  Document neutre  →  pdf.py  → octets PDF
                                                               →  word.py → octets .docx
```

`document.py` décrit un document **sans format** :

```python
Document(
    title="Registre des risques",
    meta=[("Étude", "SI clinique (version 1)")],
    blocks=[Heading("Risques"), Table(columns=..., rows=...)],
)
```

Avantages :

- le livrable est écrit **une seule fois** pour les deux formats (principe DRY) ;
- un test peut vérifier le **contenu** du document sans ouvrir de PDF ;
- ajouter un format (tableur…) ne demande qu'un nouveau moteur de rendu (principe
  ouvert/fermé : ouvert à l'extension, fermé à la modification).

---

## 4. Les pièges du texte

**Les polices.** Les polices standard des PDF (Helvetica) ne connaissent que 256 caractères.
On choisit le codage **Windows-1252**, qui contient tout le français, y compris « », —, ’, œ
et €. Les quelques symboles absents (≥, →) sont remplacés par `>=` et `->` : un export ne
doit **jamais** échouer à cause d'un caractère saisi par un utilisateur.

**Les caractères de contrôle.** Un .docx est du XML, et le XML interdit certains caractères
invisibles (par exemple `\x0b`, qu'un copier-coller depuis Word peut introduire).
`document.clean()` les retire. Sans cela, un seul champ suffirait à faire échouer tout
l'export : un test le vérifie.

---

## 5. Sécurité d'un export

Un export est une **sortie de données** : c'est par là qu'une fuite peut se produire.

| Mesure | Mise en œuvre |
|--------|---------------|
| Droits | Permission `deliverable.export` : RSSI, risk manager, lecteur ; pas le contributeur |
| Cloisonnement | Les mixins des pages (`StudyMixin`, `SoAMixin`) cherchent l'objet **dans** l'organisation courante |
| Traçabilité | Événement `deliverable.exported` (qui, quoi, quel format), dans la même transaction que la production du fichier : pas de fichier sans trace |
| Pas de cache | `Cache-Control: private, no-store` : aucune copie sur un proxy partagé |
| Intégrité de la SoA | L'empreinte SHA-256 est recalculée : un contenu altéré depuis la validation n'est pas exporté |
| Nom de fichier | `slugify` : ASCII seulement, sans `/` ni `..` |

---

## 6. Le piège de l'ordre d'héritage (MRO)

Première version du code :

```python
class _DeliverableView(View): ...


class RiskRegisterExportView(_DeliverableView, StudyMixin): ...
```

Python calcule l'ordre de recherche des méthodes (**MRO**, *Method Resolution Order*). Ici, il
donnait : `_DeliverableView` → **`View`** → `StudyMixin` → `OrganizationAccessMixin`. Or
c'est la méthode `dispatch` du mixin d'accès qui vérifie la connexion, l'organisation et les
droits ; `View.dispatch`, trouvée **avant**, l'aurait court-circuitée.

Les tests ont échoué tout de suite (la vue ne connaissait pas l'organisation). Correction :

```python
class _DeliverableMixin: ...  # aucune classe de base


class RiskRegisterExportView(_DeliverableMixin, StudyMixin, View): ...
```

Règle à retenir avec Django : **les mixins d'abord, la classe `View` en dernier**. Un test
vérifie désormais l'ordre : `mro.index(OrganizationAccessMixin) < mro.index(View)`.

---

## 7. Tester un PDF

Le contenu d'un PDF est compressé (zlib). Le test le décompresse et y cherche le texte :

```python
for raw in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", content, re.S):
    chunks.append(zlib.decompress(raw).decode("cp1252"))
```

Pour le Word, python-docx sait relire le fichier produit : on vérifie paragraphes et
cellules. On teste ainsi le **résultat**, pas seulement l'absence d'erreur.

---

## 8. Exercices

1. Connectez-vous en lecteur sur la démonstration et exportez le registre en PDF. Ouvrez
   ensuite le journal d'audit en RSSI : quel événement voyez-vous ?
2. Connectez-vous en contributeur : le bouton apparaît-il ? Que renvoie l'adresse saisie à la
   main ?
3. Dans `pdf.py`, supprimez la ligne `text = text.translate(_TRANSLITERATION)` et lancez
   `pytest apps/exports`. Quel test échoue ? Que verrait l'utilisateur à la place de « ≥ » ?
   (Annulez ensuite avec `git checkout`.)
4. Inversez l'héritage de `RiskRegisterExportView` (`View` avant `StudyMixin`) et relancez
   les tests. Combien échouent ? Lequel explique le problème ?

---

## 9. Questions d'entretien

- **Pourquoi séparer le contenu du format ?** Pour écrire chaque livrable une fois, le tester
  sans fichier, et ajouter un format sans toucher aux livrables.
- **Quels risques présente une fonction d'export ?** La fuite de données (droits,
  cloisonnement, cache), l'absence de trace, et la diffusion d'un document qui ne correspond
  plus à ce qui a été validé.
- **Qu'est-ce que le MRO, et pourquoi compte-t-il avec les mixins Django ?** L'ordre dans
  lequel Python cherche une méthode dans les classes parentes. Si `View` passe avant le
  mixin d'accès, le contrôle d'accès n'est jamais exécuté.
- **Comment avez-vous choisi vos bibliothèques ?** Installation sans compilation, licence
  compatible, absence de vulnérabilité connue, versions épinglées, choix justifié dans la
  documentation d'architecture.
