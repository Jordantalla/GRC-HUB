# Modèle de menace — Plateforme GRC (nom à définir)

> Statut : **brouillon v0.1** — à réviser à chaque évolution majeure.
> Dernière mise à jour : 2026-12-03.
> Méthode : **STRIDE** appliquée aux flux de données. Périmètre : version V1 décrite dans
> [`ARCHITECTURE.md`](ARCHITECTURE.md).

## 1. Pourquoi cette application est une cible

Une plateforme GRC concentre la **cartographie des faiblesses** d'une organisation :
biens critiques, scénarios d'attaque jugés vraisemblables, mesures non encore déployées,
non-conformités, prestataires les plus exposés. Pour un attaquant, c'est un plan d'attaque
prêt à l'emploi. La confidentialité et l'intégrité de ces données sont donc l'enjeu principal.

## 2. Biens à protéger

| ID | Bien | Besoin principal | Gravité en cas d'atteinte |
|----|------|------------------|---------------------------|
| B1 | Données d'études de risques (scénarios, vulnérabilités, parties prenantes) | Confidentialité | Critique |
| B2 | Plan de traitement et état de conformité (mesures non déployées) | Confidentialité, intégrité | Critique |
| B3 | Décisions formelles (acceptations de risque, validation de SoA) | Intégrité, traçabilité (non-répudiation) | Grave |
| B4 | Comptes et secrets d'authentification (mots de passe hachés, secrets TOTP, sessions) | Confidentialité, intégrité | Critique |
| B5 | Fichiers joints (V2 : preuves d'audit) | Confidentialité, intégrité | Grave |
| B6 | Journal d'audit | Intégrité, disponibilité | Grave |
| B7 | Secrets de configuration (`SECRET_KEY`, accès base) | Confidentialité | Critique |

## 3. Acteurs de la menace

| ID | Acteur | Accès | Motivation |
|----|--------|-------|------------|
| A1 | Attaquant externe anonyme | Internet (si déployée) | Vol de données, prise de contrôle de comptes |
| A2 | Membre légitime d'une organisation **X** | Compte valide | Curiosité, espionnage d'une organisation **Y** (cloisonnement) |
| A3 | Utilisateur à rôle limité (lecteur, contributeur) | Compte valide | Élévation de privilèges, falsification (ex. accepter un risque) |
| A4 | Administrateur de plateforme malveillant ou compromis | Accès d'administration | Accès au contenu des organisations |
| A5 | Dépendance compromise (chaîne d'approvisionnement) | Code exécuté côté serveur ou navigateur | Exfiltration, porte dérobée |

## 4. Frontières de confiance et points d'entrée

```mermaid
flowchart LR
    subgraph Internet["Zone non fiable"]
        B[Navigateur]
    end
    subgraph App["Serveur applicatif"]
        D[Django]
        FS[(Fichiers)]
    end
    subgraph Data["Zone données"]
        DB[(Base de données)]
    end
    B -- "FT1 : HTTPS" --> D
    D -- "FT2" --> DB
    D -- "FT2" --> FS
    REF[referentials/*.json] -- "FT3 : import" --> D
```

| Frontière | Points d'entrée |
|-----------|-----------------|
| FT1 — Navigateur ↔ serveur | Formulaires, paramètres d'URL (UUID), requêtes HTMX, connexion / MFA / réinitialisation, envoi de fichiers (V2), interface d'administration Django |
| FT2 — Serveur ↔ stockage | ORM, système de fichiers |
| FT3 — Fichiers de référentiels ↔ application | Commande d'import (contenu considéré comme non fiable : validé par schéma) |

## 5. Analyse STRIDE

Échelle : **Vraisemblance** et **Impact** de 1 (faible) à 4 (très élevé), évalués **avant**
mesures. Les mesures renvoient aux exigences `ENF-SEC-*` de `REQUIREMENTS.md`.

### 5.1 Usurpation d'identité (Spoofing)

| ID | Menace | V | I | Mesures |
|----|--------|---|---|---------|
| S1 | Attaque par force brute ou bourrage d'identifiants sur la connexion | 3 | 4 | Limitation des tentatives (allauth), politique de mot de passe + liste de mots de passe courants, MFA TOTP (obligatoire pour RSSI), messages d'erreur génériques. |
| S2 | Détournement de session (vol de cookie) | 2 | 4 | Cookies `Secure`, `HttpOnly`, `SameSite=Lax` ; rotation de la session à la connexion ; expiration d'inactivité ; CSP contre l'injection de script. |
| S3 | Abus de la réinitialisation de mot de passe (énumération, jeton réutilisable) | 2 | 3 | Réponse identique que l'adresse existe ou non ; jeton à usage unique et durée limitée (mécanisme Django/allauth). |
| S4 | Contournement du MFA via la page de connexion native de l'administration Django | 2 | 4 | Page remplacée par la connexion allauth (`secure_admin_login`). Testé. |
| S5 | Vol de la base → génération de codes TOTP valides (secrets stockés en clair par défaut dans allauth) | 2 | 4 | Secrets TOTP et graines des codes de récupération chiffrés (Fernet), clé hors base (`MFA_ENCRYPTION_KEY`). Testé et vérifié en base. |

### 5.2 Falsification (Tampering)

| ID | Menace | V | I | Mesures |
|----|--------|---|---|---------|
| T1 | Modification de données d'une autre organisation via un UUID forgé (IDOR) | 3 | 4 | Sélecteurs filtrés par organisation, réponse 404, tests d'accès inter-organisation sur chaque vue (ADR-003). Éléments d'atelier cherchés dans l'étude ET l'organisation de l'URL ; relations entre éléments limitées à la même étude (formulaires et services), y compris couples SR/OV, événements redoutés et parties prenantes d'un scénario stratégique, scénarios stratégiques et biens supports d'un scénario opérationnel. Un risque est cherché dans l'étude ET l'organisation de l'URL (404 sinon). Plan de traitement : mesures cherchées par organisation (404), responsables et risques proposés et acceptés uniquement dans l'organisation (identifiant forgé refusé par le formulaire ET le service). Conformité : évaluation cherchée dans l'organisation, puis la ligne dans l'évaluation (404) ; mesures associées limitées à l'organisation (refus du formulaire ET du service). |
| T2 | Contributeur qui modifie un risque ou accepte un risque (élévation verticale) | 3 | 4 | Permission déclarée par vue, refus par défaut, vérification côté serveur ; champs non autorisés exclus des formulaires (pas d'affectation massive). Seuils de la cartographie modifiables uniquement par les rôles d'édition, sur une étude non figée, avec trace d'audit. Registre des risques : mise à jour (créations, retraits) uniquement par POST explicite d'un rôle d'édition, plan affiché avant, une trace d'audit listant chaque risque créé, mis à jour ou retiré ; décisions sur un risque limitées à une liste blanche (gravité et niveaux jamais saisis), acceptation justifiée, contrôles en base (cotations, résiduel complet). Un contributeur ne met à jour **que** l'avancement des mesures dont il est responsable (3 champs, contrôle de propriété dans le service et la vue) ; la définition des mesures est réservée au RSSI et au risk manager. Acceptation formelle d'un risque : RSSI seul (permission `risk.accept`, double authentification obligatoire), contrôlée par la vue et le service. |
| T3 | Falsification de requête intersite (CSRF), y compris via HTMX | 2 | 3 | Middleware CSRF Django, jeton dans l'en-tête HTMX, `SameSite`. |
| T4 | Modification d'une étude validée ou d'une SoA validée | 2 | 3 | États figés vérifiés dans la couche service (RM-8) après relecture verrouillée de l'étude ; validation réservée au RSSI et tracée ; contrainte SQL de cohérence de la validation ; SoA : validation réservée au RSSI (`soa.validate`), versions figées en ajout seul (code Python + déclencheurs SQL), empreinte SHA-256 recalculée à l'affichage et inscrite au journal d'audit chaîné. |
| T5 | Référentiel importé malformé ou piégé | 1 | 2 | Validation de la structure (version de schéma, https, identifiants uniques, longueurs), import en transaction unique (tout ou rien), aucune suppression silencieuse, commande réservée à l'administrateur système ; intitulés affichés avec l'échappement automatique des gabarits. |

### 5.3 Répudiation (Repudiation)

| ID | Menace | V | I | Mesures |
|----|--------|---|---|---------|
| R1 | Un RSSI conteste avoir accepté un risque | 2 | 3 | **Réalisé (étape 4b)** : `RiskAcceptance` en ajout seul (code Python + déclencheurs SQL), avec auteur, date, commentaire, date de revue et instantané de l'évaluation acceptée ; case de confirmation explicite ; trace dans le journal d'audit chaîné ; MFA obligatoire pour ce rôle. Un risque accepté n'est jamais supprimé (archivé si son scénario disparaît). |
| R3 | Effacement ou falsification du journal d'audit pour masquer une action | 2 | 4 | Ajout seul (code + déclencheurs SQL), chaînage HMAC avec clé hors base, écriture dans la transaction métier (*fail closed*), commande `verify_audit_log` avec ancre `--min-sequence`. Testé, y compris par mutation. |
| R2 | Modification silencieuse d'une évaluation | 2 | 2 | Historique par objet (`django-simple-history`) avec auteur et date. |

### 5.4 Divulgation d'informations (Information disclosure)

| ID | Menace | V | I | Mesures |
|----|--------|---|---|---------|
| I1 | Lecture des données d'une autre organisation (IDOR en lecture, listes non filtrées, recherche, exports) | 3 | 4 | Identique à T1 ; tests sur listes, filtres, exports et tableaux de bord. |
| I2 | Fuite d'informations techniques par les pages d'erreur | 2 | 2 | `DEBUG=False` hors dev, pages d'erreur personnalisées, démarrage refusé si configuration de production incomplète. |
| I3 | Injection de script (XSS) stockée dans un champ libre (description de scénario, commentaire) | 3 | 4 | Échappement automatique des gabarits, interdiction de `|safe` sur des données utilisateur, CSP stricte (pas de script en ligne), bibliothèques JS servies localement. La cartographie SVG est produite côté serveur avec les mêmes gabarits échappés (noms des parties prenantes dans `<title>`), sans script ni style en ligne. |
| I4 | Secrets commis dans le dépôt | 2 | 4 | `.env` exclu de Git, `.env.example` sans valeur réelle, revue avant chaque commit. |
| I5 | Administrateur de plateforme consultant le contenu des organisations (A4) | 2 | 3 | L'administrateur gère comptes et organisations mais n'est pas membre par défaut ; interface d'administration Django limitée aux modèles techniques et protégée par MFA. Risque résiduel accepté (voir §7). |
| I6 | Exposition de données personnelles inutiles | 2 | 2 | Minimisation : nom, e-mail et rôle uniquement ; données de démonstration fictives. |
| I7 | Copie de pages sensibles conservée dans le navigateur (cache d'historique htmx dans le `localStorage`) | 2 | 3 | `historyCacheSize=0` : htmx ne stocke aucune page ; vérifié par un test. |

### 5.5 Déni de service (Denial of service)

| ID | Menace | V | I | Mesures |
|----|--------|---|---|---------|
| D1 | Requêtes coûteuses (listes non paginées, calculs répétés) | 2 | 2 | Pagination, requêtes optimisées (`select_related`), valeurs dérivées stockées. |
| D2 | Envoi de fichiers volumineux ou piégés (V2) | 2 | 2 | Étape 8b : 10 Mo au plus, type réel contrôlé sur le contenu (liste blanche, macros refusées, nombre d'entrées des archives borné, rien n'est décompressé), stockage privé sous nom aléatoire, téléchargement en pièce jointe avec CSP `sandbox`. Limite de taille de la requête à poser aussi au serveur web (RR12). |
| D3 | Saturation de la connexion | 2 | 2 | Limitation des tentatives ; en production, limitation de débit au niveau du proxy. |

### 5.6 Élévation de privilèges (Elevation of privilege)

| ID | Menace | V | I | Mesures |
|----|--------|---|---|---------|
| E1 | Un RSSI d'une organisation s'attribue un rôle dans une autre | 2 | 4 | Gestion des membres limitée à l'organisation courante ; tests dédiés. |
| E2 | Un membre se promeut lui-même RSSI | 2 | 4 | Un utilisateur ne peut pas modifier son propre rôle ; le dernier RSSI d'une organisation ne peut pas être retiré. |
| E3 | Exécution de code via une dépendance compromise (A5) | 1 | 4 | Dépendances minimales et épinglées, `pip-audit`, aucune ressource JS chargée depuis un CDN, revue des mises à jour. htmx : fichier local, empreinte SRI vérifiée par le navigateur et par un test automatisé. |
| E4 | Injection SQL | 1 | 4 | ORM exclusivement ; aucune requête SQL brute construite par concaténation. |
| E5 | Un même acteur choisit les actions correctives d'une non-conformité puis la déclare close (conflit d'intérêts) | 2 | 3 | Étape 8c : définition par `treatment.edit` (RSSI, risk manager), clôture par `audits.manage` (auditeur, RSSI) ; clôture conditionnée à la réalisation des mesures (RM-12) et tracée. Le RSSI cumule les deux droits par construction (risque accepté, chaque action est journalisée). |

## 6. Synthèse des risques prioritaires

Risques de vraisemblance × impact ≥ 12 avant mesures — à couvrir **en priorité** par des tests
automatisés :

| Rang | ID | Menace | Mesure principale |
|------|----|--------|-------------------|
| 1 | T1 / I1 | Accès inter-organisation (IDOR) | Cloisonnement + tests systématiques |
| 2 | T2 | Élévation verticale de privilèges | Permissions déclaratives, refus par défaut |
| 3 | S1 | Compromission de compte par force brute | Limitation + MFA |
| 4 | I3 | XSS stockée | Échappement + CSP |

## 7. Risques résiduels et hypothèses

| ID | Risque résiduel / hypothèse | Décision |
|----|-----------------------------|----------|
| RR1 | Un administrateur disposant d'un accès direct au serveur ou à la base peut lire toutes les données (pas de chiffrement de bout en bout). | Accepté pour un projet de portfolio ; chiffrement au repos de la base à prévoir en déploiement réel. |
| RR2 | La sécurité en production dépend de l'hébergement (TLS, proxy, sauvegardes, correctifs du système). | Hors périmètre V1 ; traité dans `DEPLOYMENT.md` en V3. |
| RR3 | MFA facultatif pour les rôles autres que RSSI et Auditeur. | Accepté ; MFA obligatoire pour l'auditeur depuis l'étape 8a ; configurable par organisation plus tard en V2. |
| H1 | L'application de démonstration ne contient que des données fictives. | Hypothèse de départ. Jeu `load_demo` (étape 7) : domaine `.test`, noms « Démo » ; commande refusée hors développement. |
| RR11 | Les mots de passe des comptes de démonstration sont stockés en clair dans un fichier local. | Accepté en développement : fichier ignoré par git, créé avec des droits restreints, jamais écrasé ; commande refusée si `DEBUG=False`. |
| RR4 | Perte de `MFA_ENCRYPTION_KEY` = secrets MFA illisibles (les utilisateurs doivent réactiver leur MFA). | Accepté ; la clé doit être sauvegardée avec les autres secrets, séparément de la base. |
| ~~RR5~~ | ~~Journal d'audit non implémenté~~ | Traité à l'étape 2a. |
| RR6 | Troncature des derniers événements du journal non détectable sans ancre externe. | Accepté : relever le dernier maillon hors plateforme ; automatisation prévue en V3. |
| RR7 | Un détenteur simultané de l'accès à la base ET de la clé HMAC peut réécrire le journal. | Accepté : séparer la garde de la clé ; export vers un SIEM en V3. |
| RR8 | Adresses IP (données personnelles) conservées sans durée limite. | À traiter : politique de conservation à définir. |
| RR9 | Mise à jour de htmx manuelle (pas de gestionnaire de paquets JS, donc pas d'alerte automatique de vulnérabilité). | Accepté : surveiller les publications de sécurité de htmx ; procédure dans `static/js/vendor/README.md`. |
| RR12 | Django ne plafonne pas la taille des fichiers reçus avant de les écrire en fichier temporaire : la limite de 10 Mo est vérifiée après réception. | À traiter au déploiement (V3) : `client_max_body_size` (ou équivalent) sur le serveur web. |
| RR13 | Fichier de preuve orphelin si la transaction de la requête est annulée après le dépôt (cas rare : le service efface le fichier si son propre enregistrement échoue). | Accepté : aucune exposition (dossier privé, nom aléatoire) ; commande de nettoyage à prévoir. |
| RR14 | Les preuves sont stockées en clair sur le disque du serveur. | Accepté pour le portfolio (même hypothèse que RR1) ; chiffrement du volume et sauvegarde de `PRIVATE_MEDIA_ROOT` avec la base en production. |
| RR15 | Sous Oracle, le propriétaire des tables peut vider le journal d'audit, la SoA validée ou les acceptations par `TRUNCATE` (commande DDL que les déclencheurs ne bloquent pas). | À traiter au déploiement (V3) : l'application se connecte avec un compte qui n'est PAS propriétaire des tables (droits `SELECT`/`INSERT`/`UPDATE`/`DELETE` seulement) ; la troncature reste détectable par l'ancre (RR6). |
| RR10 | Le gel d'une étude validée est appliqué par l'application, pas par la base : un accès direct en écriture à la base peut le contourner. | Accepté (même hypothèse que RR1) ; toute modification passant par l'application est tracée. |

## 8. Vérification

- Tests automatisés : accès refusé inter-organisation et par rôle pour **chaque** vue métier.
- `python manage.py check --deploy` sans avertissement en configuration `prod`.
- `python manage.py verify_audit_log` : journal intègre.
- `bandit` et `pip-audit` sans problème de sévérité élevée.
- Revue manuelle : recherche de `|safe`, `mark_safe`, `raw(`, `extra(` et `csrf_exempt` dans le code.

Ce document ne constitue pas une certification de sécurité ; il sera révisé à chaque version.
