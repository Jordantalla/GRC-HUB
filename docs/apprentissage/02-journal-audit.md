# Étape 2 (partie 1) — Le journal d'audit

> Guide pédagogique. Objectif : comprendre comment rendre un historique
> **fiable** — c'est-à-dire impossible à modifier en silence — et pourquoi c'est
> une exigence centrale en GRC.

## Sommaire

1. [Pourquoi un journal d'audit ?](#1-pourquoi-un-journal-daudit-)
2. [Ce qui est enregistré](#2-ce-qui-est-enregistré)
3. [Propriété n°1 : ajout seul](#3-propriété-n1--ajout-seul)
4. [Propriété n°2 : le chaînage HMAC](#4-propriété-n2--le-chaînage-hmac)
5. [Propriété n°3 : pas d'action sans trace](#5-propriété-n3--pas-daction-sans-trace)
6. [Les signaux : écouter sans modifier](#6-les-signaux--écouter-sans-modifier)
7. [Les variables de contexte](#7-les-variables-de-contexte)
8. [Vie privée et RGPD](#8-vie-privée-et-rgpd)
9. [Ce que les tests par mutation ont appris](#9-ce-que-les-tests-par-mutation-ont-appris)
10. [Limites connues](#10-limites-connues)
11. [Exercices](#11-exercices)
12. [Questions d'entretien](#12-questions-dentretien)

---

## 1. Pourquoi un journal d'audit ?

En GRC, une décision n'a de valeur que si l'on peut prouver **qui l'a prise et quand** :
qui a accepté tel risque résiduel, qui a validé la déclaration d'applicabilité, qui a
donné les droits de RSSI à tel compte. C'est ce qu'on appelle la **traçabilité** et la
**non-répudiation** (menace R de STRIDE : *Repudiation*).

Les référentiels l'exigent explicitement :
- **ISO/IEC 27001, annexe A** : mesures sur la journalisation et la protection des journaux ;
- **NIS2, art. 21** : gestion des incidents — impossible sans traces fiables.

Un journal que l'on peut modifier ne prouve rien. D'où les trois propriétés ci-dessous.

---

## 2. Ce qui est enregistré

| Catégorie | Événements |
|-----------|------------|
| Sécurité des comptes | connexion, échec de connexion, déconnexion, mot de passe modifié ou réinitialisé |
| Double authentification | activation, désactivation, codes de récupération régénérés, code erroné |
| Organisations | création, membre ajouté / réactivé / retiré, rôle modifié (avant → après) |

Chaque événement contient : numéro d'ordre, date, auteur, organisation, action, cible,
détails, adresse IP, navigateur, et deux empreintes (la sienne et celle du précédent).

**Jamais** de mot de passe ni de secret : un test vérifie qu'un mauvais mot de passe
saisi n'apparaît nulle part dans l'événement « échec de connexion ».

---

## 3. Propriété n°1 : ajout seul

On peut **ajouter** des événements, jamais les **modifier** ni les **supprimer**.
Trois couches de protection (défense en profondeur) :

| Couche | Mécanisme | Ce qu'elle bloque |
|--------|-----------|-------------------|
| Modèle Django | `save()` et `delete()` lèvent `PermissionError` | Le code de l'application |
| QuerySet | `update()` et `delete()` en masse interdits | `AuditEvent.objects.all().delete()` |
| Base de données | **Déclencheurs SQL** (`BEFORE UPDATE`, `BEFORE DELETE`) | Un script SQL direct, un outil d'administration de base |

Un **déclencheur** (*trigger*) est un petit programme stocké **dans la base**, exécuté
automatiquement avant une opération. Le nôtre répond toujours : « interdit ».
Voir `apps/audit_log/migrations/0002_append_only_triggers.py` (versions SQLite et PostgreSQL).

> 💡 Conséquence : un utilisateur présent dans le journal ne peut plus être supprimé
> (`on_delete=PROTECT`). On le **désactive**. C'est voulu : supprimer l'auteur d'une
> décision effacerait la preuve.

---

## 4. Propriété n°2 : le chaînage HMAC

### L'idée

Chaque événement contient l'empreinte de l'événement précédent :

```mermaid
flowchart LR
    G["000…0<br/>(origine)"] --> E1["n°1<br/>empreinte A"]
    E1 --> E2["n°2<br/>précédente = A<br/>empreinte B"]
    E2 --> E3["n°3<br/>précédente = B<br/>empreinte C"]
```

Si quelqu'un modifie le n°2, son empreinte ne correspond plus à son contenu ; s'il
supprime le n°2, le n°3 pointe vers une empreinte qui n'existe plus. Dans les deux
cas, `python manage.py verify_audit_log` le détecte.

### Pourquoi HMAC et pas un simple SHA-256 ?

Avec un simple SHA-256, un attaquant ayant accès à la base pourrait modifier un
événement **puis recalculer toutes les empreintes suivantes** : la chaîne serait de
nouveau cohérente.

**HMAC** (*Hash-based Message Authentication Code*) = SHA-256 combiné à une **clé
secrète**. Sans la clé `AUDIT_LOG_HMAC_KEY` (stockée **hors de la base**, dans `.env`),
impossible de produire des empreintes valides. Un test le prouve : une chaîne
recalculée avec une autre clé est rejetée.

```python
hmac.new(cle, contenu_canonique, hashlib.sha256).hexdigest()
```

### Deux détails qui comptent

- **Représentation canonique** : le contenu est sérialisé en JSON avec les clés **triées**
  et un format fixe. Sinon, le même événement pourrait produire des octets différents
  et la vérification échouerait sans raison.
- **Comparaison en temps constant** (`hmac.compare_digest`) : une comparaison naïve
  s'arrête au premier caractère différent, ce qui peut révéler des informations via le
  temps de réponse (attaque temporelle).
- **Normalisation avant calcul** : Django réécrit certaines adresses IPv6 en les
  enregistrant. On calcule donc l'empreinte sur la forme **déjà normalisée**.

---

## 5. Propriété n°3 : pas d'action sans trace

L'écriture dans le journal se fait **dans la même transaction** que l'action métier :

```python
@transaction.atomic
def change_role(...):
    target.save(...)            # 1. l'action
    _audit_member(...)          # 2. la trace — si elle échoue, 1. est annulée
```

Si le journal est indisponible, le changement de rôle est **annulé**. C'est le
principe *fail closed* (échec sûr). L'inverse (*fail open*) — faire l'action et
ignorer l'échec du journal — créerait des actions invisibles.

---

## 6. Les signaux : écouter sans modifier

Pour tracer les connexions, inutile de modifier le code d'allauth : Django et allauth
**émettent des signaux** (« un utilisateur vient de se connecter ») auxquels on
s'abonne :

```python
@receiver(auth_signals.user_logged_in)
def on_login(sender, request, user, **kwargs):
    record_event(action=AuditAction.LOGIN, actor=user, target=user)
```

C'est le patron de conception **Observateur** (*Observer*). Les abonnements sont
activés dans `AuditLogConfig.ready()` (fichier `apps.py`).

---

## 7. Les variables de contexte

Problème : `change_role()` ne connaît pas la requête HTTP, donc pas l'adresse IP.
Plutôt que d'ajouter un paramètre `request` partout, un **middleware** range l'IP et le
navigateur dans une **variable de contexte** (`contextvars`), propre à chaque requête.
Le service d'audit la lit au moment d'écrire.

> 🔐 On utilise `REMOTE_ADDR` (l'adresse vue par le serveur) et **pas** l'en-tête
> `X-Forwarded-For`, que n'importe quel client peut inventer pour masquer son adresse.

---

## 8. Vie privée et RGPD

Une adresse IP est une **donnée personnelle**. Application du principe de minimisation :

- l'IP est enregistrée (utile pour enquêter sur un incident) ;
- elle **n'est pas affichée** au RSSI dans la page de l'organisation (un test le vérifie) ;
- seul l'administrateur de plateforme la voit, en lecture seule ;
- une **durée de conservation** reste à définir (voir limites).

---

## 9. Ce que les tests par mutation ont appris

On a introduit 5 défauts volontaires pour vérifier que les tests les détectent :

| Défaut introduit | Détecté ? | Enseignement |
|------------------|:---------:|--------------|
| Page du journal non filtrée par organisation | ✅ | Le cloisonnement est bien testé. |
| Vérification HMAC désactivée | ✅ | |
| Changement de rôle non tracé | ✅ | |
| Journal écrit « hors transaction » (*fail open*) sur le retrait | ❌ puis ✅ | **Trou dans les tests** : le *fail closed* n'était testé que pour le changement de rôle. Test étendu aux 3 opérations. |
| Empreinte précédente retirée du calcul HMAC | ❌ | **Mutant équivalent** : le numéro d'ordre est scellé et le lien est vérifié séparément, donc aucune attaque ne devient possible. Champ conservé par bonne pratique. |

Leçon : « tous les tests passent » ne veut pas dire « tout est testé ».

---

## 10. Limites connues

| Limite | Parade actuelle | À faire |
|--------|-----------------|---------|
| Supprimer les **derniers** événements (troncature) laisse une chaîne cohérente. | La commande affiche le dernier maillon ; le noter hors de la plateforme, puis vérifier avec `--min-sequence N`. | Planifier la vérification et l'envoi automatique de l'ancre (V3). |
| Un administrateur ayant la base **et** la clé HMAC peut tout réécrire. | Séparer la garde de la clé et l'accès à la base. | Exporter le journal vers un système externe (SIEM). |
| Modifications faites dans l'administration Django non tracées dans ce journal. | Django conserve son propre historique d'administration. | À intégrer si nécessaire. |
| Durée de conservation des IP non définie. | — | Définir une politique (ex. 12 mois). |
| Déclencheurs PostgreSQL écrits mais **non testés** (pas de PostgreSQL sur le poste). | — | Tester lors du passage à PostgreSQL. |

---

## 11. Exercices

1. **Observation** — Connectez-vous, échouez une fois, puis lancez
   `python manage.py verify_audit_log`. Notez le dernier maillon affiché.
2. **Attaque simulée** — Dans `python manage.py dbshell`, essayez
   `UPDATE audit_log_auditevent SET actor_email='x';`. Que répond la base ? Pourquoi ?
3. **Nouveau test** — Écrivez un test vérifiant que la réinitialisation du mot de
   passe crée un événement `auth.password_reset` (inspirez-vous de `test_deconnexion`).
4. **Réflexion** — Pourquoi la clé HMAC ne doit-elle **pas** être stockée dans la base
   de données ? Que se passerait-il si elle était perdue ?

---

## 12. Questions d'entretien

- « Comment garantissez-vous qu'un journal d'audit n'a pas été falsifié ? »
- « Quelle différence entre un hachage et un HMAC ? Pourquoi HMAC ici ? »
- « Que se passe-t-il si l'écriture du journal échoue ? Pourquoi ce choix ? »
- « Quelle est la limite d'une chaîne d'empreintes, et comment la compensez-vous ? »
- « Comment conciliez-vous traçabilité et RGPD ? »
