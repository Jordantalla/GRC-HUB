# Architecture — Plateforme GRC (nom à définir)

> Statut : **brouillon v0.1** — à valider avant implémentation.
> Dernière mise à jour : 2026-12-03.
> Exigences de référence : [`REQUIREMENTS.md`](REQUIREMENTS.md). Sécurité : [`THREAT_MODEL.md`](THREAT_MODEL.md).

## 1. Vue d'ensemble

Application web **monolithique modulaire** Django, rendue côté serveur.

```mermaid
flowchart LR
    U[Navigateur<br/>HTML + CSS + htmx] -- HTTPS --> W[Django<br/>vues + formulaires]
    W --> S[Couche services<br/>règles métier, calculs]
    S --> M[Modèles Django / ORM]
    M --> DB[(SQLite en dev<br/>Oracle en prod)]
    W --> F[(Stockage des fichiers<br/>hors racine web)]
    W --> L[(Journal d'audit)]
```

Un seul déployable, découpé en applications Django à responsabilité unique. Pas de
microservices ni d'API séparée : le besoin ne le justifie pas (YAGNI).

## 2. Choix techniques

Les versions exactes seront **vérifiées à l'installation** (compatibilité avec Python 3.15 à
confirmer ; repli sur Python 3.13/3.14 dans un environnement virtuel si nécessaire) puis
épinglées.

| Domaine | Choix | Justification | Alternatives écartées |
|---------|-------|---------------|-----------------------|
| Langage / framework | Python + Django (dernière version stable) | Choix de l'auteur ; ORM, migrations, authentification, CSRF, admin intégrés ; écosystème mature. | Flask/FastAPI : trop de briques de sécurité à assembler soi-même. |
| Interface | Gabarits Django + **htmx** (Alpine.js écarté, voir §12 étape 2b) | Interactivité (assistants, formulaires dynamiques) sans application JavaScript séparée ; surface d'attaque réduite ; protections natives de Django conservées. | React/Vue + API : double base de code, gestion des jetons, complexité injustifiée pour une application de gestion. |
| Style | **CSS à jetons écrite à la main** (`static/css/app.css`) — Tailwind écarté, voir §12 étape 2b | Système de design cohérent via variables CSS ; aucune chaîne de compilation. | Tailwind : outil de compilation supplémentaire ; Bootstrap : rendu plus générique. |
| Graphiques | **Chart.js** (servi localement) | Matrice des risques, radar EBIOS, taux de conformité ; léger. | ECharts : plus lourd. |
| Base de données | SQLite (dev) → **Oracle** 19c+ (prod), pilote `oracledb` (mode « thin ») | Démarrage immédiat en SQLite ; Oracle installé sur le poste de l'auteur, donc réellement vérifié (suite de tests complète), et répandu dans les grandes organisations. Voir §12 étape 9. | PostgreSQL : code conservé (déclencheurs) mais jamais exécuté, faute d'installation locale. |
| Authentification | `django-allauth` (comptes locaux + module MFA TOTP et codes de secours) | Bibliothèque maintenue : réinitialisation de mot de passe, limitation des tentatives, MFA. Pas de cryptographie maison. | `django-otp` seul : davantage de code à écrire. |
| Hachage | Argon2 (`argon2-cffi`) | Recommandé par Django et l'OWASP. | PBKDF2 (défaut Django) : acceptable mais moins robuste. |
| Journal d'audit | Journal maison en ajout seul, chaîné par HMAC-SHA256 (module standard `hmac`) | Traçabilité infalsifiable sans dépendance ; voir §12 étape 2a. `django-simple-history` reporté (YAGNI) jusqu'aux objets métier. | `django-auditlog` : pas de chaînage infalsifiable. |
| Configuration | `django-environ` | Secrets et paramètres par variables d'environnement. | — |
| Tests | `pytest`, `pytest-django`, `factory-boy` | Standard de l'écosystème. | `unittest` seul : plus verbeux. |
| Qualité / sécurité | `ruff`, `bandit`, `pip-audit` | Analyse de code, analyse statique de sécurité, vulnérabilités des dépendances. | — |
| Export PDF | `fpdf2` (LGPL-3.0, utilisée sans modification) | Python pur (dépendances : Pillow, fontTools) ; paquets précompilés pour Python 3.15 ; tableaux avec en-têtes répétés. Voir §12 étape 13. | WeasyPrint : exige les bibliothèques GTK/Pango sous Windows ; ReportLab : API plus lourde. |
| Export Word | `python-docx` (MIT) | Référence pour produire des .docx modifiables (dépendance : lxml). | Gabarit .docx + publipostage : plus fragile. |

Chaque dépendance ajoutée devra être justifiée ici.

## 3. Structure du dépôt

```
D:\Projet\
├── docs/                     # REQUIREMENTS, ARCHITECTURE, THREAT_MODEL, ADR
├── config/                   # projet Django : settings/{base,dev,prod,test,test_oracle}.py, urls, wsgi/asgi
├── apps/
│   ├── accounts/             # utilisateurs, MFA, profils
│   ├── organizations/        # organisations, adhésions, rôles, permissions
│   ├── risk_core/            # études, échelles, matrice, registre des risques
│   ├── ebios/                # ateliers 1 à 5
│   ├── treatment/            # mesures, plan de traitement, risques résiduels, acceptations
│   ├── compliance/           # référentiels, exigences, évaluations, SoA
│   ├── dashboard/            # indicateurs et graphiques
│   ├── mehari/               # scénarios MEHARI (exposition, impact, mesures)
│   ├── exports/              # livrables PDF et Word (registre, SoA, rapport d'audit, plan)
│   ├── reviews/              # revues périodiques des études (pilotage ISO 31000 / 27005)
│   ├── indicators/           # indicateurs de pilotage et relevés mensuels (ISO/IEC 27001 §9.1)
│   ├── demo/                 # jeu de démonstration fictif (commande load_demo)
│   ├── audit_log/            # journal d'événements de sécurité
│   ├── audits/               # campagnes d'audit, constats, preuves, non-conformités
│   └── locking.py            # verrouillage d'une ligne compatible avec tous les moteurs
├── referentials/             # référentiels versionnés (JSON, intitulés reformulés)
├── templates/                # gabarits partagés et composants
├── static/                   # CSS à jetons, JS (htmx, puis Chart.js) servis localement
├── tests/                    # tests transverses (parcours, autorisations, portabilité)
├── scripts/oracle/           # création des comptes Oracle de développement (SQL)
├── .env.example
├── pyproject.toml            # dépendances, configuration ruff/pytest
└── README.md
```

Le module `mehari/` est ajouté à l'étape 12.

## 4. Organisation du code dans chaque application

| Couche | Fichier(s) | Responsabilité |
|--------|-----------|----------------|
| Modèles | `models.py` | Structure des données et contraintes d'intégrité. Pas de logique métier complexe. |
| Services | `services.py` | Règles métier et calculs (fonctions pures autant que possible, testables sans HTTP). |
| Sélecteurs | `selectors.py` | Requêtes de lecture **toujours filtrées par organisation**. |
| Formulaires | `forms.py` | Validation des entrées. |
| Vues | `views.py` | Orchestration HTTP : autorisation → formulaire → service → réponse. Fines. |
| Gabarits | `templates/<app>/` | Présentation uniquement. |

## 5. Modèle de données (V1)

