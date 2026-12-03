# Étape 1 — Le squelette Django sécurisé

> Guide pédagogique. Objectif : comprendre **ce qui a été construit, comment ça
> fonctionne et pourquoi** chaque choix a été fait, pour pouvoir le refaire et le
> défendre en entretien.

## Sommaire

1. [Vue d'ensemble : le trajet d'une requête](#1-vue-densemble--le-trajet-dune-requête)
2. [L'environnement de travail](#2-lenvironnement-de-travail)
3. [Projet et applications Django](#3-projet-et-applications-django)
4. [La configuration et les secrets](#4-la-configuration-et-les-secrets)
5. [Les modèles et les migrations](#5-les-modèles-et-les-migrations)
6. [Le contrôle d'accès : le cœur de la sécurité](#6-le-contrôle-daccès--le-cœur-de-la-sécurité)
7. [Les services : où vivent les règles métier](#7-les-services--où-vivent-les-règles-métier)
8. [Formulaires, vues et gabarits](#8-formulaires-vues-et-gabarits)
9. [Les protections de sécurité en place](#9-les-protections-de-sécurité-en-place)
10. [Les tests](#10-les-tests)
11. [Notions Python rencontrées](#11-notions-python-rencontrées)
12. [Exercices](#12-exercices)
13. [Questions d'entretien](#13-questions-dentretien)

---

## 1. Vue d'ensemble : le trajet d'une requête

Quand un utilisateur ouvre `/org/<uuid>/membres/`, voici ce qui se passe :

```mermaid
flowchart TD
    A[Navigateur] -->|requête HTTP| B[Middlewares<br/>sécurité, session, CSRF, utilisateur]
    B --> C[config/urls.py<br/>/org/ → apps/organizations/urls.py]
    C --> D[Vue MemberListView]
    D --> E{OrganizationAccessMixin<br/>connecté ? membre ? MFA ? permission ?}
    E -->|refus| X[302 connexion / 404 / 403]
    E -->|accordé| F[Sélecteur members_of<br/>lecture filtrée par organisation]
    F --> G[(Base de données)]
    D --> H[Gabarit member_list.html]
    H -->|réponse HTML + en-têtes de sécurité| A
```

Retenez cette chaîne : **URL → vue → contrôle d'accès → sélecteur/service → modèle → gabarit**.
Chaque maillon a une seule responsabilité ; c'est le principe de **séparation des
responsabilités** (Separation of Concerns).

---

## 2. L'environnement de travail

### L'environnement virtuel (`.venv`)

Un environnement virtuel est un **dossier Python isolé** propre au projet. Les
bibliothèques installées pour ce projet ne se mélangent pas avec celles d'autres projets.

```powershell
python -m venv .venv            # crée l'environnement
.\.venv\Scripts\Activate.ps1    # l'active (le terminal affiche alors "(.venv)")
```

### Les dépendances épinglées

`requirements.txt` liste les bibliothèques **avec leur version exacte** (`Django==6.1.4`).
Sans cela, une installation dans six mois pourrait récupérer une version différente
et casser l'application. On sépare :

- `requirements.txt` : ce dont l'application a besoin pour **fonctionner** ;
- `requirements-dev.txt` : les outils de **développement** (tests, analyse).

> 🔐 **Sécurité** : chaque dépendance est du code tiers qui s'exécute avec les droits de
> l'application (risque de chaîne d'approvisionnement, THREAT_MODEL E3). On en ajoute peu,
> on les épingle, et `pip-audit` vérifie les vulnérabilités connues.

---

## 3. Projet et applications Django

Django distingue :

- le **projet** (`config/`) : la configuration globale (paramètres, URL principales) ;
- les **applications** (`apps/accounts`, `apps/organizations`…) : des modules métier
  indépendants, chacun avec ses modèles, vues, gabarits et tests.

Chaque application suit la même organisation :

| Fichier | Rôle | Analogie |
|---------|------|----------|
| `models.py` | Structure des données (tables) | Le plan de la base |
| `selectors.py` | Lectures sécurisées | Le guichet qui vérifie votre badge avant de vous donner un dossier |
| `services.py` | Règles métier (écritures) | Le règlement intérieur |
| `forms.py` | Validation des saisies | Le contrôle à l'entrée |
| `views.py` | Orchestration d'une page | Le chef d'orchestre |
| `urls.py` | Adresses des pages | L'annuaire |
| `admin.py` | Interface d'administration | La salle des machines |
| `tests/` | Tests automatisés | Le contrôle qualité |

---

## 4. La configuration et les secrets

### Une configuration par environnement

`config/settings/` contient `base.py` (commun), puis `dev.py`, `test.py` et `prod.py`.
Chacun commence par `from .base import *` et **surcharge** ce qui change.
Exemple : `DEBUG = True` en développement, `False` en production.

> ❓ **Pourquoi `DEBUG=False` est vital en production ?** En mode debug, une erreur
> affiche le code source, les variables et la configuration : un cadeau pour un attaquant.

### Les secrets hors du code

Les secrets (`SECRET_KEY`, `MFA_ENCRYPTION_KEY`) sont dans le fichier `.env`, **ignoré par
Git** (voir `.gitignore`). Le dépôt ne contient que `.env.example`, un modèle sans valeur réelle.

```python
SECRET_KEY = env("SECRET_KEY")  # erreur immédiate si la variable manque
```

C'est le principe de **défaillance sûre** (*fail securely*) : en production, si un
secret manque, l'application **refuse de démarrer** plutôt que de tourner mal protégée.
Nous l'avons vérifié : sans `.env`, la commande échoue avec
`ImproperlyConfigured: Set the SECRET_KEY environment variable`.

---

## 5. Les modèles et les migrations

### Un modèle = une table

```python
class Organization(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField("nom", max_length=200)
```

Chaque attribut devient une colonne. Django traduit ensuite vos manipulations Python en SQL :
`Organization.objects.filter(name="X")` devient `SELECT ... WHERE name = 'X'`.

> 🔐 **Injection SQL** : l'ORM (*Object-Relational Mapper*) envoie toujours les valeurs
> **séparément** de la requête (requêtes paramétrées). Une saisie malveillante comme
> `' OR 1=1 --` est traitée comme du texte, jamais comme du SQL.

### Pourquoi des UUID plutôt que 1, 2, 3… ?

Avec des numéros, `/org/5/` donne envie d'essayer `/org/6/`. Un UUID
(`4d42a02f-ca51-...`) ne se devine pas. **Attention** : ce n'est qu'une protection
d'appoint (défense en profondeur). La vraie protection reste la vérification d'accès (§6).

### Le modèle utilisateur personnalisé

Django fournit un modèle `User` avec un « nom d'utilisateur ». Nous voulions une connexion
**par e-mail** : nous avons donc défini notre propre modèle (`apps/accounts/models.py`) et
déclaré `AUTH_USER_MODEL = "accounts.User"`. Ce choix doit être fait **avant la première
migration** : il est très difficile de le changer ensuite.

### Les migrations

Une migration est un fichier qui décrit **comment faire évoluer la base** (créer une table,
ajouter une colonne…). Le cycle est toujours le même :

```powershell
python manage.py makemigrations   # Django compare vos modèles à la base et génère le fichier
python manage.py migrate          # applique les migrations à la base
```

Les migrations sont versionnées avec le code : tout le monde obtient la même structure de base.

### Les contraintes en base de données

```python
models.UniqueConstraint(fields=["user", "organization"], name="unique_membership_per_org")
```

Pourquoi en base et pas seulement dans le code ? Parce qu'une règle écrite uniquement en
Python peut être contournée (script, bug, accès direct). La base est le **dernier rempart**
de l'intégrité des données. Un test vérifie qu'un doublon lève bien une `IntegrityError`.

---

## 6. Le contrôle d'accès : le cœur de la sécurité

### Le risque n°1 : l'IDOR

**IDOR** (*Insecure Direct Object Reference*) : un utilisateur modifie un identifiant dans
l'URL et accède aux données de quelqu'un d'autre. Dans une plateforme GRC, cela reviendrait
à lire **la cartographie des failles d'une autre entreprise**. C'est la menace T1/I1 du
modèle de menace, classée en priorité n°1.

### Trois mécanismes complémentaires

**1. La matrice des permissions** (`apps/organizations/permissions.py`)

```python
ROLE_PERMISSIONS = {
    Role.RSSI: frozenset(Perm),                 # toutes les permissions
    Role.READER: frozenset({Perm.ORG_VIEW, Perm.STUDY_VIEW, Perm.DELIVERABLE_EXPORT}),
    ...
}
```

C'est la **source unique de vérité** : aucun `if role == "RSSI"` dispersé dans le code.
Ce qui n'est pas listé est interdit (**refus par défaut**, *deny by default*).

**2. Les sélecteurs** (`apps/organizations/selectors.py`)

Toute lecture passe par une fonction qui **impose le filtre** par organisation :

```python
def get_membership_in_org(organization, membership_id):
    return Membership.objects.filter(organization=organization, id=membership_id).first()
```

Même si un attaquant met dans l'URL l'identifiant d'un membre d'une autre organisation,
la recherche ne le trouve pas → 404.

**3. Le mixin d'accès** (`apps/organizations/access.py`)

Un *mixin* est une classe qu'on « mélange » à une autre pour lui ajouter un comportement.
Chaque vue d'organisation hérite de `OrganizationAccessMixin`, qui vérifie dans l'ordre :

| Étape | Contrôle | Si refusé |
|-------|----------|-----------|
| 1 | L'utilisateur est-il connecté ? | Redirection vers la connexion |
| 2 | La vue a-t-elle déclaré une permission ? | Erreur de programmation |
| 3 | Est-il membre actif de cette organisation ? | **404** |
| 4 | Son rôle exige-t-il le MFA, et l'a-t-il activé ? | Redirection vers l'activation |
| 5 | Son rôle a-t-il la permission ? | **403** |

> ❓ **Pourquoi 404 et pas 403 à l'étape 3 ?** Un 403 dirait « cette organisation existe,
> mais vous n'y avez pas accès ». Un 404 ne révèle même pas son existence.

### Masquer un bouton n'est pas une protection

Dans les gabarits, `{% if can.org_manage_members %}` cache le lien « Membres » aux
lecteurs. C'est du **confort d'ergonomie**. Un attaquant peut toujours taper l'URL ou
envoyer une requête forgée : c'est le serveur qui refuse (un test le vérifie avec un POST direct).

---

## 7. Les services : où vivent les règles métier

`apps/organizations/services.py` contient les règles, par exemple « une organisation
garde toujours au moins un RSSI actif ».

```python
@transaction.atomic
def deactivate_member(*, actor, target):
    _require(actor, Perm.ORG_MANAGE_MEMBERS)  # défense en profondeur
    if target.user_id == actor.user_id:
        raise MembershipError("Vous ne pouvez pas vous retirer vous-même...")
    _ensure_not_last_rssi(target)
    target.is_active = False  # on désactive, on ne supprime pas
    target.save(update_fields=["is_active", "updated_at"])
```

Quatre idées à retenir :

1. **Défense en profondeur** : le service revérifie la permission, même si la vue l'a fait.
   Lors du test par mutation (§10), retirer le filtre du sélecteur n'a pas suffi à ouvrir
   la faille : le service a bloqué l'action.
2. **Transaction** (`@transaction.atomic`) : tout réussit, ou rien n'est enregistré.
3. **Verrouillage** (`select_for_update()`) : si deux RSSI se retirent mutuellement à la même
   seconde, les lignes sont verrouillées et la règle « au moins un RSSI » reste respectée
   (condition de concurrence, *race condition*).
4. **Désactiver plutôt que supprimer** : on conserve la traçabilité de qui a eu quel rôle.

---

## 8. Formulaires, vues et gabarits

### Les formulaires valident tout

```python
role = forms.ChoiceField(choices=Role.choices)
```

Si quelqu'un modifie la page avec les outils du navigateur pour envoyer `role=ADMIN`,
le formulaire refuse : la valeur n'est pas dans la liste. **Toute donnée venant du
navigateur est non fiable.**

### Les vues restent fines

Une vue ne contient aucune règle métier : elle enchaîne contrôle d'accès → formulaire →
service → réponse. En cas d'erreur métier, le message s'affiche **et la saisie est conservée**.

### Les gabarits et l'accessibilité

- `{% extends "base.html" %}` : chaque page hérite de la mise en page commune.
- Lien « Aller au contenu principal » pour la navigation au clavier.
- Messages annoncés aux lecteurs d'écran (`aria-live`).
- Les messages combinent **couleur ET texte** (« Succès : », « Erreur : ») : une information
  ne doit jamais reposer sur la couleur seule (daltonisme).
- `:focus-visible` : contour jaune bien visible lors de la navigation au clavier.

---

## 9. Les protections de sécurité en place

| Menace | Protection | Où |
|--------|------------|----|
| Vol de mot de passe en base | Hachage Argon2 | `PASSWORD_HASHERS` |
| Force brute sur la connexion | 5 échecs / 5 min par compte | `ACCOUNT_RATE_LIMITS` |
| Mot de passe faible | 12 caractères min., liste des mots courants | `AUTH_PASSWORD_VALIDATORS` |
| Énumération des comptes | Réponse identique que le compte existe ou non | `ACCOUNT_PREVENT_ENUMERATION` |
| Vol de la base → contournement du MFA | Secrets TOTP **chiffrés** (Fernet) | `apps/accounts/mfa_adapter.py` |
| Connexion admin sans MFA | Page de connexion admin remplacée par celle d'allauth | `config/urls.py` |
| XSS (script injecté) | Échappement automatique + CSP stricte avec *nonce* | `SECURE_CSP` |
| CSRF (action forcée depuis un autre site) | Jeton CSRF sur chaque formulaire | `{% csrf_token %}` |
| Clickjacking (site piégé dans une iframe) | `X-Frame-Options: DENY` | `X_FRAME_OPTIONS` |
| Vol du cookie de session | `HttpOnly`, `SameSite`, `Secure` en prod | `SESSION_COOKIE_*` |
| Fuite par les pages d'erreur | Pages 403/404/500 personnalisées, `DEBUG=False` | `templates/` |

### Zoom : le chiffrement des secrets TOTP

En lisant le code d'allauth, on a découvert que les secrets TOTP sont stockés **en clair**
par défaut. Or quiconque possède ce secret peut générer des codes valides. Nous avons
écrit un *adaptateur* qui les chiffre avec **Fernet** (bibliothèque `cryptography`,
AES + HMAC). Vérification réelle en base : `gAAAAABrEYFb...` au lieu du secret.

> Règle d'or : **on n'invente jamais d'algorithme cryptographique**. On utilise une
> bibliothèque reconnue et on garde la clé **hors de la base**.

---

## 10. Les tests

Lancer les tests : `python -m pytest`. Résultat actuel : **120 tests réussis**.

### Les briques de pytest

- **Fixture** : prépare un contexte réutilisable. `org_a` crée une organisation avec un
  membre par rôle ; un test l'utilise simplement en la nommant en paramètre.
- **Fabrique** (`tests/factories.py`) : `MembershipFactory(role=Role.READER)` crée un objet
  valide en ne précisant que ce qui compte.
- **Paramétrage** : `@pytest.mark.parametrize("role", Role.values)` exécute le même test
  pour chaque rôle.

### Tester les exigences, pas l'implémentation

`test_permissions.py` contient sa **propre copie** de la matrice des exigences. Si quelqu'un
modifie `permissions.py` par erreur, le test échoue. Tester le code avec lui-même ne
prouverait rien.

### Le test par mutation : vérifier que les tests servent à quelque chose

Les 115 premiers tests sont passés du premier coup. Pour vérifier qu'ils détectaient
vraiment les failles, nous avons **introduit volontairement** deux failles :

| Faille introduite | Résultat |
|-------------------|----------|
| Suppression du filtre d'organisation dans un sélecteur (IDOR) | ❌ 1 test échoue → faille détectée |
| Désactivation du MFA obligatoire pour les RSSI | ❌ 1 test échoue → faille détectée |

Puis le code a été restauré. Un test qui ne peut pas échouer ne protège rien.

---

## 11. Notions Python rencontrées

| Notion | Exemple dans le projet | En une phrase |
|--------|------------------------|---------------|
| Classe et héritage | `class User(AbstractBaseUser, PermissionsMixin)` | `User` récupère les fonctionnalités de ses classes parentes. |
| Décorateur | `@transaction.atomic`, `@admin.register(User)` | Une fonction qui « enveloppe » une autre pour lui ajouter un comportement. |
| Arguments nommés obligatoires | `def add_member(*, actor, email, role)` | Le `*` oblige à écrire `add_member(actor=..., email=...)`. |
| Annotations de type | `def get_active_membership(user: User, ...) -> Membership \| None` | Documentent ce qu'une fonction reçoit et renvoie. |
| f-string | `f"{user} a été ajouté(e)"` | Insère des variables dans un texte. |
| `StrEnum` | `class Perm(StrEnum)` | Une liste fermée de valeurs nommées ; évite les fautes de frappe. |
| `frozenset` | `frozenset({Perm.ORG_VIEW, ...})` | Un ensemble **non modifiable**. |
| Exception personnalisée | `class MembershipError(Exception)` | Un type d'erreur propre au métier, attrapé par `try/except`. |
| `@cache` | `def _fernet()` | Calcule une fois, puis réutilise le résultat. |

---

## 12. Exercices

Pour vous entraîner (faites-les sur une branche Git, puis lancez `python -m pytest`) :

1. **Lecture** — Ouvrez `apps/organizations/access.py` et expliquez, avec vos mots, pourquoi
   l'étape « membre ? » est placée **avant** l'étape « permission ? ».
2. **Modification guidée** — Le rôle Contributeur doit désormais pouvoir exporter les
   livrables. Modifiez **un seul fichier** de code… et constatez qu'un test échoue.
   Pourquoi est-ce une bonne chose ? Quel autre fichier faut-il mettre à jour ?
3. **Nouveau test** — Écrivez un test qui vérifie qu'un **contributeur** ne peut pas
   ajouter de membre par un POST direct sur `member_add`. Inspirez-vous de
   `test_gestion_des_membres_interdite_hors_rssi`.
4. **Exploration** — Dans le navigateur, connectez-vous en lecteur, ouvrez les outils de
   développement (F12), onglet *Réseau*, et observez l'en-tête `Content-Security-Policy`.
   Quelles sources de scripts sont autorisées ?

---

## 13. Questions d'entretien

Entraînez-vous à répondre oralement en 1 à 2 minutes :

- « Comment empêchez-vous un client de voir les données d'un autre ? »
- « Pourquoi des UUID ? Est-ce suffisant ? »
- « Votre application est un outil de cybersécurité : comment l'avez-vous sécurisée elle-même ? »
- « Qu'est-ce que la défense en profondeur ? Donnez un exemple tiré de votre code. »
- « Comment savez-vous que vos tests de sécurité fonctionnent ? » (→ test par mutation)
- « Vous avez découvert un comportement par défaut risqué dans une bibliothèque : lequel, et qu'avez-vous fait ? »
