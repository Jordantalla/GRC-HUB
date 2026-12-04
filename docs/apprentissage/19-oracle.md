# Passer à Oracle : ce que l'ORM ne cache pas

> Guide pédagogique. Objectif : brancher l'application sur Oracle XE et comprendre
> pourquoi « l'ORM rend le code portable » n'est vrai qu'à 99 %. Le 1 % restant a
> demandé six corrections, toutes révélées par les tests.

## Sommaire

1. [Installer la connexion](#1-installer-la-connexion)
2. [Deux comptes, deux niveaux de droits](#2-deux-comptes-deux-niveaux-de-droits)
3. [Lancer les tests sur Oracle](#3-lancer-les-tests-sur-oracle)
4. [Les six différences rencontrées](#4-les-six-différences-rencontrées)
5. [Le piège du texte vide](#5-le-piège-du-texte-vide)
6. [Ce qu'Oracle ne protège pas encore](#6-ce-quoracle-ne-protège-pas-encore)
7. [Exercices](#7-exercices)
8. [Questions d'entretien](#8-questions-dentretien)

---

## 1. Installer la connexion

Django dialogue avec Oracle grâce au pilote **`oracledb`** (ajouté à `requirements.txt`).
En mode « thin », il parle directement au serveur : aucun logiciel client Oracle à
installer.

La connexion se décrit dans `.env`, avec une adresse :

```
DATABASE_URL=oracle://grc_app:MOT_DE_PASSE@/localhost:1521/XEPDB1
```

Remarquez le **`/` juste après `@`**. Sans lui, `XEPDB1` serait compris comme un « SID »
(l'ancien nom de l'instance, qui vaut `XE`). Avec lui, `localhost:1521/XEPDB1` est lu comme
un « nom de service », ce qui désigne la base enfichable où se trouvent nos tables.

> **XE, XEPDB1 ?** Depuis la version 12c, une installation Oracle est un *conteneur*
> (`XE`) qui héberge des bases *enfichables* (*pluggable databases*). XE 21c en crée une,
> `XEPDB1`. On travaille toujours dans celle-ci, jamais dans le conteneur racine.

---

## 2. Deux comptes, deux niveaux de droits

Le script [`scripts/oracle/comptes_developpement.sql`](../../scripts/oracle/comptes_developpement.sql)
crée deux comptes. C'est le principe du **moindre privilège** :

| Compte | Sert à | Droits |
|--------|--------|--------|
| `GRC_APP` | l'application | créer SES tables, séquences, déclencheurs, vues |
| `GRC_TEST_ADMIN` | les tests seulement | créer et supprimer un utilisateur temporaire |

Le lanceur de tests de Django crée un utilisateur Oracle jetable, y fabrique toutes les
tables, exécute les tests, puis supprime tout. Ces droits d'administration sont
dangereux : ils ne doivent jamais être ceux de l'application.

> **Et les mots de passe ?** Ils sont générés au hasard dans `.env`, qui n'est jamais
> versionné. Le script du dépôt n'en contient aucun : SQL Developer les demande
> (`&&mot_de_passe_grc_app`). `SET VERIFY OFF` évite qu'ils s'affichent dans la sortie.

---

## 3. Lancer les tests sur Oracle

```powershell
python -m pytest --ds=config.settings.test_oracle
```

`--ds` choisit un autre fichier de paramètres :
[`config/settings/test_oracle.py`](../../config/settings/test_oracle.py). Il reprend
`test.py` et remplace seulement la base. Comptez environ 2 min 30 au lieu de 50 s :
c'est le prix d'un vrai serveur.

Premier lancement : **25 échecs et 129 erreurs** sur 1107 tests. Chacun pointait vers une
vraie différence entre moteurs. Sans cette exécution, ces problèmes seraient apparus en
production.

---

## 4. Les six différences rencontrées

| # | Différence Oracle | Symptôme | Correction |
|---|-------------------|----------|------------|
| 1 | Toute commande de structure (DDL : `CREATE TRIGGER`…) **valide** la transaction en cours | Django refuse de créer les déclencheurs dans une transaction | `RunPython(..., atomic=False)` dans les 3 migrations |
| 2 | `SELECT … FOR UPDATE` interdit avec une limite de lignes | `.select_for_update().first()` refusé | `lock_one()` utilise `.get()`, sans limite ([`apps/locking.py`](../../apps/locking.py)) |
| 3 | Les longs textes (`TextField`) deviennent des `NCLOB`, impossibles à regrouper | `ORA-00932` sur `annotate(Max(...))` | calcul par **sous-requête** (`Subquery`) |
| 4 | Pas d'insertion « en ignorant les doublons » | `bulk_create(ignore_conflicts=True)` refusé | activé seulement si le moteur le propose |
| 5 | Pas de contrainte d'unicité **conditionnelle** | 3 protections d'allauth absentes (avertissement W036) | index unique sur expression (§5) |
| 6 | Le texte vide `''` est enregistré comme `NULL` | une NC sans statut acceptée par la base | contrainte complétée (§5) |

### Pourquoi une sous-requête règle le problème 3

Avec `annotate(Max("operational_scenarios__likelihood"))`, Django joint les deux tables
puis **regroupe sur toutes les colonnes** du scénario, longs textes compris :

```sql
SELECT scenario.*, MAX(op.likelihood) ... GROUP BY scenario.id, scenario.description, ...
```

Avec une sous-requête, le regroupement ne porte que sur la table des scénarios
opérationnels, qui n'a pas de long texte dans la clé :

```python
likeliest = (
    OperationalScenario.objects.filter(strategic_scenario=OuterRef("pk"))
    .order_by()
    .values("strategic_scenario")
    .annotate(likelihood_max=Max("likelihood"))
    .values("likelihood_max")
)
StrategicScenario.objects.annotate(max_likelihood=Subquery(likeliest))
```

`OuterRef("pk")` signifie « la clé de la ligne de la requête **extérieure** ».

### Le verrou du journal d'audit

Le journal verrouillait « le dernier événement » avec `.first()`. On lit maintenant son
numéro, on verrouille **cette** ligne par sa clé, puis on vérifie que personne n'a ajouté
de maillon pendant l'attente ; sinon on recommence. Un test simule cet écrivain
concurrent, et il échoue si l'on retire la boucle.

---

## 5. Le piège du texte vide

Oracle ne distingue pas `''` de `NULL`. Or SQL suit une **logique à trois valeurs** :
vrai, faux et **inconnu**. Toute comparaison avec `NULL` donne « inconnu » :

```sql
NULL IN ('OPEN', 'CLOSED')   -- inconnu
NULL = 'OPEN'                -- inconnu
NULL IS NULL                 -- vrai
```

Et une contrainte `CHECK` **refuse uniquement ce qui est faux** : « inconnu » passe.

La contrainte « une non-conformité a un statut de suivi » s'écrivait :

```python
Q(finding_type__in=NC_TYPES) & Q(nc_status__in=NcStatus.values)
```

Sous Oracle, un statut vide devient `NULL`, le test donne « inconnu », la ligne est
acceptée. Correction, avec une condition qui ne peut pas être inconnue :

```python
Q(finding_type__in=NC_TYPES) & Q(nc_status__isnull=False) & Q(nc_status__in=NcStatus.values)
```

Les autres contraintes du projet comparent au texte vide (`~Q(champ="")`). Django les
traduit sous Oracle par `IS NULL`, qui ne vaut jamais « inconnu » : elles étaient déjà
sûres.

### Unicité conditionnelle sans `WHERE`

allauth exige par exemple « une seule adresse **principale** par utilisateur », écrit
`UNIQUE (user_id) WHERE primary`. Oracle n'a pas cette syntaxe, mais il **n'indexe pas
une ligne dont toute la clé vaut NULL**. Un index sur une expression qui vaut NULL hors de
la condition produit le même effet :

```sql
CREATE UNIQUE INDEX grc_unique_primary_email ON "ACCOUNT_EMAILADDRESS" (
    CASE WHEN "PRIMARY" = 1 THEN "USER_ID" END
)
```

Les adresses non principales donnent NULL : elles ne sont pas indexées, donc pas soumises
à l'unicité.

---

## 6. Ce qu'Oracle ne protège pas encore

Sous Oracle, `TRUNCATE` (vider une table d'un coup) est une commande de structure : elle
ne déclenche pas les déclencheurs « ajout seul ». Le **propriétaire** des tables pourrait
donc vider le journal d'audit. Ce risque est noté RR15 au modèle de menace.

La parade relève du déploiement (V3) : l'application doit se connecter avec un compte
qui **n'est pas** propriétaire des tables et n'a que les droits de lire et d'écrire des
lignes. En attendant, la troncature reste détectable grâce à l'ancre du journal (guide 02).

Le code PostgreSQL est conservé, mais il n'a jamais été exécuté : il reste « non
vérifié » dans la documentation.

---

## 7. Exercices

1. Dans SQL Developer, connecté en `GRC_APP`, exécutez
   `UPDATE audit_log_auditevent SET target_repr = 'x';`. Quel message obtenez-vous ?
   Dans quelle migration est-il écrit ?
2. Toujours en `GRC_APP` : `SELECT trigger_name, status FROM user_triggers;`. Combien de
   déclencheurs ? À quoi sert chacun ?
3. Que renvoie `SELECT CASE WHEN '' IS NULL THEN 'vide = NULL' END FROM dual;` sous
   Oracle ? Et sous SQLite (`SELECT '' IS NULL;`) ?
4. Dans `apps/audits/models.py`, retirez `Q(nc_status__isnull=False)`, puis lancez
   `pytest --ds=config.settings.test_oracle apps/audits -k nc_sans_statut`. Le test passe-t-il ?
   Et sous SQLite ? Expliquez la différence (pensez à remettre la ligne ensuite).

---

## 8. Questions d'entretien

- **L'ORM rend-il le code indépendant de la base ?** En grande partie, mais pas
  totalement : SQL brut, verrous, agrégats sur longs textes, `NULL` et contraintes
  conditionnelles diffèrent. Seule une exécution des tests sur la vraie base le prouve.
- **Pourquoi une contrainte CHECK laisse-t-elle passer `NULL` ?** Parce qu'elle ne refuse
  que le résultat « faux » ; une comparaison avec `NULL` donne « inconnu ».
- **Pourquoi deux comptes Oracle ?** Moindre privilège : les tests ont besoin de créer
  des utilisateurs, l'application non.
- **Qu'est-ce qu'un DDL, et pourquoi est-ce important sous Oracle ?** Une commande qui
  modifie la structure (`CREATE`, `DROP`, `TRUNCATE`). Oracle valide implicitement la
  transaction en cours : elle ne peut pas être annulée.
