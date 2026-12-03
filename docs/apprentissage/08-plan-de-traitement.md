# Étape 4a — Plan de traitement : mesures, responsables et suivi

> Guide pédagogique. Objectif : comprendre ce qu'est un plan de traitement des risques
> et quatre techniques : l'autorisation « au niveau de l'objet » (propriété), deux
> services d'écriture pour deux rôles, le calcul d'un retard sans piège de date, et la
> saisie d'un montant à la française.

## Sommaire

1. [Le plan de traitement en quelques mots](#1-le-plan-de-traitement-en-quelques-mots)
2. [Le modèle de données](#2-le-modèle-de-données)
3. [Qui peut faire quoi ?](#3-qui-peut-faire-quoi-)
4. [L'autorisation au niveau de l'objet](#4-lautorisation-au-niveau-de-lobjet)
5. [Statut et avancement toujours cohérents](#5-statut-et-avancement-toujours-cohérents)
6. [Le retard : une question de date](#6-le-retard--une-question-de-date)
7. [Saisir « 1 500,50 »](#7-saisir--1-50050-)
8. [Tester les tests : la mutation](#8-tester-les-tests--la-mutation)
9. [Limites connues](#9-limites-connues)
10. [Exercices](#10-exercices)
11. [Questions d'entretien](#11-questions-dentretien)

---

## 1. Le plan de traitement en quelques mots

À l'atelier 5, on a **décidé** quoi faire de chaque risque (réduire, transférer, éviter,
accepter). Le plan de traitement dit **comment**, **qui** et **quand** :

| Question | Champ | Exemple (fictif) |
|----------|-------|------------------|
| Quoi ? | Intitulé, description, type | Sauvegardes hors ligne du dossier patient (résilience) |
| Qui ? | Responsable | Inès Robert, DSI |
| Quand ? | Échéance | 20/11/2026 |
| Combien ? | Coût estimé | 15 000 € |
| Où en est-on ? | Statut, avancement, commentaire | En cours, 40 %, « baie commandée » |
| Pour quels risques ? | Risques couverts | R1 — Rançongiciel via l'éditeur |

Les quatre **types** viennent du guide EBIOS RM de l'ANSSI : gouvernance (organisation,
politiques), protection (empêcher), défense (détecter, réagir), résilience (continuer et
reprendre).

---

## 2. Le modèle de données

```
Organisation ──< Mesure >──< Risque (de n'importe quelle étude de l'organisation)
                   │
                   └──> Responsable (adhésion d'un membre)
```

Deux choix à retenir :

- La mesure appartient à l'**organisation**, pas à une étude. Une sauvegarde hors ligne
  réduit plusieurs risques, parfois dans plusieurs études ; elle couvrira aussi des
  exigences ISO 27001 plus tard.
- Le responsable est une **adhésion** (le lien « tel utilisateur, dans telle organisation,
  avec tel rôle »), pas un utilisateur. C'est ce qui permet la page « Mes actions » et
  garantit que le responsable appartient bien à l'organisation.

---

## 3. Qui peut faire quoi ?

| Action | RSSI | Risk manager | Contributeur | Lecteur |
|--------|:----:|:------------:|:------------:|:-------:|
| Consulter le plan | ✅ | ✅ | ✅ | ✅ |
| Créer, modifier, archiver une mesure | ✅ | ✅ | — | — |
| Mettre à jour l'avancement | ✅ toutes | ✅ toutes | ✅ **les siennes** | — |
| Être responsable d'une mesure | ✅ | ✅ | ✅ | — |

Le lecteur ne peut pas être responsable : il ne pourrait jamais mettre à jour sa mesure.

---

## 4. L'autorisation au niveau de l'objet

Jusqu'ici, une permission suffisait : « le risk manager peut modifier une étude ». Ici,
« le contributeur peut mettre à jour **ses** actions » dépend de **l'objet** : la permission
seule ne suffit pas, il faut aussi vérifier que la mesure lui est assignée.

```python
if measure.owner_id != actor.pk and not role_has_permission(actor.role, Perm.TREATMENT_EDIT):
    raise PermissionDenied
```

C'est la défense contre l'**IDOR** (Insecure Direct Object Reference) : sans ce contrôle, un
contributeur pourrait changer l'identifiant dans l'adresse et déclarer « terminée » la mesure
d'un collègue. Le contrôle est fait **deux fois** :

1. dans la **vue**, dès l'affichage du formulaire (page 403) ;
2. dans le **service**, à l'écriture (la vraie garantie).

Et le contributeur ne peut modifier que **3 champs** (statut, avancement, commentaire) : une
requête forgée qui ajouterait `due_date` est refusée (liste blanche).

---

## 5. Statut et avancement toujours cohérents

Une mesure « Terminée » à 30 % ou « À faire » à 80 % n'a pas de sens. Plutôt que d'afficher
une erreur, le service **normalise** : « À faire » = 0 %, « Terminée » = 100 %. Seules
« En cours » et « Abandonnée » utilisent la valeur saisie, et l'abandon exige une
explication.

Les mêmes règles existent en **contraintes SQL** (défense en profondeur, comme à
l'étape 3c) : même un script qui écrirait directement en base ne pourrait pas créer
d'incohérence.

---

## 6. Le retard : une question de date

Une mesure est en retard si elle est **ouverte** (à faire ou en cours) et si son échéance est
**strictement** passée :

```python
def days_overdue(status, due_date, today) -> int:
    if status not in OPEN_STATUSES or due_date >= today:
        return 0
    return (today - due_date).days
```

Trois pièges évités :

- Le **jour même** de l'échéance n'est pas un retard (`>=`). Un test le vérifie.
- Une mesure **terminée** après l'échéance n'est plus « en retard ».
- La date du jour vient de `timezone.localdate()` (fuseau de l'application), pas de
  `date.today()` (fuseau du serveur) : autour de minuit, les deux peuvent différer.

Le retard est écrit **en toutes lettres** (« En retard de 13 jours ») en plus de la couleur
rouge (EF-30 CA4, WCAG 1.4.1).

---

## 7. Saisir « 1 500,50 »

Le champ décimal de Django accepte « 1500,50 » en français, mais refuse « 1 500,50 », qui
est pourtant la façon naturelle d'écrire un montant. Petit champ personnalisé :

```python
class _AmountField(forms.DecimalField):
    def to_python(self, value):
        if isinstance(value, str):
            value = "".join(value.split())  # supprime toutes les espaces, insécables compris
        return super().to_python(value)
```

`str.split()` sans argument coupe sur **tous** les blancs (espace, espace insécable
U+00A0, espace fine U+202F) : une seule ligne règle les trois cas.

---

## 8. Tester les tests : la mutation

19 règles volontairement cassées (contrôle de propriété retiré, responsable lecteur accepté,
risque d'une autre organisation accepté, filtre « en retard » inopérant...).

- 17/19 détectées au premier passage.
- Une survivante a révélé un **vrai manque** : « verrouiller la mesure sans filtrer par
  organisation » n'était pas détecté, car le test inter-organisation échouait pour une
  **autre** raison (le responsable appartenait à l'autre organisation). Nouveau test : le RSSI
  de l'organisation B tente de mettre à jour l'avancement et d'archiver une mesure de A.
- La dernière est **équivalente** : remplacer `due_date >= today` par `due_date > today`
  ne change rien, car le jour de l'échéance le retard calculé vaut de toute façon 0 jour.

Résultat : 18/19, la 19ᵉ étant équivalente.

Leçon : un test qui passe « pour une mauvaise raison » protège moins qu'il n'y paraît. Un bon
test de sécurité cible **une** barrière à la fois.

---

## 9. Limites connues

| Limite | Parade actuelle | À faire |
|--------|-----------------|---------|
| L'acceptation d'un risque résiduel n'est pas encore un acte formel | Stratégie « accepter » justifiée (étape 3d) | Étape 4b : acceptation par le RSSI, date de revue, ajout seul |
| Pas de lien vers les exigences de conformité (EF-30 CA2) | Lien vers les risques | Avec le module conformité |
| Pas de notification au responsable | Page « Mes actions » | Rappels (courriel) en V3 |
| La liste des risques à cocher peut devenir longue | Libellés « étude — R1 — intitulé » | Recherche ou regroupement par étude |

---

## 10. Exercices

1. **Méthode** — Pour le risque « rançongiciel via l'éditeur », proposez une mesure de
   chaque type (gouvernance, protection, défense, résilience).
2. **Sécurité** — Connectez-vous comme contributeur (données fictives), ouvrez une mesure dont
   vous n'êtes pas responsable et modifiez l'adresse pour atteindre `/avancement/`. Que
   se passe-t-il ? Dans quel fichier est le contrôle ?
3. **Code** — Écrivez sur papier `days_overdue("IN_PROGRESS", date(2026, 12, 1),
   date(2026, 12, 3))`. Puis avec le statut « DONE ».
4. **Base de données** — Pourquoi verrouille-t-on la ligne de l'organisation avant de
   calculer le numéro M{n+1} ? Que se passerait-il sans ce verrou ?

---

## 11. Questions d'entretien

- « Qu'est-ce qu'un plan de traitement des risques ? Que doit contenir une mesure ? »
- « Qu'est-ce qu'une vulnérabilité IDOR ? Comment l'éviter dans une application web ? »
- « Quelle différence entre une autorisation par rôle et une autorisation au niveau de
  l'objet ? »
- « Comment éviter que deux utilisateurs obtiennent le même numéro de séquence ? »
- « Pourquoi archiver plutôt que supprimer des données métier ? »
