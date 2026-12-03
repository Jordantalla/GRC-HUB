# Étape 3c — EBIOS Risk Manager, ateliers 2 et 3 : sources de risque et scénarios stratégiques

> Guide pédagogique. Objectif : comprendre les ateliers 2 et 3 d'EBIOS RM et quatre
> techniques : le calcul exact avec des fractions, les règles métier par type d'élément,
> la défense en profondeur par contraintes en base, et un graphique accessible sans
> JavaScript.

## Sommaire

1. [Les ateliers 2 et 3 en quelques mots](#1-les-ateliers-2-et-3-en-quelques-mots)
2. [Le modèle de données](#2-le-modèle-de-données)
3. [Le niveau de menace (RM-2) : calculer juste](#3-le-niveau-de-menace-rm-2--calculer-juste)
4. [Les zones et l'égalité au seuil](#4-les-zones-et-légalité-au-seuil)
5. [Des règles métier par type d'élément](#5-des-règles-métier-par-type-délément)
6. [Défense en profondeur : la base de données vérifie aussi](#6-défense-en-profondeur--la-base-de-données-vérifie-aussi)
7. [Une cartographie sans JavaScript](#7-une-cartographie-sans-javascript)
8. [Le piège de la virgule française](#8-le-piège-de-la-virgule-française)
9. [Tester les tests : la mutation](#9-tester-les-tests--la-mutation)
10. [Limites connues](#10-limites-connues)
11. [Exercices](#11-exercices)
12. [Questions d'entretien](#12-questions-dentretien)

---

## 1. Les ateliers 2 et 3 en quelques mots

L'atelier 1 a répondu à « que protège-t-on ? ». Les ateliers 2 et 3 répondent à
« **qui** pourrait attaquer, **pourquoi**, et **par où** ? ».

| Atelier | Élément | Question posée | Exemple (fictif) |
|---------|---------|----------------|------------------|
| 2 | Source de risque (SR) | Qui ? | Groupe cybercriminel |
| 2 | Objectif visé (OV) | Pour obtenir quoi ? | Extorquer une rançon |
| 2 | Couple SR/OV | Est-il pertinent ? On le **retient** ou on l'**écarte**, avec une justification | Retenu : secteur hospitalier très ciblé |
| 3 | Partie prenante | Par quel acteur de l'écosystème l'attaquant peut-il passer ? | Éditeur du logiciel du dossier patient |
| 3 | Scénario stratégique | Comment le couple retenu atteint-il un événement redouté ? | Rançongiciel via la télémaintenance de l'éditeur |

Point clé : beaucoup d'attaques passent **par un tiers** (prestataire, partenaire). C'est
pourquoi l'atelier 3 évalue l'écosystème avant de décrire les scénarios.

---

## 2. Le modèle de données

```
Couple SR/OV (retenu) ──< Scénario stratégique >── Événement redouté (atelier 1)
                                   │
                                   └──>< Parties prenantes empruntées
```

- Un scénario part d'un couple **retenu** (contrôlé par le service et par le formulaire).
- Sa gravité **n'est pas stockée** : c'est une propriété qui lit celle de l'événement
  redouté (règle RM-3). Modifier la gravité de l'événement modifie donc automatiquement
  celle de tous ses scénarios : aucune incohérence possible.

```python
@property
def gravity(self) -> int:
    return self.feared_event.gravity
```

---

## 3. Le niveau de menace (RM-2) : calculer juste

```
menace = (dépendance × pénétration) / (maturité cyber × confiance)
```

Plus une partie prenante est **indispensable** et a d'**accès** à notre SI, plus elle
expose. Plus elle est **mature** et **digne de confiance**, moins elle expose. Chaque critère
est coté de 1 à 4 : la menace va donc de 1/16 (0,06) à 16.

**Pourquoi des fractions et pas des nombres à virgule ?** En Python :

```python
>>> 0.1 + 0.2
0.30000000000000004
```

Les nombres à virgule flottante sont des **approximations** binaires. Pile sur un seuil, une
approximation peut classer une partie prenante dans la mauvaise zone. Le module
`fractions` calcule **exactement** :

```python
>>> from fractions import Fraction
>>> Fraction(3, 9) * 3 == 1
True
```

On ne convertit en nombre décimal que pour **afficher** (« 0,33 »).

---

## 4. Les zones et l'égalité au seuil

| Niveau de menace | Zone | Attendu |
|------------------|------|---------|
| ≥ seuil de danger (2,5 par défaut) | Danger | Des mesures |
| ≥ seuil de contrôle (1 par défaut) | Contrôle | Une surveillance |
| < seuil de contrôle | Veille | Une vigilance |

Question de conception : un niveau **égal** au seuil est-il dans la zone supérieure ou
inférieure ? Nous avons choisi la zone **supérieure** (la plus prudente), et des tests le
vérifient précisément (`2,5` → danger ; `2,49` → contrôle).

Les seuils par défaut sont **indicatifs** : chaque étude peut les adapter à l'appétence au
risque de l'organisation (page « Modifier les seuils »). La modification est tracée dans
le journal d'audit.

---

## 5. Des règles métier par type d'élément

Les services génériques (étape 3b) appliquent à tous les types les mêmes contrôles : droit
de modifier, liste blanche, même étude, unicité. Certains types ont en plus **leurs propres
règles**. Plutôt qu'une longue suite de `if`, une table associe chaque modèle à sa règle :

```python
_RULES = {
    FearedEvent: ...,  # gravité 1-4, catégories d'impacts
    RiskOriginPair: _check_pair,  # retenu => justifié ; utilisé => reste retenu
    Stakeholder: _check_stakeholder,  # cotation résiduelle : les 4 ou aucune
    StrategicScenario: _check_scenario,  # le couple doit être retenu
}
```

Ajouter un type = ajouter une ligne. C'est le principe **ouvert/fermé** (le « O » de
SOLID) : on étend sans modifier le code existant.

**Double contrôle, rôles différents** : le formulaire vérifie aussi « retenu ⇒ justifié »
pour afficher l'erreur **sous le bon champ** (confort). Le service reste la vraie garantie :
une requête forgée qui contournerait le formulaire est refusée quand même.

---

## 6. Défense en profondeur : la base de données vérifie aussi

Certaines règles sont aussi écrites en **contraintes SQL** (`CheckConstraint`) :

```python
models.CheckConstraint(
    condition=Q(retained=False) | ~Q(justification=""),
    name="pair_retained_justified",
)
```

Si un jour un script ou un développeur écrit directement en base sans passer par le
service, la base **refuse** l'enregistrement (`IntegrityError`). Un test le vérifie.
C'est la **défense en profondeur** : plusieurs barrières indépendantes, chacune capable
d'arrêter l'erreur seule.

---

## 7. Une cartographie sans JavaScript

La cartographie de menace (radar) est un dessin **SVG** produit par le serveur :

- les **positions** sont calculées en Python (fonctions pures de `threat.py`) : plus la
  menace est forte, plus le point est proche du centre (`r = R / (1 + menace)`) ;
- chaque catégorie (prestataires, partenaires...) occupe un **secteur** ;
- les **couleurs** viennent de classes CSS : aucun attribut `style`, aucun script. La
  politique de sécurité du contenu (CSP) stricte reste respectée ;
- un point plein = situation actuelle ; un cercle vide relié par un trait = situation
  attendue après mesures.

**Accessibilité** : un lecteur d'écran ne « voit » pas un dessin. Le SVG porte donc
`role="img"`, un titre et une description, et **toutes** les informations figurent aussi
dans le tableau des parties prenantes (numéro, niveau, zone écrite en toutes lettres).
Règle WCAG 1.4.1 : ne jamais transmettre une information par la couleur seule.

---

## 8. Le piège de la virgule française

Lors de la vérification dans le navigateur, le radar ne s'affichait pas et la console
indiquait : `<circle> attribute r: Expected length, "80,0"`.

Cause : Django **localise** les nombres dans les gabarits. En français, `80.0` s'écrit
`80,0`... ce que le format SVG ne comprend pas. Correction : désactiver la localisation
uniquement dans le dessin.

```django
{% load l10n %}
{% localize off %}<svg>...</svg>{% endlocalize %}
```

Leçon : **un test unitaire vert ne prouve pas que l'affichage est correct**. Un test vérifie
désormais qu'aucune coordonnée ne contient de virgule. À l'inverse, la saisie des seuils
accepte bien « 3,5 » (option `localize=True` du formulaire).

---

## 9. Tester les tests : la mutation

Comme aux étapes précédentes, on a **volontairement cassé** 29 règles (inverser la
formule RM-2, exclure l'égalité au seuil, oublier de copier les parties prenantes...) pour
vérifier qu'au moins un test échoue à chaque fois.

- Premier passage : 25/29 détectées. Les 4 survivantes ont révélé des tests trop faibles
  (par exemple, l'erreur « seuils inversés » était bien affichée... mais par le service et
  non par le formulaire : le test ne faisait pas la différence).
- Après ajout de tests : 28/29. La dernière mutation est **équivalente** : elle modifie la
  contrainte dans le modèle Python, mais la base de test est construite à partir de la
  **migration**, qui contient toujours la contrainte d'origine.

---

## 10. Limites connues

| Limite | Parade actuelle | À faire |
|--------|-----------------|---------|
| Les mesures sur l'écosystème sont un texte libre par partie prenante. | Cotation résiduelle et menace résiduelle recalculée. | Objets « mesure » reliés au plan de traitement (atelier 5). |
| Un scénario stratégique vise un seul événement redouté. | Créer un scénario par événement. | Lien multiple si le besoin se confirme. |
| Le niveau de menace est calculé à l'affichage, pas stocké. | Calcul exact et instantané. | Stocker si un tri ou un filtre en base devient nécessaire. |
| Tableaux larges (9-10 colonnes) défilant dans leur cadre sur petit écran. | Pas de débordement de la page. | Affichage en cartes sur mobile. |
| Supprimer une partie prenante retire ses liens avec les scénarios sans avertissement spécifique. | Page de confirmation, trace d'audit. | Lister les scénarios concernés sur la page de confirmation. |

---

## 11. Exercices

1. **Méthode** — Pour un cabinet comptable fictif, proposez 3 couples SR/OV, cotez-les et
   justifiez lesquels vous retenez.
2. **Calcul** — Un infogérant a : dépendance 3, pénétration 4, maturité 2, confiance 3.
   Calculez sa menace et sa zone avec les seuils par défaut. Quelles mesures feraient
   baisser quel critère ?
3. **Code** — Ouvrez `threat.py` et remplacez `Fraction` par des `float`. Trouvez un cas où
   le classement en zone change (indice : `test_seuil_exact_compare_sans_flottant`).
4. **Accessibilité** — Activez le lecteur d'écran de votre système sur la page de
   l'atelier 3 : qu'est-il annoncé pour la cartographie ?

---

## 12. Questions d'entretien

- « Comment évaluez-vous la menace que représente un prestataire dans une analyse de
  risques ? Quelles mesures contractuelles et techniques peuvent la réduire ? »
- « Pourquoi éviter les nombres à virgule flottante pour comparer à un seuil ? »
- « Qu'est-ce que la défense en profondeur ? Donnez un exemple dans une application web. »
- « Comment rendre un graphique accessible à une personne non voyante ? »
- « Qu'est-ce qu'une mutation équivalente en test de mutation ? »