Toutes les entités métier héritent d'un modèle abstrait `OrganizationScopedModel` (`apps/organizations/models.py`) :
`organization` (FK, obligatoire), `created_at`, `created_by`, `updated_at`, `updated_by`,
`is_archived`. Les identifiants exposés dans les URL sont des **UUID** (pas d'identifiants
séquentiels devinables — défense en profondeur, l'autorisation restant la vraie protection).

### 5.1 Organisations et accès

```mermaid
erDiagram
    USER ||--o{ MEMBERSHIP : "possède"
    ORGANIZATION ||--o{ MEMBERSHIP : "regroupe"
    MEMBERSHIP {
        uuid id
        enum role "RSSI | RISK_MANAGER | CONTRIBUTOR | READER"
        bool is_active
    }
    ORGANIZATION {
        uuid id
        string name
        enum nis2_category "ESSENTIAL | IMPORTANT | NONE"
        string sector
    }
```

Contrainte : unicité `(user, organization)` sur `MEMBERSHIP`.

### 5.2 Noyau commun et EBIOS RM

```mermaid
erDiagram
    RISK_STUDY ||--|| RATING_SCALE_SET : "utilise"
    RISK_STUDY ||--o{ MISSION : "atelier 1"
    MISSION ||--o{ BUSINESS_VALUE : "contribue à"
    RISK_STUDY ||--o{ BUSINESS_VALUE : "atelier 1"
    RISK_STUDY ||--o{ SECURITY_BASELINE_ITEM : "atelier 1 (socle)"
    RISK_STUDY ||--o{ SUPPORTING_ASSET : "atelier 1"
    BUSINESS_VALUE }o--o{ SUPPORTING_ASSET : "reposent sur"
    BUSINESS_VALUE ||--o{ FEARED_EVENT : "atelier 1"
    RISK_STUDY ||--o{ RISK_ORIGIN_PAIR : "atelier 2 (SR/OV)"
    RISK_STUDY ||--o{ STAKEHOLDER : "atelier 3"
    RISK_ORIGIN_PAIR ||--o{ STRATEGIC_SCENARIO : "atelier 3"
    STRATEGIC_SCENARIO }o--|| FEARED_EVENT : "atteint"
    STRATEGIC_SCENARIO }o--o{ STAKEHOLDER : "passe par"
    STRATEGIC_SCENARIO ||--o{ OPERATIONAL_SCENARIO : "atelier 4"
    OPERATIONAL_SCENARIO }o--o{ SUPPORTING_ASSET : "vise"
    STRATEGIC_SCENARIO ||--|| RISK : "atelier 5"
    RISK_STUDY ||--o{ RISK : "registre"
```

| Entité | Champs principaux |
|--------|-------------------|
| `RiskStudy` | nom, périmètre, méthode (`EBIOS_RM` ou `MEHARI`, fixée à la création), statut, version, version précédente (chaîne linéaire), validée par / le ; archivage hérité |
| `RatingScaleSet` | une par étude : niveaux de gravité et de vraisemblance (libellés, descriptions), matrice de risque 4×4 (JSON validé), seuil d'acceptation |
| `Mission` | intitulé, description |
| `BusinessValue` | nom, nature (processus / information), description, responsable, mission (optionnelle) |
| `SupportingAsset` | nom, type (matériel, logiciel, réseau, personne, site, prestataire), responsable |
| `FearedEvent` | valeur métier, critère de sécurité (DICT), description, catégories d'impacts, description des impacts, gravité (G1-G4 de l'étude) |
| `SecurityBaselineItem` | référentiel, type (norme, réglementation, règle interne), état d'application, écarts |
| `RiskOriginPair` | source de risque, catégorie, objectif visé, motivation, ressources, activité (1–4), retenu, justification (obligatoire si retenu) ; pertinence **calculée** |
| `Stakeholder` | nom, catégorie, rôle, dépendance, pénétration, maturité cyber, confiance (1–4), mesures sur l'écosystème, cotation résiduelle (4 valeurs, tout ou rien) ; niveau de menace **calculé** à l'affichage |
| `ThreatThresholds` | une par étude (facultative) : seuils des zones de danger et de contrôle ; valeurs par défaut 2,5 et 1 |
| `StrategicScenario` | intitulé, couple SR/OV **retenu**, événement redouté, chemin d'attaque, parties prenantes empruntées ; gravité **dérivée** (RM-3) |
| `OperationalScenario` | intitulé, scénario stratégique, mode opératoire, biens supports visés, vraisemblance (V1-V4), justification (obligatoire) |
| `Risk` | étude, numéro (R1, R2… stable entre versions), intitulé, gravité, vraisemblance calculée (RM-4), vraisemblance retenue + justification, vraisemblance et niveau **stockés** (recalculés), propriétaire, stratégie de traitement + justification, gravité / vraisemblance / niveau résiduels + justification. Le lien vers la méthode est porté par la méthode : `StrategicScenario.risk` ou `mehari.Scenario.risk` (un pour un) |
| `mehari.Scenario` | étude MEHARI, intitulé (unique dans l'étude), actif, critère (D, I, C), description, exposition naturelle et impact intrinsèque (1–4), efficacité des mesures de dissuasion, prévention, confinement, palliation, récupération (1–4 ou vide), mesures en place, risque (un pour un) ; potentialité et impact **calculés** |

Le modèle `Risk` est **indépendant de la méthode** : EBIOS RM et MEHARI (étape 12) alimentent
le même registre, chacun par un lien un pour un porté par son propre objet, ce qui permet un
tableau de bord et un plan de traitement communs.

### 5.3 Traitement

| Entité | Champs principaux |
|--------|-------------------|
| `SecurityMeasure` | numéro (M1, M2… par organisation), titre, description, type (gouvernance, protection, défense, résilience), responsable (**adhésion** d'un membre), échéance, coût estimé (facultatif), statut, avancement (0-100), commentaire d'avancement ; M2M vers `Risk` (réalisé, étape 4a) ; reliée aux exigences évaluées via `RequirementAssessment.measures` (étape 5a) ; appartient à l'**organisation**, pas à une étude |
| `RiskAcceptance` | risque, accepté par, date, commentaire, date de revue, **instantané** de l'évaluation acceptée (résiduelle ou initiale, G, V, niveau), seuil et « au-dessus du seuil » — **ajout seul** (code Python + déclencheurs SQL), jamais modifié |

### 5.4 Conformité

```mermaid
erDiagram
    FRAMEWORK ||--o{ REQUIREMENT : "contient"
    REQUIREMENT ||--o{ REQUIREMENT : "parent (thème)"
    REQUIREMENT }o--o{ REQUIREMENT : "correspondance (V2)"
    ASSESSMENT }o--|| FRAMEWORK : "porte sur"
    ASSESSMENT ||--o{ REQUIREMENT_ASSESSMENT : "contient"
    REQUIREMENT_ASSESSMENT }o--|| REQUIREMENT : "évalue"
    REQUIREMENT_ASSESSMENT }o--o{ SECURITY_MEASURE : "couverte par"
    ASSESSMENT ||--o| SOA_VERSION : "produit"
```

| Entité | Champs principaux |
|--------|-------------------|
| `Framework` | code (`ISO27001`, `NIS2`), version (`2022`, `2022/2555`), nom, type de source, licence — **global**, non rattaché à une organisation |
| `Requirement` | référentiel, identifiant (`A.5.15`, `21.2.d`), intitulé reformulé, parent (thème), ordre, évaluable (faux pour un thème), obligatoire (clauses 4 à 10 : jamais « non applicable », hors SoA) ; texte utilisateur optionnel (à venir, RM-PI-2) |
| `Assessment` | organisation, référentiel (jamais modifié après création), nom (unique dans l'organisation), périmètre, archivage |
| `RequirementAssessment` | évaluation, exigence, statut (non évaluée, conforme, partielle, non conforme, non applicable), commentaire (constat), justification d'applicabilité (**obligatoire** si non applicable, contrainte SQL), mesures associées, modifiée par / le |
| `RequirementMapping` | exigence source, exigence correspondante (référentiels différents) — **global**, indicatif, chargé depuis `referentials/correspondances/` (EF-44) |
| `SoAVersion` | organisation, évaluation, numéro, instantané figé (JSON), empreinte SHA-256, nombres d'applicables / exclues, commentaire, validée par / le — **ajout seul** (code Python + déclencheurs SQL) |

Les référentiels sont chargés depuis `referentials/*.json` à l'installation (migration de
données) puis par une commande **idempotente** (`manage.py load_referentials`), après
validation de la structure. Le texte officiel
saisi par un utilisateur (RM-PI-2) est stocké au niveau de son organisation, jamais dans
`referentials/`.

## 6. Autorisation et cloisonnement

Point le plus critique de l'application (voir `THREAT_MODEL.md`).

1. **Contexte d'organisation** : l'organisation active fait partie de l'URL
   (`/org/<uuid>/...`). Un middleware/mixin résout l'adhésion de l'utilisateur et refuse
   (404) s'il n'est pas membre actif.
2. **Sélecteurs filtrés** : aucune vue n'appelle `Model.objects.get(pk=...)` directement ;
   toutes passent par des sélecteurs qui imposent `organization=request.organization`.
3. **Permissions déclaratives** : chaque vue déclare la permission requise
   (ex. `risk.accept`) ; la correspondance rôle → permissions est définie à un seul endroit,
   d'après la matrice de `REQUIREMENTS.md` §3. Refus par défaut si une vue n'en déclare aucune.
4. **Tests systématiques** : pour chaque vue, un test vérifie qu'un membre d'une autre
   organisation et un rôle insuffisant sont refusés.

## 7. Calculs métier

Les calculs (niveau de risque, niveau de menace, taux de conformité) sont des **fonctions
pures**, sans accès à la base, testées unitairement avec les valeurs limites
(`risk_core/scales.py`, `ebios/threat.py`). Les valeurs dérivées sont recalculées à l'enregistrement et stockées pour le tri et le
filtrage ; une commande de recalcul permet de corriger toute incohérence.

## 8. Interface et système de design

- Gabarit de base : navigation latérale (organisation → études, traitement, conformité, tableau de bord), fil d'Ariane, zone de notifications accessible (`aria-live`).
- Composants réutilisables (gabarits partiels) : bouton, champ de formulaire avec erreur liée, carte, tableau triable, badge de niveau de risque (couleur **et** libellé), modale de confirmation, état vide, stepper d'ateliers.
- Jetons de design (couleurs, typographie, espacements, rayons) définis une seule fois sous forme de variables CSS dans `static/css/app.css` ; palette de niveaux de risque à vérifier pour le contraste AA.
- htmx : soumission partielle des formulaires, mises à jour en place. Le jeton CSRF voyage dans le formulaire lui-même (`{% csrf_token %}`), comme sans JavaScript. Amélioration progressive : chaque formulaire htmx garde `action` et `method` et fonctionne sans JavaScript.
- Étape 18a : refonte de la structure (menu latéral groupé par domaine, barre du haut, menu du compte) et thème clair/sombre ; détails au §12, guide `docs/apprentissage/29-systeme-de-design.md`.

## 9. Configuration et environnements

| Environnement | Paramètres |
|---------------|------------|
| `dev` | `DEBUG=True`, SQLite, e-mails affichés en console |
| `test` | base en mémoire, hachage rapide pour accélérer les tests |
| `test_oracle` | comme `test`, mais sur Oracle : `pytest --ds=config.settings.test_oracle` (compte `TEST_DATABASE_URL`, base de test créée puis supprimée) |
| `prod` | `DEBUG=False`, Oracle, HTTPS obligatoire, cookies `Secure`/`HttpOnly`/`SameSite`, HSTS, `ALLOWED_HOSTS` explicite |

Le démarrage en `prod` échoue si un paramètre de sécurité obligatoire manque
(`SECRET_KEY`, `ALLOWED_HOSTS`, etc.) — défaillance sûre.

## 10. Stratégie de test

| Niveau | Cible |
|--------|-------|
| Unitaire | Fonctions de calcul, validations de formulaires, règles métier (RM-1 à RM-8). |
| Intégration | Vues : autorisations (accès refusé inter-organisation, rôle insuffisant), parcours de création. |
| Parcours | Étude EBIOS RM complète sur le jeu de démonstration, génération de la SoA. |
| Sécurité | `bandit`, `pip-audit`, `manage.py check --deploy` en configuration `prod`. |
| Portabilité | Suite complète exécutée sur SQLite **et** sur Oracle (`--ds=config.settings.test_oracle`) avant chaque livraison touchant aux modèles ou aux requêtes. |
| Accessibilité | Vérification manuelle clavier + outil automatisé (axe) sur les écrans principaux. |

## 11. Décisions d'architecture (ADR)

| N° | Décision | Statut |
|----|----------|--------|
| ADR-001 | Monolithe modulaire Django rendu côté serveur (htmx) plutôt que SPA + API | Appliquée |
| ADR-002 | Registre des risques commun indépendant de la méthode (EBIOS RM / MEHARI) | Appliquée (étape 12) |
| ADR-003 | Cloisonnement par organisation dans l'URL + sélecteurs filtrés, refus par défaut | Proposée |
| ADR-004 | Référentiels ISO limités aux identifiants et intitulés reformulés | Proposée |
| ADR-005 | Identifiants UUID exposés dans les URL | Proposée |

Chaque ADR sera détaillée dans `docs/adr/` au moment de sa validation.

## 12. Décisions et écarts constatés à l'implémentation

### Étape 1 — squelette (2026-12-03)

| Sujet | Décision | Raison |
|-------|----------|--------|
| Versions | Python 3.15.2, Django 6.1.4, django-allauth 65.23.0 | Django 6.1 déclare officiellement Python 3.15. |
| Environnement | Pas de Docker | Contrainte du poste de développement (hyperviseur indisponible). Exécution via environnement virtuel. |
| Secrets MFA | Adaptateur `EncryptedMFAAdapter` (Fernet) | allauth stocke par défaut les secrets TOTP en clair ; vol de la base = contournement du MFA. |
| Connexion admin | `secure_admin_login` d'allauth | La page de connexion native de l'admin ignore le MFA. |
| `LoginRequiredMiddleware` de Django | Non utilisé | La vue de saisie du code MFA d'allauth n'est pas marquée `login_not_required` : le middleware casserait la connexion. Le refus par défaut est assuré par `OrganizationAccessMixin`. |
| CSP | CSP native de Django 6 (`SECURE_CSP`, nonce) | Pas de dépendance supplémentaire. `img-src data:` requis pour le QR code TOTP. |
| E-mails | Paramètre `MAILERS` (Django 6.1) | `EMAIL_BACKEND` est déprécié. |
| Styles | Feuille CSS à jetons écrite à la main | Tailwind, HTMX et Alpine.js (téléchargement de fichiers) reportés à l'étape « système de design ». |
| Création des comptes | Commande `create_account` + administration | Pas d'inscription libre ; `createsuperuser` ne déclare pas l'adresse auprès d'allauth. |
| Ajout d'un membre | Compte existant uniquement | Le flux d'invitation par e-mail est reporté. Le message « aucun compte » révèle l'existence d'un compte à un RSSI authentifié : risque faible, accepté temporairement. |
| Journal d'audit | Reporté à l'étape 2 | Périmètre de l'étape 1 limité au socle. |
| Règle « dernier RSSI » | Appliquée dans les services, pas dans l'administration | L'administration est réservée à l'administrateur de plateforme. |

### Étape 2a — journal d'audit (2026-12-03)

| Sujet | Décision | Raison |
|-------|----------|--------|
| Stockage | Table `AuditEvent` unique, ajout seul | Simplicité ; une seule source de vérité pour la traçabilité. |
| Immuabilité | Modèle + QuerySet + déclencheurs SQL (SQLite, Oracle et PostgreSQL) | Défense en profondeur ; vérifiés sur SQLite et Oracle (étape 9), pas sur PostgreSQL. |
| Intégrité | Chaînage HMAC-SHA256, clé `AUDIT_LOG_HMAC_KEY` hors base | Un simple hachage serait recalculable par un attaquant ayant accès à la base. |
| Concurrence | `select_for_update()` sur le dernier maillon + `sequence` unique | Empêche deux événements de s'accrocher au même maillon. *(Étape 9 : verrou posé par la clé, avec reprise si un maillon a été ajouté pendant l'attente.)* |
| Transaction | Écriture dans la transaction de l'action métier | *Fail closed* : pas d'action sans trace. |
| Contexte HTTP | Middleware + `contextvars` ; IP issue de `REMOTE_ADDR` | Les services n'ont pas besoin de `request` ; `X-Forwarded-For` est falsifiable. |
| Suppression des comptes | `on_delete=PROTECT` depuis le journal | Supprimer l'auteur d'une action effacerait la preuve ; on désactive. |
| Affichage | Page RSSI par organisation (permission `audit.view`) sans IP ; administration en lecture seule | Minimisation des données personnelles. |
| Troncature | Ancre externe + `verify_audit_log --min-sequence` | Limite intrinsèque de tout chaînage. |

### Étape 2b — système de design et htmx (2026-12-03)

| Sujet | Décision | Raison |
|-------|----------|--------|
| Tailwind CSS | Écarté | La feuille à jetons existante couvre le besoin ; Tailwind ajouterait un exécutable de compilation et une étape de build (KISS, YAGNI). |
| Alpine.js | Écarté | Sa version standard évalue des expressions écrites dans les attributs HTML, ce qui exige `'unsafe-eval'` dans la CSP. La version « CSP » est plus limitée ; aucun besoin actuel ne le justifie. |
| htmx | 2.0.11, fichier local + empreinte SRI (sha384) | Pas de CDN (confidentialité, disponibilité, chaîne d'approvisionnement). Empreinte vérifiée contre jsDelivr et unpkg ; un test compare l'empreinte déclarée au fichier. |
| Configuration htmx | `allowEval=false`, `allowScriptTags=false`, `includeIndicatorStyles=false`, `historyCacheSize=0`, `refreshOnHistoryMiss=true`, `selfRequestsOnly=true` | Compatibilité avec la CSP stricte ; aucune copie de page sensible dans le `localStorage` ; aucune requête vers un autre domaine. |
| Réponses partielles | Détection de l'en-tête `HX-Request` ; même gabarit de ligne pour la page complète et le fragment ; message par *swap out-of-band* | Un seul gabarit (DRY) ; sans JavaScript, redirection classique. L'en-tête ne sert qu'au choix du format de réponse, jamais à l'autorisation. |
| Accessibilité | `static/js/app.js` replace le focus clavier dans la ligne mise à jour ; zone `#messages` en `aria-live="polite"` | Après un remplacement de contenu, le focus serait perdu (WCAG 2.4.3). |
| Premier usage | Changement de rôle d'un membre | Écran existant à faible risque, idéal pour poser le modèle avant les écrans métier. |

### Étape 3a — noyau commun : études et échelles (2026-12-03)

| Sujet | Décision | Raison |
|-------|----------|--------|
| Découpage de l'étape 3 | 3a noyau commun ; 3b atelier 1 ; 3c ateliers 2-3 ; 3d ateliers 4-5 + registre | Incréments livrables, testés et vérifiés un par un. |
| Modèle de base | `OrganizationScopedModel` abstrait (UUID, organisation, créé/modifié par, archivage) | Impose le rattachement à une organisation et la traçabilité à toute donnée métier. |
| Nombre de niveaux | Fixé à 4 (G1-G4, V1-V4) ; libellés, descriptions, matrice et seuil modifiables | Un nombre variable obligerait à recoter les données existantes (YAGNI). |
| Stockage des échelles | JSON dans `RatingScaleSet`, toujours validé par `scales.py` (fonctions pures) | Copie simple lors d'une nouvelle version ; structure contrôlée par le code, jamais saisie brute. |
| Cohérence de la matrice | Monotonie imposée (gravité ou vraisemblance plus forte ⇒ niveau jamais inférieur) | Évite des résultats absurdes ; message d'erreur indiquant la case fautive. |
| Niveaux de risque | 4 niveaux fixes : faible, modéré, élevé, critique (libellé + couleur) | Base commune du registre, du tableau de bord et du seuil d'acceptation. |
| Cycle de vie | Brouillon → En cours → Validée (figée, RSSI uniquement) ; nouvelle version v+1 ; archivage indépendant du statut | RM-8 ; nouvelle permission `study.validate`. |
| Versions | `previous_version` en `OneToOneField` | Chaîne linéaire garantie par la base (pas deux « v2 »). |
| Gel des études | Vérifié dans les services après relecture verrouillée (`select_for_update`) ; contrainte SQL de cohérence de la validation | Un objet périmé chargé par une vue ne peut pas contourner le gel. Pas de déclencheur SQL : risque résiduel RR10. |
| Unicité du nom | Comparaison `casefold()` en Python | Sous SQLite, `iexact` ignore la casse des seules lettres ASCII (« Étude » ≠ « étude ») : bogue détecté par les tests. |
| Administration Django | Études non enregistrées dans l'administration | L'administrateur de plateforme n'accède pas au contenu métier (I5). |

### Étape 3b — EBIOS RM, atelier 1 (2026-12-03)

| Sujet | Décision | Raison |
|-------|----------|--------|
| Application | `apps/ebios`, dépend du noyau `risk_core` ; le noyau ne l'importe jamais | ADR-002 : MEHARI pourra s'ajouter sans modifier le noyau. |
| Copie des versions | Le noyau expose `register_version_copier()` ; EBIOS y enregistre `copy_workshop1` (dans `apps.py`) | Copie dans la même transaction, liens reconstruits vers les copies ; le noyau reste indépendant. |
| Gestion des 5 types d'éléments | Catalogue `kinds.py` (liste blanche des champs, relations) + services et vues génériques | Un seul code pour créer, modifier, supprimer (DRY) ; type d'URL inconnu → 404. |
| Relations | Toute relation (mission, valeur métier) doit appartenir à la MÊME étude : listes de choix filtrées dans les formulaires ET contrôle dans les services | Empêche de relier un élément d'une autre étude ou organisation (IDOR). |
| Affectation de masse | Formulaires limités à la liste blanche ; services refusant tout autre champ | Impossible d'imposer `organization`, `study` ou l'auteur via la requête. |
| Suppression | Définitive, confirmée, réservée aux rôles d'édition, impossible dans une étude figée, tracée ; refusée si l'élément est encore utilisé (`PROTECT`) | Contenu de travail d'une étude non validée ; cas « suppression définitive réservée et confirmée » d'ENF-SEC-8. |
| Responsables | Texte libre (entité ou fonction) | Minimisation des données personnelles ; ce sont souvent des entités. |
| Gravité | Entier 1-4 contraint en base ; libellés de l'échelle de l'étude affichés | Cohérence avec les échelles de l'étape 3a. |
| Complétude | Liste de contrôle calculée par une fonction pure, non bloquante | EBIOS RM est itératif : on guide sans bloquer. |
| Lien socle ↔ conformité (EF-20 CA3) | Reporté, **puis réalisé à la recette V1** (voir « Recette V1 ») | Le module conformité n'existe pas encore. |

### Étape 3c — EBIOS RM, ateliers 2 et 3 (2026-12-03)

| Sujet | Décision | Raison |
|-------|----------|--------|
| Catalogue | Trois types ajoutés à `kinds.py` (couples SR/OV, parties prenantes, scénarios stratégiques) ; chaque type connaît son atelier (`workshop`) ; unicité généralisée à une combinaison de champs (`unique_fields`) | Mêmes services et vues génériques qu'à l'atelier 1 : les contrôles de sécurité ne sont écrits qu'une fois. |
| Adresses | Pages d'atelier `atelier-1/`, `atelier-2/`, `atelier-3/`, `atelier-3/seuils/` ; pages d'éléments communes `elements/<type>/...` | Le type d'élément détermine l'atelier ; pas de combinaison atelier/type incohérente possible. |
| Règles propres à un type | Table `_RULES` dans `services.py` (couple retenu ⇒ justifié ; couple utilisé ⇒ reste retenu ; scénario ⇒ couple retenu ; cotation résiduelle tout ou rien) | Une règle par type, appelée après les contrôles communs ; le formulaire affiche aussi l'erreur sur le bon champ (confort), le service reste la garantie. |
| Contraintes en base | Cotations 1–4, « retenu ⇒ justifié », « résiduel tout ou rien », seuils ordonnés | Défense en profondeur contre une écriture qui contournerait le service. |
| Niveau de menace (RM-2) | Fonction pure `threat_level`, fractions exactes (`fractions.Fraction`), **calculé à l'affichage**, non stocké | Pas d'erreur d'arrondi sur un seuil ; calcul trivial (pas de besoin de stockage) et jamais incohérent avec les cotations. Écart assumé avec §7 (« valeurs dérivées stockées »), à revoir si un tri en base devient nécessaire. |
| Zones | Niveau ≥ seuil de danger : danger ; ≥ seuil de contrôle : contrôle ; sinon veille. Seuils par étude (défaut 2,5 et 1, **indicatifs**), modifiables par les rôles d'édition, tracés | EF-22 CA2 ; l'égalité au seuil classe dans la zone la plus prudente. |
| Pertinence d'un couple SR/OV | Somme motivation + ressources + activité (3 à 12) et libellé, **indicative** | Aide à la décision ; le choix « retenu / écarté » reste humain et justifié. |
| Cartographie | SVG produit côté serveur (`workshop3.build_radar`) : coordonnées en attributs, couleurs en classes CSS, localisation désactivée dans le SVG ; tableau équivalent en texte | Compatible avec la CSP stricte (ni script ni style en ligne) ; accessible (`role="img"`, titre, description, zone écrite en toutes lettres). |
| Mesures sur l'écosystème (EF-22 CA4) | Champ « mesures » et cotation résiduelle portés par la partie prenante | Suffisant pour recalculer la menace résiduelle (YAGNI) ; un objet « mesure » séparé pourra venir avec le plan de traitement (atelier 5). |
| Copie des versions | `copy_ebios_content` remplace `copy_workshop1` : ateliers 1 à 3 et seuils, liens reconstruits (couples, événements redoutés, parties prenantes) | Une nouvelle version reste complète et indépendante de la version figée. |

### Étape 3d — EBIOS RM, ateliers 4 et 5, registre des risques (2026-12-03)

| Sujet | Décision | Raison |
|-------|----------|--------|
| Indépendance du registre | `Risk` vit dans `risk_core` ; le lien vers EBIOS est `StrategicScenario.risk` (un pour un, `SET_NULL`) | Le noyau n'importe jamais `ebios` : MEHARI (V2) pourra alimenter le même registre. |
| Génération du registre | Fonction pure `plan_register_sync` (créations, mises à jour, retraits) ; la page de l'atelier 5 **affiche le plan**, un bouton (POST) l'applique en une transaction et **une** trace d'audit | Aucune création ou suppression implicite de risques pendant la saisie des ateliers ; l'analyste voit et décide. |
| Vraisemblance (RM-4) | Maximum des scénarios opérationnels (agrégat `Max` en base) ; valeur retenue possible avec justification | Règle de la méthode ; le calcul reste visible à côté de la valeur retenue. |
| Valeurs dérivées stockées | `likelihood`, `level`, `residual_level` stockés et recalculés à chaque décision, mise à jour du registre et changement de matrice | Tri et filtres en base (EF-12 CA2) ; conforme au §7. |
| Évaluation résiduelle (EF-31 CA1, partiel) | Gravité ET vraisemblance, justifiées, jamais pires que l'initial ; si une mise à jour du registre la rend incohérente, elle est effacée et signalée (justification conservée) | Pas de résiduel « plus grave » qu'avant traitement ; pas de donnée périmée silencieuse. |
| Décisions de l'analyste | `update_risk` : liste blanche de 8 champs (gravité, niveau, numéro jamais saisis) ; « accepter » exige une justification | Pas d'affectation massive ; décision d'acceptation argumentée (préparation de `RiskAcceptance`). |
| Verrouillage | La ligne de l'**étude** est verrouillée par toute écriture ; pas de `FOR UPDATE` sur les requêtes avec agrégat | PostgreSQL refuse `FOR UPDATE` avec `GROUP BY` ; le verrou d'étude sérialise déjà les écrivains. |
| Tri par niveau | Annotation `Case/When` sur le rang du niveau ; « non évalué » = -1 | Un risque non évalué ne se confond pas avec un risque « Faible ». |
| Copie des versions | Le noyau copie les risques (même numéro) ; la copie EBIOS relie les scénarios aux **nouveaux** risques par numéro et copie l'atelier 4 | Une nouvelle version est cohérente : son registre est « à jour » dès la copie. |
| Plan de traitement (EF-24 CA3, EF-30) | Non réalisé : la stratégie est choisie, les mesures viendront avec le module traitement | Découpage en incréments. |

### Étape 4a — plan de traitement (2026-12-03)

| Sujet | Décision | Raison |
|-------|----------|--------|
| Découpage de l'étape 4 | 4a mesures et plan de traitement (EF-30) ; 4b acceptation formelle des risques résiduels (EF-31 CA2-CA3, RM-5) | Incréments livrables et testés séparément. |
| Rattachement | Une mesure appartient à l'**organisation** ; elle couvre des risques de plusieurs études (M2M) | Une mesure (ex. sauvegardes) réduit souvent plusieurs risques, et couvrira aussi des exigences de conformité (EF-30 CA2). |
| Responsable | Clé étrangère vers l'**adhésion** (membre de l'organisation), pas vers l'utilisateur ; nouveau responsable = membre actif ayant la permission `action.update_assigned` (pas un lecteur) ; un responsable devenu inactif est conservé et signalé « à remplacer » | « Mes actions » (EF-30 CA3) ; cloisonnement par organisation ; pas de perte d'information au départ d'un membre. |
| Deux niveaux d'écriture | `update_measure` (définition : rôles `treatment.edit`) et `update_progress` (statut, avancement, commentaire : le **responsable**, ou un rôle `treatment.edit`) | Matrice des permissions (REQUIREMENTS §3) ; contrôle de propriété dans le service ET à l'affichage du formulaire (403). |
| Statut / avancement | « À faire » = 0 %, « Terminée » = 100 % (normalisés par le service), abandon justifié ; contraintes SQL équivalentes | Pas d'état incohérent, même en écriture directe en base. |
| Retard (EF-30 CA4) | Fonction pure `days_overdue` (mesure ouverte, échéance **strictement** passée) ; filtre en base équivalent ; affiché en texte (« En retard de 13 jours ») et en couleur | WCAG 1.4.1 : jamais la couleur seule. Le jour de l'échéance n'est pas un retard. |
| Suppression | Archivage / restauration (POST), pas de suppression | ENF-SEC-8 : l'historique d'un plan de traitement se conserve. |
| Risques liables | Risques des études **non archivées** de l'organisation, y compris d'une étude validée | Le traitement suit justement la validation de l'étude ; la mesure ne modifie pas l'étude figée. |
| Nouvelle version d'étude | Copieur enregistré par `treatment` : une mesure couvrant R1 (v1) couvre aussi R1 (v2) | Le noyau n'importe pas `treatment` ; la couverture n'est pas perdue. |
| Numérotation | Verrou sur la ligne de l'organisation pendant le calcul de M{n+1} ; contrainte d'unicité en base | Deux créations simultanées n'obtiennent pas le même numéro. |
| Montants | Champ acceptant « 1 500,50 » (espaces de milliers, virgule décimale) | Saisie naturelle en français ; le champ standard de Django refusait ce format. |

### Étape 4b — acceptation formelle des risques (2026-12-03)

| Sujet | Décision | Raison |
|-------|----------|--------|
| Ajout seul | `RiskAcceptance` : `save()` refuse une modification, `delete()` et les opérations en masse sont interdites, **déclencheurs SQL** (SQLite et PostgreSQL) bloquant UPDATE et DELETE | Même principe que le journal d'audit : l'acceptation engage le RSSI, elle doit rester une preuve intacte. Renouveler = enregistrer une nouvelle acceptation. |
| Ce qui est accepté | L'évaluation **résiduelle** si elle existe, sinon l'**initiale** ; copiée dans l'acceptation (instantané) avec le seuil de l'étude | On garde la trace exacte de ce qui a été accepté, même si le risque est réévalué ensuite. |
| État d'acceptation (calculé) | Non accepté ; accepté ; à réexaminer si l'évaluation actuelle diffère de l'instantané ; à réexaminer dès que la date de revue est **atteinte** | Fonction pure `acceptance_state` ; une réévaluation n'efface jamais l'historique, elle le signale. |
| Règles (EF-31 CA2-CA3, RM-5) | Permission `risk.accept` (RSSI seul, double authentification obligatoire) ; date de revue dans le futur, au plus **3 ans** (choix de conception) ; commentaire obligatoire au-dessus du seuil ; case de confirmation ; risque évalué ; étude non archivée | Acte formel et réfléchi ; contrainte SQL équivalente pour le commentaire. |
| Retrait d'un risque accepté | Si le scénario disparaît, `withdraw_method_risk` tente la suppression ; si une donnée protégée la référence (acceptation), le risque est **archivé** | La preuve d'acceptation n'est jamais perdue. Mécanisme générique (`ProtectedError`) : le noyau n'importe pas `treatment`. |
| Risques retirés | `Risk.objects` = risques **actifs** ; `Risk.all_objects` (gestionnaire par défaut) = tous ; numérotation sur `all_objects` | Le code applicatif ne voit plus les risques retirés sans changer chaque requête ; un numéro n'est jamais réutilisé ; les liens existants (mesures, acceptations) restent lisibles, signalés « Retiré du registre ». |
| Nouvelle version d'étude | Les acceptations ne sont **pas** copiées ; les risques retirés non plus | Une nouvelle version est une nouvelle analyse : le RSSI se prononce à nouveau. |
| Filtres de la page | Calculés en Python (l'état dépend de la date et de l'instantané) | Volume faible (risques d'une organisation) ; 4 requêtes quel que soit le nombre de risques. |

### Étape 5a — conformité : référentiels et évaluations (2026-12-03)

| Sujet | Décision | Raison |
|-------|----------|--------|
| Référentiels | `Framework` / `Requirement` **globaux** (communs à toutes les organisations) ; thèmes et exigences dans la même table (`parent`, `assessable`) | Un référentiel est une donnée de référence, pas une donnée d'organisation ; une seule table simplifie l'ordre et les liens. |
| Propriété intellectuelle | ISO 27001 : identifiants + intitulés **reformulés**, mention dans `license_note` ; NIS2 : points a) à j) résumés (droit de l'Union réutilisable) | RM-PI-1 et RM-PI-3. |
| Chargement | Migration de données à l'installation, puis `load_referentials` ; validation de la structure (version de schéma, https, identifiants uniques, longueurs), **transaction** unique | Disponible dès l'installation (EF-40 CA1) ; un fichier invalide ne laisse rien à moitié chargé. |
| Évolution d'un référentiel | Correction d'intitulé et ajout d'exigence acceptés ; une exigence **disparue** ou un thème devenu exigence arrête le chargement ; la commande ajoute les lignes manquantes aux évaluations existantes | Rien n'est supprimé en silence ; une nouvelle version de norme se charge comme un nouveau référentiel (autre `version`, EF-40 CA2). |
| Taux (RM-7) | Fonction pure, fractions exactes ; « non applicable » exclu ; « non évaluée » compte pour **0** ; arrondi au plus proche à 0,1 ; « — » si rien n'est applicable | Une évaluation incomplète n'affiche pas un taux flatteur ; le nombre d'exigences évaluées est affiché à côté. Les taux ignorent les filtres d'affichage. |
| Lignes d'évaluation | Créées pour **toutes** les exigences évaluables à la création de l'évaluation | Le taux et les filtres portent toujours sur le référentiel complet. |
| Mesure en un clic (EF-41 CA3) | Exigence non conforme ou partiellement conforme ; passe par `treatment.services.create_measure` (intitulé = exigence, responsable = auteur, échéance à 90 jours, type « Protection ») puis redirige vers la modification de la mesure | Aucune règle du plan de traitement n'est contournée ; valeurs proposées, à compléter. Exige aussi la permission `treatment.edit`. |
| Dépendances | `compliance` dépend de `treatment` (jamais l'inverse) ; la fiche mesure lit les exigences par le lien inverse `requirement_assessments` | Pas d'import circulaire. |
| Verrous | Évaluation puis ligne (même ordre partout) | Pas d'interblocage ; une évaluation archivée ne peut plus changer. |

### Étape 5b — déclaration d'applicabilité (2026-12-03)

| Sujet | Décision | Raison |
|-------|----------|--------|
| Source de la SoA | Construite à partir d'une évaluation **ISO 27001** (`SOA_FRAMEWORK_CODES`) ; applicabilité et état de mise en œuvre **déduits** du statut (conforme → mise en œuvre, partielle → partiellement, non conforme → non mise en œuvre, non applicable → exclue, non évaluée → à décider) | Pas de double saisie ni d'incohérence entre évaluation et SoA. NIS2 n'a pas de SoA. |
| Justification | Champ dédié `justification`, distinct du commentaire (constat) ; obligatoire pour une exclusion (contrainte SQL, les anciens commentaires d'exclusion sont recopiés par la migration) ; obligatoire pour **toute** décision au moment de la validation | ISO 27001 §6.1.3 d) demande de justifier les inclusions comme les exclusions (EF-42 CA1-CA2, RM-6). |
| Validation (EF-42 CA3) | RSSI seul (`soa.validate`, double authentification), case de confirmation, évaluation verrouillée ; refusée s'il reste des mesures non décidées ou non justifiées, ou si rien n'a changé depuis la dernière version | Acte formel ; pas de versions en double. |
| Versions | `SoAVersion` numérotée par évaluation, **instantané** JSON des lignes (référence, intitulé, thème, applicable, justification, mise en œuvre, mesures du plan), **ajout seul** | L'évaluation reste vivante ; ce qui a été signé ne change jamais. État calculé : jamais validée / à jour / modifiée depuis la validation. |
| Intégrité | Empreinte SHA-256 du contenu canonique (clés triées, UTF-8), recalculée à l'affichage (« Contenu intact » / « Contenu altéré ») et inscrite dans le journal d'audit chaîné | Détection d'une altération même par un accès direct à la base. |
| Affichage | Tableau commun SoA de travail / version, regroupé par thème ; mesures du plan citées par référence, légende sous le tableau | Lisible sur un écran de portable ; document autonome. |

### Étape 6 — tableau de bord (2026-12-03)

| Sujet | Décision | Raison |
|-------|----------|--------|
| Application | `apps/dashboard` **sans modèle** : lectures (`selectors.py`) et indicateurs purs (`metrics.py`) | Le tableau de bord n'est qu'une vue sur les données des autres modules ; rien n'est stocké en double. |
| Matrices (EF-50 CA1) | Par **étude** (chaque étude a ses échelles et sa matrice) ; étude la plus récemment modifiée par défaut, choix par `?etude=` limité aux études non archivées de l'organisation | Des risques cotés sur des échelles différentes ne peuvent pas partager une matrice. |
| Niveau après traitement | Résiduel s'il est évalué, sinon **initial**, signalé par un astérisque et un décompte | Même règle que l'acceptation (RM-5) : tant qu'aucun traitement n'est évalué, c'est le risque initial qui subsiste. |
| Réutilisation | `risk_map` déplacé de l'atelier 5 vers `risk_core.risks` (option `fallback_to_initial`) ; gabarit `risk_core/_risk_map.html` partagé | Une seule implémentation pour l'atelier 5 et le tableau de bord. |
| Accessibilité (EF-50 CA4) | Matrices en vrais tableaux HTML avec niveaux en texte ; barres `<progress>` masquées aux lecteurs d'écran (`aria-hidden`) et **valeur écrite à côté** ; légendes de tableau | Aucun graphique sans alternative textuelle ; aucune information portée par la seule couleur ; compatible avec la CSP stricte (pas de style en ligne). |
| Performance | Nombre de requêtes fixe (≤ 20), quel que soit le volume ; 5 mesures en retard affichées, lien vers le plan filtré | Page d'accueil fréquente. |

### Étape 7 — jeu de démonstration (2026-12-03)

| Sujet | Décision | Raison |
|-------|----------|--------|
| Application | `apps/demo` sans modèle : `content.py` (données seules), `builder.py` (construction), `credentials.py` (mots de passe et fichier), commande `load_demo` | Séparer le contenu fictif, facile à relire, de la mécanique. |
| Construction (EF-60 CA1) | **Uniquement par les services**, chacun avec le rôle qui ferait l'action (risk manager : étude, mesures, évaluations ; RSSI : validation, acceptation, SoA ; contributeur : avancement de sa mesure) | Les règles métier s'appliquent aux données de démonstration et chaque action est tracée dans le journal chaîné, comme en usage réel. |
| Atomicité | Toute la construction **et l'écriture du fichier d'identifiants** dans une seule transaction | Pas de demi-jeu ; pas de comptes dont le mot de passe serait perdu. |
| Rejeu | Refus si l'organisation ou un compte de démonstration existe déjà | On ne complète ni n'écrase jamais des données existantes. |
| Identifiants (CA2) | `secrets.token_urlsafe(24)` vérifié par les règles de mot de passe du projet ; **ajout** (`O_APPEND`, droits 0o600) dans `demo_credentials.txt` (ignoré par git) ou un fichier hors du projet ; jamais affichés | Aucun secret dans le dépôt, le terminal ou son historique. |
| Environnement | Refus si `DEBUG=False` | Des comptes aux mots de passe stockés en clair dans un fichier n'ont pas leur place en production. |
| Données fictives (CA3) | Domaine réservé `.test` (RFC 2606), noms « Démo », organisation marquée « fictive » | Aucune adresse ne peut atteindre une vraie personne. |
| Dates | Échéances et date de revue relatives au jour du chargement | Le jeu montre toujours des mesures en retard et à venir, quel que soit le jour. |

### Recette V1 (2026-12-04)

Rapport complet : [`RECETTE_V1.md`](RECETTE_V1.md).

| Sujet | Décision | Raison |
|-------|----------|--------|
| Socle ↔ conformité (EF-20 CA3) | Clé étrangère facultative `SecurityBaselineItem.assessment` (`PROTECT`) ; l'évaluation est **relue en base, filtrée par organisation**, par le service ; nouvelle liaison vers une évaluation archivée refusée, lien existant conservé ; copiée telle quelle dans une nouvelle version d'étude | Le socle renvoie à la mesure réelle de la conformité au lieu d'une saisie libre ; aucune confiance dans l'objet reçu (organisation ou archivage périmés ou fabriqués). |
| Affichage | Taux et nombre d'écarts (non conformes + partiellement conformes) calculés en une requête pour toutes les évaluations liées ; jamais d'évaluation d'une autre organisation, même si la base était altérée | Nombre de requêtes fixe ; défense en profondeur. |
| Tableaux défilants (WCAG 2.1.1) | `app.js` rend atteignables au clavier (`tabindex`, `role="region"`, nom = légende) les seuls conteneurs `.table-wrapper` qui débordent, recalculé au redimensionnement et après htmx | Pas d'arrêt de tabulation inutile sur grand écran ; amélioration progressive, compatible CSP. |

### Étape 8a — module d'audit : rôle Auditeur, campagnes, constats (2026-12-04)

| Sujet | Décision | Raison |
|-------|----------|--------|
| Rôle (EF-70) | Nouveau rôle `AUDITOR` : `org.view`, `study.view`, `audits.manage` ; double authentification **obligatoire** (`ROLES_REQUIRING_MFA = {RSSI, AUDITOR}`) | L'auditeur consulte tout sans pouvoir modifier ce qu'il audite (indépendance) ; ses constats engagent l'organisation, d'où la MFA. |
| Permissions | `audits.manage` distincte de `audit.view` (journal d'audit) | Deux notions différentes malgré le mot commun : ne pas les confondre dans la matrice. |
| Application | `apps/audits` : `AuditCampaign` et `AuditFinding` (`PROTECT`), services, sélecteurs, vues fines | Même découpage que les autres modules. |
| Cycle de vie (EF-71) | `PLANNED` → `IN_PROGRESS` → `CLOSED` ; clôture avec conclusion obligatoire et confirmation ; campagne clôturée **figée** (RM-9), contrainte de base « clôturée = conclusion + date + auteur » | Un rapport d'audit remis ne doit plus bouger. |
| Constats (EF-72) | Enregistrés seulement pendant la campagne ; numéro séquentiel `C1, C2…` (max + 1 sous verrou de la campagne, unicité en base) ; une non-conformité exige description **et** critère (exigence ou texte libre, RM-10), aussi en contrainte de base | Références stables et uniques même en cas de requêtes simultanées ; une NC sans critère n'est pas opposable. |
| Critère d'audit | Exigence de **l'évaluation auditée par la campagne**, relue en base ; changement d'évaluation refusé dès qu'un constat en cite une | Pas d'exigence d'une autre évaluation ou organisation (identifiant forgé → 403) ; cohérence des constats. |
| Responsable (RM-11) | Membre actif de la même organisation ayant `audits.manage`, relu en base ; le responsable actuel reste proposé s'il change de rôle | Pas de désignation d'un membre d'une autre organisation ni d'un rôle non habilité. |
| Archivage | Campagnes et constats archivés, jamais supprimés ; décomptes par type sur les seuls constats actifs, en une requête | Traçabilité ; nombre de requêtes fixe. |

### Étape 8b — pièces justificatives d'audit (2026-12-04)

| Sujet | Décision | Raison |
|-------|----------|--------|
| Modèle (EF-73) | `AuditEvidence` : campagne, constat facultatif (de la même campagne, actif), intitulé, nom d'origine, type, taille, SHA-256, `storage_name` unique ; **aucun service de modification** : retrait (archivage) et restauration seulement | Une preuve d'audit ne doit pas changer après dépôt ; rien n'est effacé depuis l'interface. |
| Contrôle du type (CA2) | `apps/audits/evidence.py` : liste blanche (PDF, PNG, JPEG, texte, Office Open XML, OpenDocument) ; type déduit du **contenu** (signature, structure de l'archive) puis comparé à l'extension ; macros VBA, SVG et HTML refusés ; 10 Mo au plus | Un fichier déguisé (page HTML nommée `.pdf`, exécutable) est refusé. Pas de `python-magic` : il exige la bibliothèque système libmagic, et quelques signatures suffisent pour une liste blanche courte. |
| Stockage | Dossier privé `PRIVATE_MEDIA_ROOT` (variable d'environnement, `private_media/` par défaut, ignoré par git), jamais servi par le web ; nom `preuves/<organisation>/<uuid aléatoire>`, sans extension ni élément fourni par l'utilisateur ; seul un nom de ce format est ouvert (`fullmatch`) | Pas de traversée de chemin, pas d'exécution par le serveur web, pas de nom devinable. |
| Atomicité | Fichier contrôlé **avant** toute écriture ; écrit puis enregistré sous le verrou de la campagne ; effacé si l'enregistrement échoue | Pas de preuve sans fichier ; pas de fichier orphelin dans le cas courant (voir RR13). |
| Téléchargement (CA3) | Vue dédiée : permission `audits.evidence_download` (RSSI, risk manager, auditeur), preuve relue par organisation et campagne, **empreinte revérifiée** (fichier altéré ou absent : refus et journal d'erreur), téléchargement tracé ; réponse en pièce jointe, `Content-Security-Policy: default-src 'none'; sandbox`, `nosniff`, `Cache-Control: private, no-store` | Accès contrôlé à chaque fois ; un fichier modifié sur le disque n'est jamais transmis comme preuve ; aucun contenu exécuté dans l'origine de l'application. |
| Affichage | La liste des preuves (noms de fichiers compris) n'est montrée qu'aux rôles qui peuvent les télécharger ; les autres voient leur nombre | Minimisation : les noms de fichiers peuvent être sensibles. |
| RM-9 | Dépôt et retrait refusés sur une campagne clôturée ou archivée ; dépôt possible dès la planification (plan d'audit) | Un rapport remis est figé. |

### Étape 8c — suivi des non-conformités et actions correctives (2026-12-04)

| Sujet | Décision | Raison |
|-------|----------|--------|
| Modèle (EF-74) | Champs de suivi sur `AuditFinding` (`nc_status`, `root_cause`, `measures` vers `treatment.SecurityMeasure`, vérification, date et auteur de clôture) plutôt qu'un modèle séparé ; contraintes de base : une NC est toujours suivie, un autre constat jamais ; action définie ⇒ cause connue ; close ⇒ vérification, date et auteur | Relation 1-1 stricte avec le constat : un second modèle n'apporterait qu'une jointure. Les contraintes rendent les états incohérents impossibles. |
| Migration | Les non-conformités existantes passent à « Ouverte » (`RunPython`) **avant** l'ajout des contraintes | Base existante conforme aux nouvelles règles. |
| Cycle de vie | Ouverte → action corrective définie (cause + au moins une mesure) → close ; requalification d'une NC refusée dès que son traitement a commencé | Pas de suivi effacé par un changement de type. |
| Séparation des tâches | Cause et actions : `treatment.edit` (RSSI, risk manager) ; clôture : `audits.manage` (auditeur, RSSI) | L'auditeur ne vérifie pas des actions qu'il aurait lui-même choisies (indépendance, ISO 19011). |
| RM-12 | Clôture seulement si au moins une mesure est terminée et aucune encore à faire ou en cours ; vérification de l'efficacité obligatoire, avec confirmation ; les raisons qui bloquent sont affichées | On ne clôt pas une NC sur une promesse d'action. |
| RM-9 | Le suivi continue après la clôture de la campagne ; l'archivage de la campagne ou du constat le suspend | Conforme à l'ISO/IEC 27001 §10.2 : le rapport est figé, le traitement des écarts continue. |
| Mesure en un clic | Réutilise `treatment.services.create_measure` (mêmes règles et même trace) ; responsable = l'auteur, échéance à 90 jours | Même pattern que EF-41 CA3 ; aucune règle du plan de traitement contournée. |
| Restitution | Liste des NC de l'organisation (filtre par suivi), page de suivi en trois étapes (cause, actions, vérification), section du tableau de bord (comptes par statut, plus anciennes) en un nombre de requêtes fixe | EF-74 CA4. |

### Recette V2 (2026-12-04)

Rapport complet : [`RECETTE_V2.md`](RECETTE_V2.md).

| Sujet | Décision | Raison |
|-------|----------|--------|
| Message de double authentification | Le message nomme le rôle du membre (`get_role_display()`) au lieu de citer le RSSI en dur | Depuis l'ajout de l'auditeur, plusieurs rôles exigent la double authentification. |
| Contrôle de lecture seule | Parcours de toutes les routes : aucune vue protégée par `org.view` ou `study.view` n'accepte d'écriture | Garantit que l'auditeur (et le lecteur) ne peut rien modifier hors de son périmètre, quel que soit le module. |

### Étape 9 — base de données Oracle (2026-12-04)

Décision : Oracle (XE 21c sur le poste de développement) remplace PostgreSQL comme base de
production cible (écart E4 de la recette V1). Guide : `docs/apprentissage/19-oracle.md`.

| Sujet | Décision | Raison |
|-------|----------|--------|
| Pilote | `oracledb` 26.2.0, mode « thin » | Pilote officiel ; aucun client Oracle à installer ; roue disponible pour Python 3.15. |
| Connexion | `DATABASE_URL=oracle://utilisateur:mdp@/hôte:port/service` (« / » après « @ ») | django-environ place alors `hôte:port/service` dans `NAME` (syntaxe EZConnect) ; avec `HOST`/`PORT` renseignés, Django interpréterait `XEPDB1` comme un SID. |
| Comptes | `GRC_APP` (propriétaire des tables, droits de création limités) et `GRC_TEST_ADMIN` (lanceur de tests seulement) — `scripts/oracle/comptes_developpement.sql` | Moindre privilège : les droits d'administration nécessaires aux tests ne sont jamais ceux de l'application. Mots de passe générés localement dans `.env`. |
| Déclencheurs « ajout seul » | Version Oracle (`RAISE_APPLICATION_ERROR`, ligne par ligne) dans les trois migrations ; `RunPython(atomic=False)` | Oracle valide implicitement toute commande de structure (DDL) : Django refuse de l'exécuter dans une transaction. |
| TRUNCATE | Non bloqué par déclencheur sous Oracle | C'est une commande DDL, réservée au propriétaire de la table, et le lanceur de tests de Django l'utilise pour vider les tables. Atténuation : chaînage HMAC + ancre (RR6), compte applicatif distinct du propriétaire en production (RR15). |
| Verrous | `apps/locking.py` : `lock_one()` verrouille UNE ligne par `get()` | Oracle refuse `FOR UPDATE` avec une limite de lignes (`.first()`). |
| Agrégats | Sous-requêtes (`Subquery`) au lieu de `annotate(Max/Count)` sur des modèles à longs textes | Oracle stocke `TextField` en `NCLOB`, qu'il ne sait pas regrouper (`GROUP BY`, ORA-00932). |
| Texte vide | Oracle enregistre `""` comme `NULL` : contrainte `finding_nc_status_valid` complétée par `isnull=False` (migration audits 0004) | `NULL IN (...)` vaut « inconnu », qu'une contrainte CHECK laisse passer. Les autres contraintes testent `= ''`, traduit en `IS NULL` (jamais « inconnu »). |
| Unicités conditionnelles d'allauth | Index uniques sur expression (`CASE WHEN … THEN … END`), migration accounts 0002 ; avertissement `models.W036` rendu silencieux sous Oracle seulement | Oracle ne crée pas les contraintes `UniqueConstraint(condition=…)`. `tests/test_database_portability.py` échoue si une nouvelle contrainte conditionnelle apparaît. |
| `bulk_create(ignore_conflicts=…)` | Activé seulement si le moteur le propose | Non pris en charge par Oracle ; les doublons sont déjà écartés avant l'insertion. |
| Tests « attaquant » du journal | Mode transactionnel sous Oracle, déclencheurs recréés après le test | `DROP TRIGGER` valide la transaction : impossible de l'annuler en fin de test. |

### Étape 10 — clauses 4 à 10 de l'ISO/IEC 27001 et décision R3 (2026-12-04)

Exigence : EF-43. Guide : `docs/apprentissage/20-clauses-iso-27001.md`.

| Sujet | Décision | Raison |
|-------|----------|--------|
| Emplacement des clauses | Dans le MÊME référentiel `ISO27001 2022`, avant l'annexe A (7 thèmes, 30 exigences) | Une évaluation (et un audit de certification) couvre toute la norme ; les campagnes d'audit et leurs constats peuvent viser une clause. Un référentiel séparé aurait obligé à deux évaluations pour une seule norme. |
| Distinction clause / mesure | Champ `Requirement.mandatory`, porté par le thème dans le fichier JSON (`"mandatory": true`) | Une seule règle, lisible dans le fichier ; NIS2 et l'annexe A restent inchangés (valeur par défaut). |
| « Non applicable » | Refusé pour une exigence obligatoire : choix retiré du formulaire, refus dans le service | Les clauses 4 à 10 sont exigées sans exception. Pas de contrainte SQL : la règle porte sur deux tables (exigence et ligne d'évaluation), ce qu'une contrainte CHECK ne sait pas exprimer. |
| SoA | `soa_rows()` filtre `mandatory=False` | La SoA ne concerne que l'annexe A : les SoA déjà validées gardent exactement le même contenu, donc restent « à jour ». |
| Taux | Taux global inchangé (toute l'évaluation) ; taux « système de management » et « annexe A » affichés à part, calculés sur les lignes déjà chargées | Un taux global seul masquerait un système de management immature derrière des mesures bien appliquées. |
| Évaluations existantes | Migration 0006 : rechargement du référentiel puis ajout des lignes manquantes (modèles historiques) | Même logique que `load_referentials` ; rien n'est supprimé ni modifié. Testée en relançant la fonction deux fois. |
| Migration 0002 | Le chargeur n'écrit `mandatory` que si le modèle (historique) possède le champ | À l'installation, 0002 charge le fichier avant l'ajout du champ ; 0006 marque ensuite les clauses. |
| Exigence devenue obligatoire | Le chargeur refuse si une évaluation l'a déclarée « non applicable » | Sinon une donnée existante violerait la nouvelle règle sans que personne ne le voie. |
| R3 | L'auditeur reçoit `audit.view` (lecture seule ; ni adresse IP ni navigateur affichés, comme pour le RSSI) | ISO 27001 §8.15 : l'examen des traces fait partie de l'audit. L'auditeur a déjà la double authentification obligatoire. |

### Étape 11 — correspondances NIS2 ↔ ISO/IEC 27001 (2026-12-04)

Exigence : EF-44. Guide : `docs/apprentissage/21-correspondances-referentiels.md`.

| Sujet | Décision | Raison |
|-------|----------|--------|
| Modèle | `RequirementMapping(source, target)` global, unicité du couple, source ≠ cible (contrainte SQL) | Donnée de référence commune à toutes les organisations, comme les référentiels. Générique : d'autres couples de référentiels pourront s'ajouter par un simple fichier. |
| Fichier | `referentials/correspondances/nis2-iso27001.json` : 10 mesures NIS2, 45 liens vers les clauses et l'annexe A | Correspondances établies par l'auteur (identifiants seulement, RM-PI-1), présentées comme indicatives dans l'interface. |
| Chargement | Synchronisation tout ou rien : liens ajoutés, liens retirés du fichier supprimés ; migration 0008 et `load_referentials` | Contrairement aux exigences, aucune saisie ne dépend d'un lien : le supprimer est sans risque. |
| Suggestion | Fonction pure `mapping.suggest()` ; aucune suggestion si une correspondance applicable n'est pas évaluée | On ne déduit rien d'une évaluation incomplète ; même traitement de « non applicable » que pour le taux (RM-7). |
| Reprise | `apply_suggestions` ne touche que les lignes « non évaluées » et passe par `assess_requirement` (verrou, règles, une trace par exigence) ; commentaire d'origine ajouté | Une saisie humaine n'est jamais écrasée par une déduction automatique ; la provenance reste lisible. |
| Cloisonnement | L'évaluation de comparaison n'est acceptée que si elle figure dans `comparable_assessments()` (même organisation, active, référentiel cible d'une correspondance) ; sinon 403 au POST, ignorée au GET | Anti-IDOR : un identifiant forgé ne révèle ni n'utilise l'évaluation d'une autre organisation. |
| Pas de pré-remplissage automatique | La comparaison est choisie par l'utilisateur, la reprise est un acte explicite | Une correspondance n'est qu'une indication : l'évaluateur reste responsable du statut. |

### Étape 12 — MEHARI (2026-12-04)

Exigence : EF-25. Guide : `docs/apprentissage/22-mehari.md`.

| Sujet | Décision | Raison |
|-------|----------|--------|
| Périmètre | Méthode sans base de connaissances : l'utilisateur saisit ses scénarios ; aucun scénario, questionnaire d'audit ni grille du CLUSIF | Licence de la base MEHARI non confirmée (RM-PI-3) ; choix validé par l'utilisateur. |
| Règle de réduction | Fonctions pures `mehari.rules` : la meilleure mesure d'un axe retire 0, 1 ou 2 niveaux (efficacité 1–2, 3, 4), plancher 1 | Simplification lisible et testable, présentée comme telle dans l'aide ; les grilles officielles pourront la remplacer si la licence le permet. |
| Registre | Mis à jour **à chaque enregistrement** (création, modification, suppression), via `create_method_risk`, `refresh_method_risk`, `withdraw_method_risk` du noyau | Un scénario MEHARI définit seul son risque : un bouton de synchronisation (comme l'atelier 5 d'EBIOS RM) serait une étape inutile. |
| Axes | Impact → gravité, potentialité → vraisemblance de la matrice de l'étude | Aucune modification du noyau ; échelles, seuil et matrice restent configurables par étude. |
| Méthode d'une étude | Choisie à la création, jamais modifiable ; `StudyMixin.study_method` (404) et `lock_editable_study(method=…)` (refus) | Défense en profondeur : une requête forgée ne mélange pas les contenus de deux méthodes. |
| Indépendance | `mehari` dépend de `risk_core`, jamais l'inverse ; copie des scénarios par `register_version_copier` | ADR-002 vérifiée : MEHARI s'ajoute sans que le noyau l'importe. |
| Saisie | Exposition et impact sans valeur par défaut ; mesure efficace à décrire | Éviter une sous-cotation silencieuse ; une réduction doit être vérifiable par un auditeur. |
| Démonstration | Seconde étude, MEHARI, en cours, 4 scénarios fictifs | L'étude EBIOS RM validée reste l'étude principale du tableau de bord. |

### Étape 13 — livrables PDF et Word (2026-12-04)

Exigence : EF-80. Guide : `docs/apprentissage/23-livrables-pdf-word.md`.

| Sujet | Décision | Raison |
|-------|----------|--------|
| Architecture | `exports/document.py` (document neutre : titre, informations, titres, paragraphes, tableaux) ; `pdf.py` et `word.py` (rendu) ; `deliverables.py` (registre, SoA) | Un livrable s'écrit une fois pour deux formats ; il se teste sans ouvrir de fichier ; un nouveau format ne touche pas aux livrables. |
| Bibliothèques | `fpdf2` 2.9.0 et `python-docx` 1.2.0, épinglées ; `pip-audit` sans vulnérabilité connue | Python pur ou paquets précompilés : aucune dépendance système (pas de GTK). |
| Polices | Polices PDF standard en Windows-1252 ; ≥, ≤, → translittérés ; caractère hors codage remplacé | Couvre le français (accents, « », —, œ, €) sans embarquer de fichier de police ; un texte saisi ne peut pas faire échouer l'export. |
| Caractères de contrôle | Retirés de tout texte (`document.clean`) | Un caractère de contrôle copié-collé rendrait le .docx invalide (XML). |
| Accès | Mixins existants (`StudyMixin`, `SoAMixin`) + `Perm.DELIVERABLE_EXPORT` (permission prévue dès la V1) | Mêmes règles d'accès que les pages ; aucune nouvelle requête par identifiant (anti-IDOR). |
| Ordre d'héritage | `_DeliverableMixin` sans classe de base, `View` en dernier ; test du MRO | Si le mixin héritait de `View`, `View.dispatch` passait avant le contrôle d'accès : défaut détecté par les tests pendant le développement. |
| SoA | Seules les versions validées s'exportent ; empreinte recalculée, export refusé si elle diffère | On ne diffuse pas un document qui ne correspond plus à ce qui a été signé. |
| Traçabilité et cache | Événement `deliverable.exported` dans la même transaction que la production du fichier ; `Cache-Control: private, no-store`, CSP `sandbox` | Pas de fichier sans trace (exfiltration visible au journal) ; aucune copie dans un cache partagé. |
| Hors périmètre | Rapport de campagne d'audit, plan de traitement | Le rapport d'audit pose une question de droits (l'auditeur n'a pas la permission d'export) : à décider. → Traités à l'étape 14. |

### Étape 14 — rapport d'audit et plan de traitement (2026-12-04)

Exigences : EF-81, EF-82. Guide : `docs/apprentissage/24-rapport-audit-plan.md`.

| Sujet | Décision | Raison |
|-------|----------|--------|
| Droits de l'auditeur | Nouvelle permission `audits.report_export` (RSSI, risk manager, auditeur, lecteur) ; `deliverable.export` inchangée | Décision de l'utilisateur : l'auditeur exporte son rapport, pas le registre, la SoA ni le plan (moindre privilège). Une permission par livrable sensible plutôt qu'un rôle élargi. |
| Preuves dans le rapport | Liste (avec empreinte SHA-256) seulement si l'exportateur a `audits.evidence_download` ; sinon le nombre | Le document ne doit pas révéler plus que la page : les noms de fichiers peuvent être sensibles. |
| Contenu du rapport | Ordre de l'ISO 19011 ; constats archivés exclus ; actions correctives avec leur statut actuel ; « document de travail » tant que la campagne n'est pas clôturée | Le rapport est lu hors de l'application : il doit dire s'il est définitif. |
| Plan de traitement | Mesures non archivées, triées par échéance, sans les filtres de la page ; retard calculé par `treatment.rules.days_overdue` | Même règle de retard que l'écran : pas de seconde implémentation (DRY). |
| Réutilisation | Mixins `CampaignMixin` et `OrganizationAccessMixin`, moteur de rendu de l'étape 13, même `_DeliverableMixin` (trace, en-têtes) | Aucun nouveau mécanisme de sécurité : les garanties de l'étape 13 s'appliquent d'office. |
| Test du PDF | L'utilitaire de test déséchappe `\(` et `\)` | Dans un PDF, les parenthèses du texte sont échappées ; sans cela, un texte comme « (v1) » était introuvable. |
| Test instable corrigé | Utilitaire `pdf_text` : plus de `
?` avant `endstream`, décompression par `zlib.decompressobj` | Un flux compressé finissant par l'octet `
` perdait ce dernier octet : décompression en échec, environ un rendu sur huit selon l'heure et les noms. Défaut latent depuis l'étape 13, reproduit puis vérifié sur environ 2 000 rendus (0 échec). |

### Étape 15 — revue périodique des études (2026-12-04)

Exigence : EF-90 (RM-13, RM-14). Guide : `docs/apprentissage/25-revue-periodique.md`.

| Sujet | Décision | Raison |
|-------|----------|--------|
| Module | Nouvelle application `reviews` (pilotage) qui dépend de `risk_core` et `treatment` ; le noyau n'importe pas `reviews` | Même règle que pour les méthodes (ADR-002) : le noyau reste indépendant ; la fiche d'étude ne référence que le nom d'URL `reviews:list`. |
| Échéance | Aucune donnée ajoutée à l'étude : l'échéance se déduit de la dernière revue (sa « prochaine revue ») ou, à défaut, de la validation + 12 mois | Une étude validée est figée (RM-8) : y stocker une fréquence aurait exigé une exception à cette règle. |
| Étude de référence | Validée, non archivée, sans version suivante **validée** | Pendant la préparation d'une v2, la v1 reste celle qui s'applique : elle doit continuer à être revue. |
| Ajout seul | Code Python (save, delete, update et delete en masse) + déclencheurs SQL sur SQLite, PostgreSQL et Oracle (migration `reviews.0002`) | Même garantie que les acceptations et la SoA : la revue est une preuve de conformité (ISO/IEC 27001 §8.2). Message SQL sans apostrophe : elle fermait la chaîne SQL (défaut vu à la première migration). |
| Instantané | Nombre de risques par niveau, au-dessus du seuil (évaluation résiduelle, sinon initiale, comme l'acceptation), acceptations à réexaminer | La revue reste lisible même si le registre évolue ensuite. |
| Droits | Nouvelle permission `study.review`, RSSI seul ; consultation `study.view` | La revue reconduit ou remet en cause une étude validée par le RSSI : même niveau que la validation. Choix à confirmer. |
| Conclusion « mise à jour nécessaire » | N'ouvre pas de nouvelle version automatiquement | Créer une version reste un acte distinct (droits `study.edit`), pour ne pas mêler décision et action. |
| Tableau de bord | Échéancier en une requête (sous-requêtes sur la dernière revue), revues en retard en premier | Nombre de requêtes fixe, quel que soit le nombre d'études. |
| Démonstration | Pas de revue préenregistrée | L'étude de démonstration est validée le jour du chargement : une revue datée du même jour n'aurait pas de sens. |

### Étape 16 — indicateurs de pilotage (2026-12-04)

Exigence : EF-91 (RM-15). Guide : `docs/apprentissage/26-indicateurs-pilotage.md`.

| Sujet | Décision | Raison |
|-------|----------|--------|
| Fiches d'indicateurs | `indicators/definitions.py` : code, rubrique, libellé, unité, sens souhaité, formule (à la manière de l'ISO/IEC 27004) | Source unique pour la page, les relevés et les tests ; la formule est affichée à l'utilisateur (transparence du calcul). |
| Calcul | `collect.py` réutilise les règles des écrans (état d'acceptation, retard, taux de conformité, échéance de revue) ; `rules.py` pur (pourcentage, évolution, affichage) | Un indicateur ne doit jamais contredire l'écran correspondant (DRY) ; vérifié dans le navigateur (94,6 % identique au tableau de bord). |
| Périmètre des risques | Études de référence seulement (filtre partagé avec les revues) | Une étude en travail n'est pas une appréciation des risques ; compter ses risques fausserait la tendance. |
| « Non disponible » | `None` quand le dénominateur est nul ou le référentiel non évalué | Afficher 0 % serait une fausse information (CA5). |
| Historique | Relevé mensuel figé (JSON des valeurs), unique par organisation et par mois (contrainte), période = 1er du mois (contrainte CHECK) | Sans relevé, impossible de reconstituer une tendance : les données vivantes n'ont pas d'historique. |
| Ajout seul | Code Python seulement (pas de déclencheur SQL) | Mesure statistique, pas preuve engageante comme une revue ou une acceptation : défense raisonnable, documentée. Le relevé est tracé au journal d'audit chaîné. |
| Déclenchement | Bouton (RSSI, risk manager : `indicators.record`) et commande `capture_indicators` à planifier | Pas de tâche planifiée intégrée (application locale, pas de serveur permanent) ; un affichage de page ne crée jamais de donnée. |
| Concurrence | Point de sauvegarde autour de la création ; l'unicité refuse un second relevé simultané | Deux clics au même moment ne créent pas deux relevés et ne cassent pas la transaction. |
| Démonstration | Un relevé réel du mois, par le RSSI, en fin de chargement | Pas d'historique inventé : les relevés suivants s'ajoutent mois après mois. |
| Évolution | Comparaison au dernier relevé, qualifiée selon le sens souhaité, en texte (« Évolution favorable ») et en couleur | WCAG 1.4.1 : l'information ne passe pas par la seule couleur. |

### Étape 17 — interface en anglais (2026-12-04)

Exigences : ENF-Q-3 (écart E3 des recettes V1 et V2), périmètre V3. Guide :
`docs/apprentissage/27-traduction-interface.md`.

| Sujet | Décision | Raison |
|-------|----------|--------|
| Choix de la langue | Sélecteur dans l'en-tête ; préférence enregistrée dans le compte (`User.language`), cookie avant connexion | Décision de l'utilisateur : la langue suit la personne, pas le poste. |
| Périmètre traduit | Interface (gabarits, messages, formulaires, libellés de modèles) et livrables PDF et Word (17d) | Décision de l'utilisateur. |
| Non traduit | Données saisies, contenu de démonstration, intitulés des référentiels | On ne traduit pas ce qu'un humain a écrit ; les intitulés ISO sont des reformulations de l'auteur (RM-PI-1). |
| Langue des preuves | `apps/i18n.reference_language()` impose le français pour le journal d'audit chaîné, les instantanés de revue et les textes générés en base | Une preuve ne dépend pas de la personne qui agit ; le registre reste cohérent et cherchable. La SoA enregistre des codes : son empreinte ne dépend pas de la langue. |
| Clés du catalogue | Le français reste la langue source (`msgid`) | Pas de réécriture du code existant ; une traduction manquante retombe sur le français. |
| Pluriels | `{% blocktranslate count %}` au lieu de `|pluralize` | `pluralize:"peut,peuvent"` mettait des mots français dans le gabarit, intraduisibles. |
| Homonymes | `pgettext` : « Conformité » module (*Compliance*) ≠ type de constat (*Conformity*) ; accords masculin/féminin EBIOS | Une clé ne peut avoir qu'une traduction. |
| Nombres | `decimal_text` / `percent_text` (`number_format` de Django) à la place des virgules écrites à la main | « 1,00 » s'affichait en anglais ; l'espace avant « % » devient insécable partout (typographie française). |
| Catalogue | `.po` et `.mo` versionnés ; anglais britannique (*organisation*, *CISO* pour RSSI, vocabulaire EBIOS RM de l'ANSSI en anglais) | L'application tourne en anglais sans installer gettext ; seul le traducteur en a besoin. |
| Garde-fou | Test de complétude du `.po` (aucune entrée vide ni floue) ; `msgfmt --check` sur les variables | Un texte ajouté sans traduction est signalé par la suite de tests. |
| Défauts corrigés au passage | Lien « Atelier 5 » du registre d'une étude MEHARI (page 404, depuis l'étape 12) ; libellés courts du radar (découpage sur « ou » propre au français) ; « N° » et `__str__` de modèles non marqués | Trouvés par l'exploration automatique des 240 pages en anglais. |
| Livrables (17d) | Rédigés dans la langue ACTIVE de la personne qui exporte : textes, dates (« at »), montants (« €12,500.00 »), pourcentages, nom de fichier (`risk-register-…`) ; données et intitulés des référentiels inchangés | Le document est lu par celui qui l'a demandé ; la trace au journal (`livrable`, `format`) reste en langue de référence. |
| Langue déclarée dans le fichier | PDF : `/Lang` (`fr-FR`, `en-GB`) ; Word : propriété `language` et langue du style de base | Lecteurs d'écran et correction orthographique (WCAG 3.1.1). |
| SoA exportée en anglais | Le contenu figé enregistre des codes : seuls leurs libellés changent, l'empreinte SHA-256 reste vérifiable | Une traduction ne doit pas invalider une preuve signée. |
| Montants | `amount_text` : milliers toujours séparés ; espace insécable en français (fpdf2 l'écrit comme une espace, sans coupure) | Le montant ne se coupe pas en fin de ligne ; caractère présent dans les polices standard du PDF. |
| Oracle (2026-12-05) | Migration `accounts.0003` (préférence de langue, colonne avec valeur par défaut) appliquée à la base Oracle de développement ; suite complète exécutée sur Oracle : 1505 tests réussis | Même garantie qu'à l'étape 9 : les deux bases restent équivalentes. |

### Étape 18a — système de design et nouvelle structure (2026-12-05)

Maquette validée : `docs/maquettes/refonte-v2-tableau-de-bord.html`. Guide :
`docs/apprentissage/29-systeme-de-design.md`.

| Sujet | Décision | Raison |
|-------|----------|--------|
| Jetons | Anciens noms `--color-*` conservés, nouvelles valeurs ; jetons ajoutés (surfaces, survol, sélection, focus, niveaux de risque, radar) ; plus aucune couleur en dur dans les styles des modules | Toutes les pages adoptent le nouveau style sans modifier leurs gabarits. |
| Thème sombre | `data-theme` sur `<html>` ; choix mémorisé (`localStorage`), sinon préférence du système | Les jetons sont redéfinis, pas les composants. |
| Initialisation du thème | `static/js/theme-init.js`, bloquant, avant la feuille de style | Évite l'éclair blanc ; aucun script en ligne (CSP stricte, `test_aucun_script_en_ligne`). |
| Structure | Menu latéral : carte de l'organisation, groupes Pilotage / Risques / Conformité et audit / Administration, menu du compte (`<details>` natif) ; barre du haut : contexte, langue, thème | Navigation par domaine, comme les grandes applications de gestion. |
| Liens selon le rôle | Membres et Journal d'audit affichés selon la permission | Confort uniquement : chaque vue vérifie la permission côté serveur. |
| Mobile (≤ 60 rem) | Sans JavaScript : menu empilé ; avec : panneau coulissant (`aria-expanded`, focus déplacé, `Échap`, fond cliquable) | Amélioration progressive, WCAG 2.1.1 et 2.4.3. |
| Icônes | Sprite SVG interne (`templates/includes/icons.html`), `aria-hidden` | Aucune dépendance ni requête externe. |
| Police | Pile système (« Inter » si installée, sinon Segoe UI) | Inter n'est pas embarquée : son téléchargement demande l'accord de l'utilisateur. |
| Nom affiché | « GRC-HUB » (provisoire) dans l'interface ; émetteur TOTP et préfixe des e-mails inchangés | Changer l'émetteur TOTP oblige à reconfigurer les applications d'authentification. |
| Contraste | Calculé dans les deux thèmes : texte ≥ 4,5:1, bordures de champ et focus ≥ 3:1 | WCAG 1.4.3 et 1.4.11. |
| Cache des fichiers statiques | Pas de suffixe de version (pas de `ManifestStaticFilesStorage`) | Sans conséquence en développement ; à configurer avant tout déploiement (sinon l'ancienne feuille reste en cache). |

### Étape 18b — tableau de bord orienté action (2026-12-05)

Guide : `docs/apprentissage/30-tableau-de-bord-pilotage.md`.

| Sujet | Décision | Raison |
|-------|----------|--------|
| Chiffres clés | Quatre indicateurs (risques au-dessus du seuil non acceptés, mesures en retard, conformité ISO/IEC 27001, non-conformités non closes) repris de `indicators.collect.compute`, évolution par rapport au dernier relevé | Source unique : le tableau de bord et la page « Indicateurs » ne peuvent pas diverger. |
| Courbe de tendance | SVG calculé côté serveur (`dashboard/kpis.py`) sur les 5 derniers relevés + la valeur actuelle ; décorative, valeurs écrites en texte masqué | CSP stricte (aucun script ni style en ligne) ; WCAG 1.1.1. Coordonnées passées en texte (la localisation écrirait « 92,5 »). |
| « À traiter » | Mesures en retard, non-conformités non closes, revues en retard ou à prévoir, acceptations à réexaminer, évaluations incomplètes ; triés par urgence puis date ; 8 affichés, nombre réel indiqué | Reprend des états déjà calculés (aucune règle nouvelle) ; une liste tronquée ne doit pas masquer le reste. |
| Échéancier | Échéances des 90 prochains jours : mesures ouvertes, revues, réexamen des acceptations en vigueur, début et fin des campagnes d'audit ; 6 affichées | Les échéances dépassées sont dans « À traiter », pas en double. |
| Activité récente | 6 derniers événements du journal de l'organisation, sans connexions (`auth.*`, `mfa.*`) ; seulement si le rôle a `audit.view` (RSSI, auditeur) | Le journal est réservé à ces rôles ; les autres ne reçoivent pas les données. |
| Code | `selectors.py` (lectures filtrées par organisation), `kpis.py` et `attention.py` (fonctions pures) | Testable sans base ; séparation lecture / mise en forme. |
| Requêtes | 29 pour un lecteur (mesuré), davantage pour le RSSI et l'auditeur (fil d'activité) ; constantes quel que soit le volume ; plafond de test 35 | Le calcul des indicateurs est réutilisé tel quel plutôt que dupliqué. |
| Détail conservé | Matrices, répartition par niveau et par statut, taux par évaluation, revues, non-conformités : présentés en cartes sous la synthèse | EF-50 inchangée (CA1 à CA4). |
| Avatar | Propriété `User.initials` (le modèle a `full_name`, pas de prénom/nom séparés) | Corrige l'avatar vide de l'étape 18a. |

### Étape 18c — recherche globale et palette Ctrl K (2026-12-05)

Guide : `docs/apprentissage/31-palette-de-recherche.md`.

| Sujet | Décision | Raison |
|-------|----------|--------|
| Module | Application `apps/search` : `search.py` (sources et règles), une vue `org/<id>/recherche/` | Recherche transversale, sans dépendance des autres modules vers elle. |
| Côté serveur | Résultats calculés à chaque recherche (htmx, 200 ms après la dernière frappe) | La page ne contient aucune donnée cachée ; les droits ne sont jamais vérifiés dans le navigateur. |
| Droits | Organisation de l'URL vérifiée (`OrganizationAccessMixin`) ; chaque source et chaque page déclarent la permission nécessaire pour ouvrir le résultat | Refus par défaut : un rôle ne découvre pas ce qu'il ne peut pas ouvrir. |
| Sources | Pages du menu, études, risques (intitulé ou `R<n>`), mesures (`M<n>`), évaluations (nom ou référentiel), campagnes, constats (`C<n>`) ; éléments archivés exclus | Couvre les objets qu'on cite par leur référence en réunion. |
| Entrées | Texte normalisé et limité à 100 caractères ; objets à partir de 2 caractères ; 5 résultats par source ; requêtes paramétrées (ORM) ; affichage échappé | Injection SQL, XSS et réponses volumineuses écartées. |
| Réponses | `HX-Request` : fragment ; sinon page complète ; `Vary: HX-Request` et `Cache-Control: no-cache, no-store` | Amélioration progressive ; aucun résultat conservé en cache. |
| Interface | `<dialog>` natif (`showModal`), motif ARIA combobox + listbox, `aria-activedescendant`, nombre de résultats annoncé (`aria-live`) | Focus piégé, `Échap`, fond inerte sans code ; WCAG 2.1.1, 4.1.2, 4.1.3. |
| Raccourci | `Ctrl K` / `⌘ K` (raccourci du navigateur neutralisé sur nos pages) ; bouton dans le menu latéral et, sur petit écran, dans la barre du haut | Convention des applications de gestion ; reste utilisable sans clavier. |
| Pages | Comparaison sans accents ni majuscules (« conformite » trouve « Conformité ») | Saisie rapide. |
| Limite | Pour les objets, `icontains` respecte les accents (SQLite et Oracle) | Une recherche insensible aux accents demanderait une colonne normalisée ou un index plein texte : à prévoir si le besoin apparaît. |

### Étape 19a — assistant méthodologique, contrôles des ateliers 1 et 2 (2026-12-07)

Guide : `docs/apprentissage/34-assistant-methodologique.md`. Exigences : EF-100, EF-101, EF-103, RM-16.

| Sujet | Décision | Raison |
|-------|----------|--------|
| Activation | Champ `User.assistant_checks` (faux par défaut), bascule `POST /assistant/` depuis le menu du compte ; valeur `0` ou `1` seulement, sinon 400 ; retour par `safe_next` (pas de redirection ouverte) | Choix personnel : un expert n'est pas gêné, un débutant l'active. Formulaire POST avec jeton CSRF : un lien ne peut pas changer le réglage. |
| Module | Application `apps/assistant` ; `checks.py` contient des fonctions pures `règle(contenu) -> [Finding]` regroupées dans `RULES` par atelier | Testables sans base ; ajouter une règle ne touche pas aux pages. EBIOS RM n'importe que `RULES` et `workshop_findings`. |
| Données | Les règles lisent le contexte déjà chargé par la page de l'atelier ; même nombre de requêtes avec ou sans assistant (testé) | Aucun coût caché ; aucune donnée d'une autre organisation n'est lue. |
| Niveaux | « À corriger », « À vérifier », « Conseil », triés du plus grave au moins grave ; chaque constat a un code stable (`EB1-IMPACTS`…) | Hiérarchie lisible ; codes utiles pour la documentation et les tests. |
| Non bloquant | Le panneau signale, n'empêche aucune saisie ni validation | RM-16 : l'analyste reste responsable de son jugement. |
| Lien de correction | Affiché seulement si le rôle peut modifier l'étude et que l'étude est modifiable | Les droits restent vérifiés par la vue de modification ; le lien évite seulement un aller-retour inutile. |
| Ateliers sans règles | Pas de panneau sur les ateliers 3 à 5 (étape 19b) | « Aucune incohérence » laisserait croire que l'atelier a été contrôlé. |
| Menace interne | La règle `EB2-INSIDER` considère « Interne malveillant » et « Vengeur » comme internes | Constaté en vérification visuelle : un « employé mécontent » classé Vengeur déclenchait un faux constat. |
| Seuils | Justification courte < 40 caractères ; pertinence haute ≥ 9/12, faible < 5/12 ; « tout retenu » à partir de 4 couples | Choix de conception, regroupés en constantes en tête de `checks.py`. |
| Mise à jour de la base | Le lanceur `Demarrer-GRC-HUB.bat` exécute `migrate` avant de démarrer ; en cas d'échec, le serveur ne démarre pas | La nouvelle colonne doit exister dans la base réelle ; mieux vaut un message clair qu'une page en erreur. |

### Étape 19b — assistant : ateliers 3 à 5, MEHARI, traitement, contrôle de l'étude (2026-12-07)

Guide : `docs/apprentissage/34-assistant-methodologique.md` (§ 7). Exigences : EF-101 CA2 à CA6.

| Sujet | Décision | Raison |
|-------|----------|--------|
| Découpage | `findings.py` (constat, niveaux), `rules_ebios.py`, `rules_mehari.py`, `rules_treatment.py` (règles pures), `checks.py` (moteur : panneaux, liens, rapport d'étude) | Un fichier par domaine ; le moteur est le seul à lire la base. |
| Liens de correction | `edit_url` choisit la page selon le type (élément EBIOS RM, risque, scénario MEHARI, mesure, exigence) et la permission (`study.edit` + étude modifiable, `treatment.edit`, `compliance.edit`) ; sinon pas de lien | Refus par défaut ; la page de modification revérifie les droits. |
| Panneaux | Ateliers 1 à 5 et page des scénarios MEHARI ; même nombre de requêtes avec ou sans assistant (testé) | L'atelier 4 charge en plus les biens supports de l'étude (une requête, avec ou sans assistant) ; l'atelier 5 charge le responsable des mesures par jointure. |
| Contrôle de l'étude | Page `etudes/<id>/controle/` : tous les constats triés par gravité, avec leur section ; relit les cinq ateliers (ou MEHARI et le registre) ; nombre de requêtes indépendant du volume (testé) | EF-101 CA2, EF-103 CA4. Assistant désactivé : la page propose de l'activer sans rien calculer. |
| Rappel avant validation | La page de confirmation affiche le nombre de points « à corriger » pour qui a activé l'assistant ; la validation reste possible (testé) | EF-101 CA6, RM-16. |
| SoA | Exigence ISO/IEC 27001 « non applicable » d'une évaluation active, reliée à une mesure qui couvre un risque de l'étude | Sous-requête sur la table de liaison plutôt que `distinct()` (Oracle refuse `DISTINCT` sur les longs textes). |
| Écart CA3 | « Scénario sans chemin d'attaque » : le champ est obligatoire ; la règle signale un chemin très bref (< 40 caractères) | Une règle qui ne se déclenche jamais n'aide personne. |
| Écart CA4 | « Mesure efficace sans description » : déjà refusée par le service MEHARI ; la règle signale une description très brève | Même raison. |
| Écart CA5 | « Mesure sans responsable ou sans échéance » : champs obligatoires ; la règle signale un responsable qui n'est plus membre actif, et les mesures en retard | Vérifie ce que la base ne garantit pas. |
| Mesures contrôlées | Celles qui couvrent un risque de l'étude (non archivées), signalées une seule fois | Le plan de traitement est commun à l'organisation ; la page d'étude reste centrée sur l'étude. |

### Étape 19c — assistant : profil de contexte et catalogue de suggestions (2026-12-07)

Guide : `docs/apprentissage/34-assistant-methodologique.md` (§ 8). Exigences : EF-100 CA2, EF-102 CA1, CA6, CA7.

| Sujet | Décision | Raison |
|-------|----------|--------|
| Interrupteur | Champ `assistant_suggestions` (utilisateur, désactivé par défaut) ; `SetAssistantView` accepte `checks` **ou** `suggestions`, un seul à la fois, valeur `0`/`1`, sinon 400 | Deux choix indépendants (EF-100 CA2) ; liste blanche des paramètres. |
| Profil | Modèle `assistant.StudyContext` (un pour un avec l'étude, `PROTECT`) : secteur (choix contrôlé par contrainte), types de SI et données (listes de codes en JSON), exposition à Internet | Le noyau ne connaît pas l'assistant (ADR-002). Les listes sont normalisées par le service (codes connus, sans doublon, ordre des choix) : comparaison et audit stables, portable sur Oracle. |
| Statut NIS2 | Lu sur l'organisation, jamais copié dans le profil | Une seule source de vérité. |
| Écriture | `services.update_context` : `lock_editable_study(method=None)` (droit `study.edit`, étude relue et verrouillée, refus si figée ou archivée), audit `study.context_updated` avec les seuls champs modifiés, rien si aucun changement | Mêmes garanties qu'une saisie d'atelier. |
| Nouvelle version | `copy_context` enregistré par `register_version_copier` | Le contexte suit l'étude. |
| Catalogue | `catalogue.py` : données en code (`Suggestion` : cible, valeurs préremplissables, conditions, références ISO/IEC 27001 et NIS2) ; `suggest(profil, cible)` : une condition suffit, socle commun toujours proposé, tri par nombre de raisons | Versionné, relu, testé (EF-102 CA6). Textes rédigés par le projet, traduits en anglais. |
| Intégrité testée | Codes uniques ; champs autorisés (`PREFILLABLE`) et existants ; choix et longueurs valides ; chaque secteur et type de SI couvert ; références présentes dans les référentiels chargés | Une faute du catalogue casse un test, pas l'interface. |
| Page | `etudes/<id>/contexte/` : lecture pour tout membre (`study.view`), formulaire pour `study.edit` si l'étude est modifiable (le POST revérifie : 403 sinon) ; aperçu du nombre de suggestions par cible ; suggestions désactivées : explication et bouton d'activation, rien n'est calculé | EF-100 CA3, refus par défaut. Les URL de l'assistant sont regroupées sous `etudes/<id>/` (`controle/`, `contexte/`). |
