# Étape 3b — EBIOS Risk Manager, atelier 1 : cadrage et socle de sécurité

> Guide pédagogique. Objectif : comprendre l'atelier 1 de la méthode EBIOS RM et
> trois techniques de conception : le catalogue d'éléments (DRY), la liste blanche
> de champs (anti-affectation de masse) et le cloisonnement des relations.

## Sommaire

1. [L'atelier 1 en quelques mots](#1-latelier-1-en-quelques-mots)
2. [Du métier au modèle de données](#2-du-métier-au-modèle-de-données)
3. [Un catalogue pour cinq types d'éléments](#3-un-catalogue-pour-cinq-types-déléments)
4. [La liste blanche : contre l'affectation de masse](#4-la-liste-blanche--contre-laffectation-de-masse)
5. [Cloisonner les relations, pas seulement les pages](#5-cloisonner-les-relations-pas-seulement-les-pages)
6. [Supprimer sans perdre la trace](#6-supprimer-sans-perdre-la-trace)
7. [Copier une étude : reconstruire les liens](#7-copier-une-étude--reconstruire-les-liens)
8. [Un noyau qui ne connaît pas les méthodes](#8-un-noyau-qui-ne-connaît-pas-les-méthodes)
9. [Guider sans bloquer : la complétude](#9-guider-sans-bloquer--la-complétude)
10. [Accessibilité des formulaires](#10-accessibilité-des-formulaires)
11. [Limites connues](#11-limites-connues)
12. [Exercices](#12-exercices)
13. [Questions d'entretien](#13-questions-dentretien)

---

## 1. L'atelier 1 en quelques mots

L'atelier 1 d'EBIOS RM **cadre** l'étude : que protège-t-on, et que craint-on ?

| Élément | Question posée | Exemple (fictif) |
|---------|----------------|------------------|
| Mission | À quoi sert l'objet étudié ? | Prendre en charge les patients aux urgences |
| Valeur métier | Qu'est-ce qui a de la valeur pour la mission ? | Dossier patient informatisé |
| Bien support | Sur quoi repose cette valeur ? | Serveur du dossier patient |
| Événement redouté | Quelle atteinte craint-on, avec quelle gravité ? | Indisponibilité du dossier > 4 h — G4 |
| Socle de sécurité | Quels référentiels s'appliquent déjà, avec quels écarts ? | ISO/IEC 27001 — partiellement appliqué |

Point clé : la **gravité** se juge sur les **valeurs métier** (le métier), alors que
l'attaquant vise les **biens supports** (la technique). Ce lien sera exploité par les
ateliers 3 et 4.

---

## 2. Du métier au modèle de données

```
Mission ──< Valeur métier >──< Bien support
                 │
                 └──< Événement redouté (gravité G1..G4)
```

- `ForeignKey` (« plusieurs vers un ») : plusieurs événements redoutés par valeur métier.
- `ManyToManyField` (« plusieurs vers plusieurs ») : un serveur supporte plusieurs
  valeurs métier, et une valeur métier repose sur plusieurs biens.
- `on_delete=PROTECT` : impossible de supprimer une valeur métier qui a encore des
  événements redoutés (sinon, ils deviendraient orphelins).

Chaque élément hérite de `StudyItem` → `OrganizationScopedModel` : il appartient
toujours à **une étude** et à **une organisation**.

---

## 3. Un catalogue pour cinq types d'éléments

Les cinq types se gèrent de la même façon : ajouter, modifier, supprimer. Écrire
cinq fois le même code multiplierait les risques d'oubli (un contrôle de sécurité
présent ici, absent là). On **décrit** donc chaque type une fois dans `kinds.py` :

```python
ItemKind(
    "biens-supports",  # identifiant dans l'URL
    SupportingAsset,  # modèle
    "bien support",  # libellé des messages
    False,  # masculin : « ajouté »
    ("name", "asset_type", "owner", "business_values", "description"),  # liste blanche
    many_to_many=("business_values",),  # relations à contrôler
)
```

Les services et les vues sont **génériques** : ils lisent cette description.
L'URL `/elements/biens-supports/ajouter/` cherche `"biens-supports"` dans le
catalogue ; un type inconnu donne une erreur 404.

---

## 4. La liste blanche : contre l'affectation de masse

**L'attaque** : un utilisateur ajoute à la requête un champ que le formulaire n'affiche
pas, par exemple `organization=<id d'une autre organisation>`. Si le code enregistrait
« tous les champs reçus », l'élément changerait d'organisation. C'est l'**affectation de
masse** (*mass assignment*, OWASP API Security « BOPLA »).

**La défense, à deux niveaux** :

1. le formulaire ne déclare que les champs de la liste blanche (`Meta.fields`) : les
   autres sont ignorés ;
2. le service refuse tout champ hors liste (`PermissionDenied`), au cas où un futur
   développeur l'appellerait autrement.

Un test vérifie même que chaque formulaire expose **exactement** les champs du catalogue.

---

## 5. Cloisonner les relations, pas seulement les pages

Vérifier qu'une **page** appartient à l'organisation ne suffit pas. Exemple : un
utilisateur crée une valeur métier dans SON étude mais choisit, en modifiant la requête,
la **mission d'une autre étude**. La page est légitime ; la relation ne l'est pas.

Deux protections :

```python
# Formulaire : la liste ne propose que les missions de l'étude en cours.
self.fields["mission"].queryset = Mission.objects.filter(study=self.study)

# Service : chaque élément lié doit appartenir à la même étude.
if related is not None and related.study_id != study.id:
    raise PermissionDenied
```

Un identifiant forgé est rejeté par le formulaire (« choix invalide »), et le service
le refuserait de toute façon.

---

## 6. Supprimer sans perdre la trace

Les éléments d'une étude **en cours** sont du travail en construction : les supprimer
est légitime. Mais :

- seuls les rôles d'édition le peuvent, après une **page de confirmation** ;
- c'est impossible dans une étude **validée** (figée) ;
- l'événement « Élément d'atelier supprimé » est écrit dans le journal d'audit **avant**
  la suppression, dans la même transaction : la trace survit à l'élément.

Si l'élément est encore utilisé, la base lève `ProtectedError`. Le service l'attrape et
explique à l'utilisateur ce qu'il doit modifier d'abord. Le point de sauvegarde
(`transaction.atomic()` imbriqué) annule aussi l'événement d'audit : rien n'est tracé,
puisque rien n'a eu lieu.

---

## 7. Copier une étude : reconstruire les liens

Lors d'une nouvelle version, copier les lignes ne suffit pas. La valeur métier copiée
doit pointer vers la **mission copiée**, pas vers l'originale (qui appartient à la
version figée). D'où des dictionnaires « ancien identifiant → nouvel objet » :

```python
missions = {old.pk: clone(old) for old in Mission.objects.filter(study=source)}
values = {
    old.pk: clone(old, mission=missions.get(old.mission_id))  # lien reconstruit
    for old in BusinessValue.objects.filter(study=source)
}
```

L'ordre compte : on copie d'abord ce qui est **référencé** (missions), puis ce qui
**référence** (valeurs métier, puis biens supports et événements).

---

## 8. Un noyau qui ne connaît pas les méthodes

`risk_core` (le noyau) ne doit pas importer `ebios` : sinon, ajouter MEHARI
obligerait à modifier le noyau. On applique l'**inversion de dépendance** : le noyau
propose un point d'extension, la méthode s'y inscrit au démarrage.

```python
# apps/ebios/apps.py — exécuté au démarrage de Django
def ready(self):
    register_version_copier(copy_ebios_content)  # copy_workshop1 jusqu'à l'étape 3c
```

Le noyau appelle ensuite toutes les fonctions inscrites, **dans la transaction** de
création de la version : si une copie échoue, la version n'est pas créée du tout
(test `test_echec_de_copie_annule_la_version`).

---

## 9. Guider sans bloquer : la complétude

EBIOS RM est **itératif** : on revient sur l'atelier 1 après les suivants. On ne bloque
donc rien, mais on affiche une liste de contrôle (6 points), calculée par une fonction
pure (`evaluate_completeness`). Exemple de point : « chaque valeur métier a au moins un
événement redouté » ; une seule valeur oubliée suffit à le signaler.

---

## 10. Accessibilité des formulaires

- Les **groupes de cases à cocher** (catégories d'impacts, valeurs métier supportées)
  sont dans un `<fieldset>` avec un `<legend>` : le lecteur d'écran annonce le nom du
  groupe avant chaque case. Django signale ces champs par `field.use_fieldset`.
- Django 6 relie automatiquement chaque erreur à son champ (`aria-invalid`,
  `aria-describedby`).
- Les liens « Modifier » / « Supprimer » contiennent le nom de l'élément, masqué
  visuellement : un lecteur d'écran lit « Supprimer Serveur du dossier patient » et non
  dix fois « Supprimer ».
- Une **aide méthodologique** repliable (`<details>`) accompagne chaque section (ENF-UX-5).

---

## 11. Limites connues

| Limite | Parade actuelle | À faire |
|--------|-----------------|---------|
| ~~Socle de sécurité non relié au module conformité (EF-20 CA3).~~ | Réalisé à la recette V1 : un référentiel peut être relié à une évaluation (taux et écarts affichés). | — |
| Sur mobile, les tableaux à 5-6 colonnes défilent horizontalement dans leur cadre. | Pas de débordement de la page. | Affichage en cartes sur petit écran (guide UI/UX). |
| Supprimer un bien support retire ses liens avec les valeurs métier sans avertissement spécifique. | Page de confirmation, trace d'audit. | Lister les liens retirés sur la page de confirmation. |

---

## 12. Exercices

1. **Méthode** — Pour un cabinet comptable fictif, proposez 2 missions, 3 valeurs
   métier, 3 biens supports et 2 événements redoutés avec leur gravité.
2. **Sécurité** — Avec les outils de développement du navigateur (F12), ajoutez un
   champ caché `organization` au formulaire d'ajout de mission et envoyez-le. Que
   devient la valeur ? Quel test le vérifie ?
3. **Code** — Ajoutez au catalogue un champ `criticality` (criticité) aux biens
   supports : quels fichiers devez-vous modifier ? (Indice : modèle, migration,
   `kinds.py`, formulaire, gabarit.)
4. **Réflexion** — Pourquoi l'événement d'audit est-il écrit **avant** `item.delete()` ?

---

## 13. Questions d'entretien

- « Quelle différence entre valeur métier et bien support dans EBIOS RM ? Pourquoi
  évaluer la gravité sur la valeur métier ? »
- « Qu'est-ce que l'affectation de masse ? Comment la prévenez-vous ? »
- « Une page est bien cloisonnée par organisation : est-ce suffisant contre l'IDOR ? »
- « Comment copier un graphe d'objets reliés sans conserver de liens vers l'original ? »
- « Qu'est-ce que l'inversion de dépendance ? Donnez un exemple concret. »
