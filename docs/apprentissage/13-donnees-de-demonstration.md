# Étape 7 — Jeu de démonstration

> Guide pédagogique. Objectif : comprendre comment produire des données de démonstration
> **réalistes mais fictives**, et quatre techniques : passer par les **services** plutôt
> que par la base, tout faire dans **une transaction**, générer des **secrets** sans
> jamais les afficher, et écrire un fichier **sans l'écraser**.

## Sommaire

1. [Pourquoi un jeu de démonstration ?](#1-pourquoi-un-jeu-de-démonstration-)
2. [Ce que crée la commande (EF-60)](#2-ce-que-crée-la-commande-ef-60)
3. [Passer par les services, pas par la base](#3-passer-par-les-services-pas-par-la-base)
4. [Tout ou rien : la transaction](#4-tout-ou-rien--la-transaction)
5. [Des mots de passe qui ne traînent nulle part](#5-des-mots-de-passe-qui-ne-traînent-nulle-part)
6. [Des données vraiment fictives](#6-des-données-vraiment-fictives)
7. [Tester les tests : la mutation](#7-tester-les-tests--la-mutation)
8. [Limites connues](#8-limites-connues)
9. [Exercices](#9-exercices)
10. [Questions d'entretien](#10-questions-dentretien)

---

## 1. Pourquoi un jeu de démonstration ?

Une application GRC vide ne montre rien : pas de matrice, pas de retard, pas de taux de
conformité. Pour la présenter (entretien, portfolio) ou la tester à la main, il faut des
données **cohérentes** : des risques issus de vrais scénarios, des mesures reliées à ces
risques, une SoA qui cite ces mesures.

Les saisir à la main prend une heure et doit être refait à chaque nouvelle base. Une
**commande** le fait en quelques secondes, toujours de la même façon :

```powershell
python manage.py load_demo
```

---

## 2. Ce que crée la commande (EF-60)

La « Clinique des Tilleuls », organisation **fictive**, entité *importante* au sens de
NIS2 (secteur de la santé) :

| Module | Contenu |
|--------|---------|
| Comptes (CA2) | RSSI, risk manager, contributeur, lecteur (`…@demo-grc.test`) |
| EBIOS RM | 2 missions, 3 valeurs métier, 5 biens supports, 4 événements redoutés, socle, 3 couples source/objectif (dont 1 écarté), 2 parties prenantes, 4 scénarios stratégiques, 5 scénarios opérationnels → **4 risques** ; étude **validée** par le RSSI |
| Traitement | 7 mesures couvrant tous les statuts, dont 2 en retard ; une mise à jour faite par le contributeur lui-même ; une **acceptation** de risque par le RSSI |
| Conformité | ISO 27001 entièrement évaluée (écarts, exclusions justifiées) avec **SoA v1 validée** ; NIS2 **en cours** (5 exigences sur 10) |

Le jeu est volontairement **imparfait** : un risque sans évaluation résiduelle (l'astérisque
du tableau de bord), un risque encore au-dessus du seuil, des mesures en retard. Un jeu où
tout est vert ne montrerait pas ce que l'outil sait signaler.

---

## 3. Passer par les services, pas par la base

La tentation : écrire directement en base (`Risk.objects.create(...)`). C'est plus court,
mais :

- les **règles métier** sont contournées : on pourrait créer un risque résiduel plus grave
  que le risque initial, une exclusion sans justification... et la démonstration
  montrerait des incohérences que l'application interdit ;
- le **journal d'audit** resterait vide : la page « Journal » ne montrerait rien.

`builder.py` appelle donc les mêmes fonctions que l'interface, **avec le rôle qui ferait
l'action** :

```python
# Le risk manager crée l'étude...
study = study_services.create_study(actor=manager, **content.STUDY)
...
# ... le RSSI la valide.
study = study_services.validate_study(actor=members[Role.RSSI], study=study)
```

Effet de bord utile : le jeu de démonstration est aussi un **test d'intégration**. Si une
évolution du code rend une donnée invalide, la commande échoue (c'est arrivé pendant
l'écriture : un objet « étude » périmé renvoyé après validation, détecté par un test).

Le contenu (`content.py`) ne contient que des **données**, référencées par des clés
courtes (`"dossier"`, `"rancon"`) que le constructeur remplace par les objets créés. On
peut relire ou modifier le scénario sans toucher à la mécanique.

---

## 4. Tout ou rien : la transaction

Une centaine d'opérations : que se passe-t-il si la 80ᵉ échoue ? Sans précaution, la
base contiendrait une demi-organisation, et relancer la commande échouerait (« existe
déjà »).

```python
with transaction.atomic():
    result = builder.build(today=timezone.localdate())
    append_credentials(path, result.organization.name, result.credentials)
```

Tout ce qui est dans le bloc est **annulé** à la moindre exception. Notez que l'écriture
du fichier d'identifiants est **dans** le bloc : si le disque est plein, les comptes ne
sont pas créés. Sinon, ils existeraient avec des mots de passe que personne ne connaît.

> Un fichier, lui, n'est pas annulé par la base. Si la base échouait **après**
> l'écriture (cas très rare), le fichier contiendrait des identifiants inutilisables :
> c'est le moindre mal, et le bloc est daté.

---

## 5. Des mots de passe qui ne traînent nulle part

Exigence CA2 : identifiants générés localement, **jamais dans le dépôt**. Quatre
précautions :

| Précaution | Code | Contre quoi ? |
|------------|------|---------------|
| Générateur **cryptographique** | `secrets.token_urlsafe(24)` (et non `random`) | Mot de passe prévisible |
| Règles du projet appliquées | `validate_password(password, user)` | Mot de passe refusé par la politique |
| **Jamais affichés** | Le terminal n'affiche que les adresses et le chemin du fichier | Historique du terminal, captures d'écran, journaux de CI |
| Fichier **ignoré par git** | `demo_credentials.txt` dans `.gitignore` ; tout autre nom dans le projet est refusé | Commit accidentel |

Pourquoi `random` ne convient pas ? Son générateur (Mersenne Twister) est conçu pour la
simulation : après avoir observé assez de sorties, on peut **prédire** les suivantes.
`secrets` utilise le générateur du système d'exploitation, conçu pour la cryptographie.

### Ajouter sans écraser

```python
descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
```

- `O_APPEND` : on écrit **à la fin** ; le contenu existant (d'autres identifiants) est
  conservé. `open(path, "w")` l'aurait effacé sans prévenir.
- `0o600` : sous Linux et macOS, fichier lisible par son seul propriétaire (sans effet
  sous Windows, où les droits du dossier utilisateur s'appliquent).

---

## 6. Des données vraiment fictives

Exigence CA3 : aucune donnée réelle. Concrètement :

- adresses en **`.test`**, domaine **réservé** par la RFC 2606 : il n'existe pas sur
  Internet, aucun courriel ne peut partir vers une vraie personne ;
- noms de personnes « Camille Démo », « Sacha Démo » ;
- organisation marquée « fictive, démonstration » dans son nom même ;
- la commande **refuse** de s'exécuter en production (`DEBUG=False`).

---

## 7. Tester les tests : la mutation

20 règles volontairement cassées (contrôle `DEBUG` retiré, transaction retirée, mot de
passe affiché, fichier écrasé, chemin versionnable accepté, mot de passe fixe, rejeu non
détecté, étude ou SoA non validée, domaine réel...).

- 19/20 détectées au premier passage.
- La survivante : supprimer la vérification `validate_password`. Un tirage aléatoire de
  32 caractères passe **toujours** les règles : la branche « tirage refusé » n'était
  jamais exécutée. Le test remplace désormais le générateur par une suite contrôlée (un
  tirage trop court, puis un bon) : 20/20.

C'est une variante de la leçon habituelle : pour tester une règle, il faut **provoquer**
la situation qu'elle gère, même si elle est rare en vrai. On remplace pour cela le hasard
par une valeur choisie (`monkeypatch`).

---

## 8. Limites connues

| Limite | Parade actuelle | À faire |
|--------|-----------------|---------|
| Mots de passe en clair dans un fichier local | Ignoré par git, droits restreints, développement seulement | Gestionnaire de mots de passe si le jeu sert en équipe |
| Pas de suppression ni de rechargement automatique | Recréer la base (`db.sqlite3`) puis `migrate` et `load_demo` | Commande `--reset` si le besoin apparaît |
| Un seul scénario (santé) | Contenu isolé dans `content.py` | Autres secteurs fictifs |
| Indisponible sur un site de démonstration en ligne (`DEBUG=False`) | Base préparée en développement | Option explicite et protégée pour un environnement de démonstration (V3) |

---

## 9. Exercices

1. **Lecture** — Ouvrez `apps/demo/content.py`. Quel risque restera au-dessus du seuil
   après traitement, et pourquoi ? Vérifiez sur le tableau de bord.
2. **Python** — Dans un terminal Python, comparez `random.random()` et
   `secrets.token_urlsafe(24)`. Pourquoi le second est-il adapté à un mot de passe ?
3. **Sécurité** — Lancez `python manage.py load_demo --output identifiants.txt` depuis le
   projet. Que se passe-t-il, et pourquoi ?
4. **Conception** — Ajoutez un cinquième scénario opérationnel dans `content.py` avec une
   vraisemblance de 5. Que répond la commande ? Quelle règle l'a arrêtée, et dans quel
   fichier ?

---

## 10. Questions d'entretien

- « Comment alimenter une application en données de test réalistes sans contourner ses
  règles ? »
- « Qu'est-ce qu'une transaction ? Que garantit l'atomicité ? »
- « Différence entre `random` et `secrets` en Python ? »
- « Comment éviter qu'un secret se retrouve dans un dépôt git ? Et s'il y est déjà ? »
- « Pourquoi des adresses en `.test` plutôt qu'en `.com` pour des données fictives ? »
