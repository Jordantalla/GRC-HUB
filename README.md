# Plateforme GRC-HUB

Application web de **gestion des risques et de la conformité** en cybersécurité :
analyse de risques **EBIOS Risk Manager** et **MEHARI**, plans de traitement, conformité
**ISO/IEC 27001 / 27002**, **NIS2**, cadre **ISO 31000 / ISO/IEC 27005**.

> Projet de portfolio Master 2 Management de la cybersécurité.
> Toutes les données de démonstration sont **fictives**.

## État d'avancement

| Étape | Contenu | État |
|-------|---------|------|
| 0 | Cadrage : exigences, architecture, modèle de menace | ✅ Fait |
| 1 | Squelette Django sécurisé : comptes, double authentification, organisations, rôles | ✅ Fait |
| 2a | Journal d'audit infalsifiable (ajout seul, chaînage HMAC) | ✅ Fait |
| 2b | Système de design (CSS à jetons) + htmx (mises à jour sans rechargement) | ✅ Fait |
| 3a | Noyau commun : études de risques, échelles de cotation, matrice, validation et versions | ✅ Fait |
| 3b | EBIOS RM — atelier 1 : missions, valeurs métier, biens supports, événements redoutés, socle de sécurité | ✅ Fait |
| 3c | EBIOS RM — ateliers 2 et 3 : sources de risque, parties prenantes, cartographie de menace, scénarios stratégiques | ✅ Fait |
| 3d | EBIOS RM — ateliers 4 et 5 : scénarios opérationnels, registre des risques, traitement et évaluation résiduelle | ✅ Fait |
| 4a | Plan de traitement : mesures de sécurité reliées aux risques, responsables, échéances, avancement, « Mes actions », retards signalés | ✅ Fait |
| 4b | Acceptation formelle des risques résiduels par le RSSI : date de revue, commentaire au-dessus du seuil, historique en ajout seul | ✅ Fait |
| 5a | Conformité : référentiels ISO/IEC 27001:2022 (annexe A) et NIS2 (art. 21 §2) chargés à l'installation, évaluations, taux par référentiel et par thème, mesures associées, création d'une mesure en un clic | ✅ Fait |
| 5b | Déclaration d'applicabilité (SoA) : applicabilité, justification, mise en œuvre ; validation par le RSSI en versions figées (ajout seul, empreinte SHA-256) | ✅ Fait |
| 6 | Tableau de bord : matrices des risques initiaux et résiduels côte à côte, répartition par niveau, plan de traitement (statuts, retards), taux de conformité et SoA ; valeurs en texte pour chaque graphique | ✅ Fait |
| 7 | Jeu de démonstration : organisation fictive complète (étude EBIOS RM validée, plan de traitement, acceptation, ISO 27001 avec SoA validée, NIS2 en cours) et un compte par rôle, identifiants générés localement | ✅ Fait |
| Recette V1 | Vérification de chaque exigence ([`docs/RECETTE_V1.md`](docs/RECETTE_V1.md)) ; correctifs : socle de sécurité relié aux évaluations de conformité (EF-20 CA3), tableaux défilants accessibles au clavier | ✅ Fait (2 écarts en attente de décision) |
| 8a | V2 — module d'audit : rôle Auditeur (double authentification obligatoire), campagnes d'audit (planifiée, en cours, clôturée et figée), constats numérotés (non-conformités majeures et mineures, observations, pistes de progrès, conformités) reliés aux exigences de l'évaluation auditée | ✅ Fait |
| 8b | Pièces justificatives d'audit : dépôt contrôlé (type réel du fichier, 10 Mo), stockage privé sous nom aléatoire avec empreinte SHA-256, téléchargement autorisé, vérifié et tracé, retrait sans effacement | ✅ Fait |
| 8c | Suivi des non-conformités : cause et actions correctives (mesures du plan de traitement, création en un clic) par le RSSI ou le risk manager, clôture par l'auditeur après vérification de l'efficacité, suivi après clôture de la campagne, non-conformités ouvertes au tableau de bord | ✅ Fait |
| Recette V2 | Vérification du module d'audit ([`docs/RECETTE_V2.md`](docs/RECETTE_V2.md)) ; correctifs : preuves de test manquantes (rôle Auditeur, traçabilité), message de double authentification adapté au rôle, aide sur le suivi des non-conformités | ✅ Fait (décision R3 prise à l'étape 10) |
| 9 | Base de données Oracle (XE 21c) : comptes à privilèges séparés, déclencheurs « ajout seul » et unicités d'allauth portés sous Oracle, verrous et agrégats compatibles ; toute la suite de tests passe sur SQLite et sur Oracle | ✅ Fait |
| 10 | Clauses 4 à 10 de l'ISO/IEC 27001 (système de management) : 30 exigences obligatoires évaluées avec l'annexe A, jamais « non applicables », hors SoA ; taux séparés « système de management » et « annexe A » ; l'auditeur consulte le journal d'audit (décision R3) | ✅ Fait |
| 11 | Correspondances NIS2 ↔ ISO/IEC 27001 : 45 liens indicatifs, comparaison d'une évaluation NIS2 avec une évaluation ISO 27001, statut suggéré par exigence, reprise en un clic des seules exigences non évaluées (tracée), correspondances visibles dans le catalogue | ✅ Fait |
| 12 | MEHARI : méthode choisie à la création de l'étude ; scénarios cotés par exposition naturelle et impact intrinsèque, réduits par les mesures de dissuasion, prévention, confinement, palliation et récupération ; registre commun tenu à jour à chaque enregistrement ; étude de démonstration (sans contenu de la base CLUSIF) | ✅ Fait |
| 13 | Livrables (V3) : export PDF et Word du registre des risques et des versions validées de la SoA (empreinte vérifiée), réservé aux rôles autorisés, tracé au journal d'audit | ✅ Fait |
| 14 | Livrables (V3, suite) : rapport de campagne d'audit (permission dédiée, ouverte à l'auditeur ; preuves listées selon les droits) et plan de traitement des risques, en PDF et en Word | ✅ Fait |
| 15 | Pilotage (V3) : revue périodique des études de référence (ISO/IEC 27001 §8.2, ISO/IEC 27005 §10) : compte rendu en ajout seul avec instantané du registre, échéance et état (à jour, à prévoir, en retard), acceptations à réexaminer, échéancier au tableau de bord | ✅ Fait |
| 16 | Indicateurs de pilotage (V3, ISO/IEC 27001 §9.1) : dix indicateurs (risques, traitement, conformité, audits, revues) avec leur formule, relevé mensuel figé (bouton ou commande `capture_indicators`), évolution qualifiée depuis le dernier relevé | ✅ Fait |
| 17 | Interface en anglais (V3) : textes marqués pour la traduction (17b), catalogue anglais complet et compilé, pluriels et nombres selon la langue, sélecteur de langue et préférence enregistrée dans le compte ; livrables PDF et Word dans la langue de la personne qui les exporte (17d) ; journal d'audit et preuves conservés en français (langue de référence) | ✅ Fait |
| Recette V3 | Vérification des livrables, du pilotage et de la traduction ([`docs/RECETTE_V3.md`](docs/RECETTE_V3.md)) ; correctifs : pluriels des livrables, phrase découpée dans l'historique des revues, journal d'audit sans mélange de langues, test de l'historique des indicateurs | ✅ Fait (choix EF-90 et EF-91 confirmés) |
| 18a | Refonte de l'interface : système de design (jetons, thème clair et sombre mémorisé), menu latéral groupé par domaine selon le rôle, menu du compte, barre du haut, menu mobile accessible, icônes SVG internes ; aucune page métier modifiée | ✅ Fait |
| 18b | Tableau de bord orienté action : chiffres clés avec tendance et évolution (repris des indicateurs), « À traiter » trié par urgence, échéances à 90 jours, activité récente pour le RSSI et l'auditeur ; détail par domaine conservé en cartes | ✅ Fait |
| 18c | Recherche globale et palette Ctrl K : pages, études, risques, mesures, évaluations et audits (par intitulé ou référence `R3`, `M8`, `C1`), calculée côté serveur selon les droits du rôle, utilisable au clavier et sans JavaScript | ✅ Fait |
| 19a | Assistant méthodologique, niveau 1 (V4) : activation au choix de chaque personne depuis le menu du compte (désactivé par défaut), contrôles de cohérence des ateliers 1 et 2 d'EBIOS RM (impacts manquants, biens supports orphelins, couples mal justifiés…) avec « Pourquoi ? » et lien de correction ; ne bloque rien | ✅ Fait |
| 19b | Assistant, suite du niveau 1 : contrôles des ateliers 3 à 5 (parties prenantes en zone de danger, chemins d'attaque, vraisemblances, registre, stratégies, risques résiduels), des scénarios MEHARI, des mesures (retard, responsable parti) et de la déclaration d'applicabilité ; page « Contrôle de l'étude » ; rappel avant validation | ✅ Fait |
| 19c | Assistant, niveau 2 (début) : second interrupteur « Suggestions » dans le menu du compte, page « Contexte de l'étude » (secteur, types de SI, données sensibles, exposition à Internet, statut NIS2 repris de l'organisation), copié dans une nouvelle version ; catalogue de suggestions rédigé par le projet (5 secteurs, 6 types de SI, références ISO/IEC 27001 et NIS2), en français et en anglais | ✅ Fait |
| 19d | Suggestions proposées dans les ateliers et le plan de traitement (formulaire prérempli), masquage | À venir |
| … | Voir [`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md) §4 et §9 | |

## Documentation

| Document | Contenu |
|----------|---------|
| [`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md) | Exigences, rôles, critères d'acceptation |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Choix techniques, modèle de données |
| [`docs/DESIGN_SYSTEM.md`](docs/DESIGN_SYSTEM.md) | Direction visuelle « Registre », jetons et règles d'interface |
| [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md) | Analyse STRIDE de l'application |
| [`docs/RECETTE_V1.md`](docs/RECETTE_V1.md) | Recette de la V1 : traçabilité des exigences, écarts |
| [`docs/RECETTE_V2.md`](docs/RECETTE_V2.md) | Recette de la V2 (module d'audit) |
| [`docs/RECETTE_V3.md`](docs/RECETTE_V3.md) | Recette de la V3 (livrables, pilotage, traduction) |
| [`docs/apprentissage/`](docs/apprentissage/) | Guides pédagogiques, étape par étape |

## Installation (Windows, PowerShell)

Prérequis : **Python 3.12 ou plus récent** et **Git**. Docker n'est pas nécessaire.

```powershell
# 1. Créer et activer l'environnement virtuel
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Installer les dépendances (développement)
python -m pip install -r requirements-dev.txt

# 3. Créer le fichier de configuration local
Copy-Item .env.example .env
```

Générez ensuite les trois clés secrètes et collez-les dans `.env` à la place de `a-generer` :

```powershell
# SECRET_KEY
python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"
# MFA_ENCRYPTION_KEY
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# AUDIT_LOG_HMAC_KEY
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

```powershell
# 4. Créer la base de données
python manage.py migrate

# 5. Créer votre compte administrateur (le mot de passe est demandé au clavier)
python manage.py create_account --email vous@exemple.fr --full-name "Votre Nom" --staff

# 6. Lancer le serveur
python manage.py runserver
```

Ouvrez <http://127.0.0.1:8000>. Pour créer une organisation, passez par l'administration
(<http://127.0.0.1:8000/admin-plateforme/>) et ajoutez au moins un RSSI dans le tableau
« Adhésions ».

### Jeu de démonstration (développement uniquement)

```powershell
python manage.py load_demo
```

Crée la « Clinique des Tilleuls », organisation **fictive** (entité importante au sens de
NIS2), avec une étude EBIOS RM validée, un plan de traitement, une acceptation de risque,
une évaluation ISO 27001 (SoA validée) et une évaluation NIS2 en cours. Un compte est créé
par rôle (domaine réservé `demo-grc.test`).

- Les mots de passe sont générés au hasard et **ajoutés** au fichier
  `demo_credentials.txt` (ignoré par git), jamais affichés. Option `--output` : un chemin
  **hors** du projet.
- Le compte RSSI doit activer la double authentification à sa première connexion.
- La commande refuse de s'exécuter hors développement (`DEBUG=False`) et si le jeu existe
  déjà.

### Base Oracle (facultatif en développement)

SQLite suffit pour développer. Pour utiliser Oracle (19c ou plus récent, par exemple
Oracle XE 21c), le guide [`19-oracle.md`](docs/apprentissage/19-oracle.md) détaille chaque étape :

1. Dans `.env`, renseignez `ORACLE_DATABASE_URL` et `TEST_DATABASE_URL` (modèles dans
   `.env.example`) avec des mots de passe générés.
2. Dans SQL Developer, connecté en SYSTEM, exécutez
   [`scripts/oracle/comptes_developpement.sql`](scripts/oracle/comptes_developpement.sql) (F5) :
   il crée `GRC_APP` (l'application) et `GRC_TEST_ADMIN` (les tests seulement).
3. Pour que l'application utilise Oracle, copiez la valeur de `ORACLE_DATABASE_URL` dans
   `DATABASE_URL`, puis `python manage.py migrate` et `python manage.py load_referentials`.

## Tests et contrôles qualité

```powershell
python -m pytest                 # tests automatisés (SQLite en mémoire)
python -m pytest --ds=config.settings.test_oracle   # mêmes tests sur Oracle (voir ci-dessus)
ruff check .                     # qualité du code
ruff format --check .            # mise en forme
bandit -c pyproject.toml -r apps config   # analyse de sécurité du code
pip-audit -r requirements.txt    # vulnérabilités connues des dépendances
python manage.py verify_audit_log # intégrité du journal d'audit
```

### Traductions

Le catalogue anglais compilé (`locale/en/LC_MESSAGES/django.mo`) est versionné :
l'interface fonctionne en anglais sans outil supplémentaire. Pour **modifier** les
traductions, installez GNU gettext (`winget install --id mlocati.GetText -e`), puis :

```powershell
python manage.py makemessages -l en --ignore=.venv --ignore=node_modules --ignore=docs --ignore=*/tests/* --ignore=tests/* --no-obsolete --add-location=file
python manage.py compilemessages --ignore=.venv
```

Démarche détaillée : [`docs/apprentissage/27-traduction-interface.md`](docs/apprentissage/27-traduction-interface.md).

## Sécurité — points clés

- Cloisonnement strict entre organisations, refus par défaut, permissions par rôle (une seule matrice).
- Double authentification (TOTP) obligatoire pour les RSSI ; secrets TOTP **chiffrés** en base.
- Mots de passe hachés avec Argon2 ; limitation des tentatives de connexion.
- En-têtes de sécurité (CSP stricte, anti-clickjacking, HSTS en production).
- Journal d'audit en ajout seul (code + déclencheurs SQL), scellé par chaînage HMAC ; aucune action sans trace.
- Bibliothèque JavaScript (htmx) servie localement avec empreinte d'intégrité (SRI), configurée sans exécution de code dynamique.
- Configuration de production qui refuse de démarrer si un secret manque.

Détails : [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md).

## Référentiels et propriété intellectuelle

Les normes ISO sont protégées par le droit d'auteur : l'application n'en contient que les
identifiants et des intitulés reformulés, jamais le texte officiel.
