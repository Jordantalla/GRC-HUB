# Correspondances entre référentiels : réutiliser une évaluation sans tricher

> Guide pédagogique. Objectif : relier les mesures NIS2 aux exigences ISO 27001, en
> déduire un statut **suggéré**, et le reprendre sans jamais écraser le travail d'un
> évaluateur.

## Sommaire

1. [Le besoin](#1-le-besoin)
2. [Une table de liens, chargée depuis un fichier](#2-une-table-de-liens-chargée-depuis-un-fichier)
3. [La règle de suggestion, une fonction pure](#3-la-règle-de-suggestion-une-fonction-pure)
4. [Reprendre sans écraser](#4-reprendre-sans-écraser)
5. [Le cloisonnement : un identifiant ne suffit pas](#5-le-cloisonnement--un-identifiant-ne-suffit-pas)
6. [Exercices](#6-exercices)
7. [Questions d'entretien](#7-questions-dentretien)

---

## 1. Le besoin

Une clinique certifiée ISO 27001 doit aussi appliquer NIS2. Les deux textes se recoupent
largement : la gestion des incidents de NIS2 (21.2.b) correspond aux mesures A.5.24 à
A.5.28 et A.6.8 de l'ISO 27001. Réévaluer tout à zéro serait du travail en double.

Mais une correspondance n'est **qu'une indication** : NIS2 exige par exemple des délais de
notification que l'ISO 27001 ne fixe pas. D'où trois principes :

- l'application **suggère**, elle ne décide pas ;
- l'utilisateur choisit l'évaluation à comparer et déclenche lui-même la reprise ;
- une saisie existante n'est jamais remplacée.

---

## 2. Une table de liens, chargée depuis un fichier

Le modèle est minimal :

```python
class RequirementMapping(models.Model):
    source = models.ForeignKey(Requirement, ..., related_name="mappings_out")
    target = models.ForeignKey(Requirement, ..., related_name="mappings_in")
```

C'est une relation **plusieurs-à-plusieurs** entre exigences, avec deux contraintes SQL :
un même lien n'existe qu'une fois, et une exigence ne correspond pas à elle-même.

Les liens sont écrits dans `referentials/correspondances/nis2-iso27001.json` :

```json
"links": {
  "21.2.b": ["A.5.24", "A.5.25", "A.5.26", "A.5.27", "A.5.28", "A.6.8"],
  "21.2.h": ["A.8.24"]
}
```

Le chargeur **synchronise** la base avec le fichier : il ajoute les nouveaux liens et
supprime ceux qui ont disparu. Pourquoi supprimer ici, alors qu'une exigence n'est jamais
supprimée ? Parce qu'aucune saisie ne dépend d'un lien : c'est une donnée de référence
pure. Une exigence, elle, porte les évaluations des utilisateurs.

---

## 3. La règle de suggestion, une fonction pure

`apps/compliance/mapping.py` ne lit pas la base : il reçoit une liste de statuts et rend
un statut (ou rien). On peut donc le tester sans base de données, en une ligne par cas.

| Statuts des exigences ISO correspondantes | Suggestion NIS2 |
|-------------------------------------------|-----------------|
| toutes conformes | Conforme |
| toutes non conformes | Non conforme |
| un mélange | Partiellement conforme |
| au moins une **non évaluée** | aucune |
| uniquement « non applicables » | aucune |

> **Pourquoi aucune suggestion si une exigence n'est pas évaluée ?** Avec 5 mesures
> conformes et 1 non évaluée, « conforme » serait peut-être faux. Mieux vaut ne rien dire
> que suggérer à tort : c'est le même choix prudent que pour le taux (RM-7).

---

## 4. Reprendre sans écraser

Le bouton « Reprendre les suggestions » appelle `services.apply_suggestions`. Le point
clé est ce filtre :

```python
items = RequirementAssessment.objects.filter(
    assessment=assessment, status=ComplianceStatus.NOT_ASSESSED
)
```

Seules les lignes **non évaluées** sont candidates. Pour chacune, le service appelle
`assess_requirement`, la même fonction que le formulaire. Il bénéficie ainsi
gratuitement du verrou, des règles de validation et de la trace au journal d'audit.
Réutiliser plutôt que réécrire : c'est le principe DRY.

Le commentaire garde la provenance, par exemple « Statut repris de l'évaluation « ISO »
par correspondance : A.5.24 non conforme, A.5.25 conforme… ». Un auditeur saura d'où vient
le statut.

---

## 5. Le cloisonnement : un identifiant ne suffit pas

Le formulaire envoie l'identifiant de l'évaluation ISO à comparer. Un utilisateur
malveillant pourrait le remplacer par celui d'une évaluation d'une **autre organisation**
(attaque IDOR : *Insecure Direct Object Reference*).

La parade : on ne cherche jamais l'évaluation « par son identifiant » seul, mais dans la
liste de celles qui sont autorisées :

```python
source = selectors.comparable_assessments(assessment).filter(pk=source_id).first()
if source is None:
    raise PermissionDenied
```

`comparable_assessments` ne renvoie que les évaluations **de la même organisation**,
**actives**, et d'un référentiel **relié par une correspondance**. Un test vérifie
chacun de ces trois cas, et une contre-épreuve (retirer le filtre d'organisation) fait
échouer 4 tests.

---

## 6. Exercices

1. Dans le catalogue des référentiels, quelles exigences ISO correspondent à NIS2 21.2.f ?
   Pourquoi y trouve-t-on des clauses (9.1, 9.2.1, 9.3.1) et pas seulement l'annexe A ?
2. Sur l'évaluation NIS2 de démonstration, comparez avec l'évaluation ISO 27001.
   21.2.a a-t-elle une suggestion ? Si non, dépliez le détail : quelles exigences ISO
   correspondantes ne sont pas encore évaluées ?
3. Ajoutez `"A.5.37"` à la liste de 21.2.b dans le fichier JSON, lancez
   `python manage.py load_referentials`, puis retirez-le et relancez. Combien de liens
   avant, pendant, après ? (Annulez ensuite avec `git checkout`.)
4. Écrivez un nouveau cas dans `test_suggestion` : `[S.PARTIAL, S.NOT_APPLICABLE]`.
   Quelle suggestion attendez-vous ?

---

## 7. Questions d'entretien

- **Pourquoi une fonction pure pour la règle de suggestion ?** Elle est testable sans
  base de données, rapide, et la règle métier se lit à un seul endroit.
- **Qu'est-ce qu'une attaque IDOR, et comment la prévenir ?** Accéder à un objet en
  changeant son identifiant dans une requête. On la prévient en cherchant l'objet dans un
  ensemble déjà filtré par les droits de l'utilisateur, jamais par l'identifiant seul.
- **Pourquoi ne pas pré-remplir NIS2 automatiquement ?** Une correspondance est une
  indication : l'évaluateur reste responsable du statut, et une saisie humaine ne doit
  jamais être remplacée par une déduction.
- **Pourquoi peut-on supprimer un lien de correspondance, mais jamais une exigence ?**
  Aucune donnée d'utilisateur ne dépend d'un lien ; une exigence porte des évaluations.
