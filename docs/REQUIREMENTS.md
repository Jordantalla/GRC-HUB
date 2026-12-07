# Exigences — Plateforme GRC (nom à définir)

> Statut : **brouillon v0.1** — à valider avant implémentation.
> Dernière mise à jour : 2026-12-03.

## 1. Contexte et objectifs

Application web de **gouvernance, gestion des risques et conformité (GRC)** destinée à des
organisations qui doivent analyser leurs risques cyber, les traiter et démontrer leur
conformité à des référentiels de sécurité.

Projet de portfolio (Master 2 Management de la cybersécurité). Il doit démontrer :

- la maîtrise des méthodes d'appréciation des risques **EBIOS Risk Manager** (ANSSI) et **MEHARI** (CLUSIF) ;
- la compréhension de l'articulation entre **ISO 31000**, **ISO/IEC 27005**, **ISO/IEC 27001**, **ISO/IEC 27002** et la directive **NIS2** ;
- la capacité à concevoir une application **sécurisée par conception**, ergonomique et maintenable.

### Objectifs mesurables

| ID | Objectif |
|----|----------|
| OBJ-1 | Conduire une étude EBIOS RM complète (ateliers 1 à 5) sans quitter l'application. |
| OBJ-2 | Produire un plan de traitement des risques avec risques résiduels et acceptation formelle. |
| OBJ-3 | Évaluer la conformité à l'annexe A de l'ISO 27001 et à l'article 21 de NIS2, et produire une déclaration d'applicabilité (SoA). |
| OBJ-4 | Permettre à un visiteur (recruteur) de comprendre la valeur de l'outil en moins de 2 minutes grâce aux données de démonstration. |

## 2. Rôle des référentiels dans l'application

| Référentiel | Nature | Usage dans l'application |
|-------------|--------|--------------------------|
| ISO 31000:2018 | Principes et lignes directrices du management du risque (tous risques) | Cadre méthodologique : structure du processus (contexte → appréciation → traitement → suivi). |
| ISO/IEC 27005:2022 | Gestion des risques liés à la sécurité de l'information | Cadre du processus de risque cyber ; EBIOS RM et MEHARI en sont des mises en œuvre compatibles. |
| ISO/IEC 27001:2022 | Exigences d'un SMSI (certifiable) | Catalogue d'exigences : clauses 4 à 10 + annexe A (93 mesures). Base de la SoA. |
| ISO/IEC 27002:2022 | Recommandations de mise en œuvre des mesures | Aide à la mise en œuvre des mesures de l'annexe A (mêmes identifiants). |
| NIS2 — Directive (UE) 2022/2555 | Obligation légale pour les entités essentielles et importantes | Catalogue d'exigences : art. 20 (gouvernance), art. 21 §2 a) à j) (mesures), art. 23 (notification). |
| EBIOS Risk Manager (ANSSI) | Méthode d'appréciation et de traitement des risques par scénarios | Module guidé en 5 ateliers. |
| MEHARI (CLUSIF) | Méthode d'analyse des risques fondée sur l'audit des services de sécurité | Module V2 : potentialité × impact → gravité. |

### Contrainte de propriété intellectuelle (bloquante)

- **RM-PI-1** — Le texte des normes ISO est protégé. L'application ne contient **que** les
  identifiants (ex. `A.5.15`) et des **intitulés reformulés** par l'auteur. Aucune reproduction
  du texte normatif.
- **RM-PI-2** — L'utilisateur peut saisir ou importer le texte officiel pour son propre usage,
  sous sa responsabilité ; ce contenu n'est jamais versionné dans le dépôt.
- **RM-PI-3** — Le texte de NIS2 (droit de l'Union) peut être repris. Les licences de diffusion
  du guide EBIOS RM et de la base de connaissances MEHARI seront **vérifiées avant** toute
  intégration de leurs contenus. *(Étape 12 : licence de la base MEHARI non confirmée ; le
  module ne reprend que les principes de la méthode, sans scénarios, questionnaires ni grilles
  du CLUSIF.)*

## 3. Utilisateurs et rôles

Les rôles sont attribués **par organisation** (un même utilisateur peut avoir des rôles
différents dans deux organisations).

| Rôle | Description |
|------|-------------|
| Administrateur de plateforme | Gère les comptes et les organisations. N'accède pas au contenu métier des organisations par défaut. |
| Responsable (RSSI) | Pilote l'organisation : gère les membres, valide les études, **accepte les risques résiduels**, signe la SoA. |
| Risk manager | Crée et conduit les études de risques, propose les traitements, évalue la conformité. |
| Contributeur | Propriétaire d'actions : met à jour l'avancement des mesures qui lui sont assignées. |
| Auditeur (V2) | Conduit des audits, enregistre preuves et constats ; lecture seule sur le reste. Double authentification obligatoire (accès aux preuves). |
| Lecteur | Consultation seule (direction, observateur). |

### Matrice de permissions (V1)

| Action | RSSI | Risk manager | Contributeur | Lecteur |
|--------|:----:|:------------:|:------------:|:-------:|
| Gérer les membres de l'organisation | ✅ | — | — | — |
| Créer / modifier une étude de risques | ✅ | ✅ | — | — |
| Consulter les études | ✅ | ✅ | ✅ | ✅ |
| Définir un plan de traitement | ✅ | ✅ | — | — |
| Mettre à jour une action qui lui est assignée | ✅ | ✅ | ✅ | — |
| Accepter un risque résiduel | ✅ | — | — | — |
| Évaluer la conformité | ✅ | ✅ | — | — |
| Valider une étude de risques (la figer) | ✅ | — | — | — |
| Valider la SoA | ✅ | — | — | — |
| Exporter les livrables | ✅ | ✅ | — | ✅ |
| Exporter le rapport d'une campagne d'audit (V3, EF-81 ; l'auditeur aussi) | ✅ | ✅ | — | ✅ |
| Enregistrer la revue périodique d'une étude (V3, EF-90) | ✅ | — | — | — |
| Enregistrer le relevé mensuel des indicateurs (V3, EF-91) | ✅ | ✅ | — | — |
| Consulter le journal d'audit de l'organisation | ✅ | — | — | — |

Principe : **refus par défaut** ; toute action non listée est interdite.

> **Auditeur (V2)** : gère les audits et consulte tout le reste en lecture seule, **journal
> d'audit compris** (EF-70 CA4, décision R3 de la recette V2, étape 10).

## 4. Découpage en versions

| Version | Contenu |
|---------|---------|
| **V1 (MVP)** | Comptes, rôles, organisations ; noyau commun des risques ; EBIOS RM (5 ateliers) ; plan de traitement ; conformité ISO 27001 (annexe A) + NIS2 art. 21 ; SoA ; tableau de bord ; données de démonstration. |
| **V2** | MEHARI ; module d'audit (campagnes, preuves, constats, non-conformités) ; correspondances entre référentiels ; clauses 4 à 10 de l'ISO 27001. |
| **V3** | Exports PDF / Word des livrables ; pilotage ISO 31000 / 27005 (revue périodique, indicateurs) ; traduction anglaise ; déploiement en ligne. |

## 5. Exigences fonctionnelles — V1

Chaque exigence est accompagnée de critères d'acceptation vérifiables (CA).

### 5.1 Comptes et organisations

**EF-01 — Authentification**
- CA1 : un utilisateur se connecte avec e-mail + mot de passe.
- CA2 : l'authentification à deux facteurs (TOTP) est disponible ; elle est **obligatoire** pour le rôle RSSI.
- CA3 : après 5 échecs consécutifs, les tentatives sont ralenties / bloquées temporairement.
- CA4 : la réinitialisation du mot de passe ne révèle pas si l'adresse existe.

**EF-02 — Organisations et membres**
- CA1 : un RSSI invite un membre et lui attribue un rôle.
- CA2 : un utilisateur ne voit **que** les organisations dont il est membre.
- CA3 : toute tentative d'accès à un objet d'une autre organisation renvoie une erreur 404 (pas de fuite d'existence).
- CA4 : un utilisateur ne peut pas modifier son propre rôle ; le dernier RSSI actif d'une organisation ne peut pas être retiré ni rétrogradé.

### 5.2 Noyau commun des risques

**EF-10 — Étude de risques**
- CA1 : une étude a un nom, un périmètre, une méthode (EBIOS RM en V1), un statut (brouillon, en cours, validée), un indicateur d'archivage et des dates (création, modification, validation).
- CA2 : une étude validée n'est plus modifiable ; une nouvelle version peut être créée à partir d'elle.

**EF-11 — Échelles de cotation**
- CA1 : chaque étude possède une échelle de gravité (4 niveaux : G1 à G4) et une échelle de vraisemblance (V1 à V4), avec libellés et descriptions modifiables. En V1, le nombre de niveaux est fixé à 4 (voir ARCHITECTURE §12, étape 3a).
- CA2 : une matrice de risque (gravité × vraisemblance → niveau de risque) est configurable ; une matrice par défaut est fournie.

**EF-12 — Registre des risques**
- CA1 : chaque risque affiche sa gravité, sa vraisemblance, son niveau initial et son niveau résiduel.
- CA2 : le registre est filtrable (niveau, statut de traitement, propriétaire) et triable.

### 5.3 EBIOS Risk Manager

L'étude est présentée comme un **parcours guidé** : chaque atelier indique son objectif, les
données attendues et son état de complétude. L'utilisateur peut naviguer librement entre les
ateliers (la méthode est itérative).

**EF-20 — Atelier 1 : cadrage et socle de sécurité**
- CA1 : saisie des missions, **valeurs métier** (avec responsable) et **biens supports** (avec responsable), et liaison valeurs métier ↔ biens supports.
- CA2 : saisie des **événements redoutés** par valeur métier, avec impacts et gravité.
- CA3 : socle de sécurité : liste des référentiels applicables et de leurs écarts (lien avec le module conformité : à réaliser avec ce module). *(Mise en œuvre, recette V1 : un référentiel peut être relié à une évaluation de conformité, dont le taux et le nombre d'écarts s'affichent dans l'atelier 1.)*

**EF-21 — Atelier 2 : sources de risque**
- CA1 : saisie de sources de risque (SR) et d'objectifs visés (OV).
- CA2 : évaluation de chaque couple SR/OV (motivation, ressources, activité) et sélection des couples retenus, avec justification.

**EF-22 — Atelier 3 : scénarios stratégiques**
- CA1 : saisie des parties prenantes de l'écosystème et de leurs critères (dépendance, pénétration, maturité cyber, confiance).
- CA2 : calcul automatique du niveau de menace de chaque partie prenante et affichage d'une **cartographie de menace** (radar), avec seuils de zone (danger, contrôle, veille) configurables.
- CA3 : saisie de scénarios stratégiques (couple SR/OV → chemins d'attaque → événement redouté) ; la gravité est reprise de l'événement redouté.
- CA4 : saisie de mesures de sécurité sur l'écosystème et recalcul du niveau de menace résiduel.

**EF-23 — Atelier 4 : scénarios opérationnels**
- CA1 : pour chaque scénario stratégique, saisie d'un ou plusieurs scénarios opérationnels (modes opératoires, biens supports visés).
- CA2 : évaluation de la vraisemblance (V1 à V4) avec justification.

**EF-24 — Atelier 5 : traitement du risque**
- CA1 : génération de la synthèse des scénarios de risque, positionnés sur la matrice gravité × vraisemblance.
- CA2 : choix d'une stratégie de traitement par risque : réduire, transférer, éviter, accepter.
- CA3 : passage direct au plan de traitement (EF-30).

### 5.3 bis MEHARI

**EF-25 — Scénarios de risque MEHARI** *(V2, étape 12)*
- CA1 : la méthode d'une étude (EBIOS RM ou MEHARI) est choisie à sa création et ne change plus ; les pages et services d'une méthode refusent une étude de l'autre méthode.
- CA2 : un scénario MEHARI comporte un intitulé, un actif concerné, un critère atteint (disponibilité, intégrité, confidentialité), une **exposition naturelle** et un **impact intrinsèque** (1 à 4), l'efficacité (1 à 4, ou aucune) des mesures de dissuasion, prévention, confinement, palliation et récupération, et la description des mesures en place.
- CA3 : la **potentialité** (exposition réduite par la meilleure mesure de dissuasion ou de prévention) et l'**impact** (réduit par la meilleure mesure de confinement, palliation ou récupération) sont calculés : une mesure efficace retire un niveau, très efficace deux, jamais sous 1. Cette règle est une simplification de l'auteur : aucune grille de la base de connaissances MEHARI n'est reprise (RM-PI-3).
- CA4 : une mesure efficace ou très efficace doit être décrite (« mesures en place »).
- CA5 : chaque scénario alimente le registre commun (un risque par scénario ; impact → axe gravité, potentialité → axe vraisemblance de la matrice de l'étude) à chaque enregistrement ; les décisions saisies au registre (traitement, propriétaire, résiduel) sont conservées ; supprimer un scénario retire son risque, archivé s'il a été accepté formellement.
- CA6 : créations, modifications et suppressions sont tracées ; une nouvelle version d'étude copie les scénarios et les relie aux risques copiés.

### 5.4 Traitement des risques

**EF-30 — Mesures et plan de traitement**
- CA1 : une mesure a un titre, une description, un type (gouvernance, protection, défense, résilience), un responsable, une échéance, un coût estimé (optionnel), un statut (à faire, en cours, terminée, abandonnée) et un avancement.
- CA2 : une mesure peut couvrir plusieurs risques **et** plusieurs exigences de conformité.
- CA3 : un contributeur reçoit la liste de ses actions assignées.
- CA4 : les actions en retard sont signalées visuellement **et** textuellement (pas uniquement par la couleur).

**EF-31 — Risque résiduel et acceptation**
- CA1 : après traitement, le risk manager saisit la gravité et la vraisemblance résiduelles, avec justification.
- CA2 : seul un RSSI peut accepter un risque résiduel ; l'acceptation enregistre l'auteur, la date, le commentaire et une date de revue.
- CA3 : un risque résiduel au-dessus du seuil d'acceptation défini ne peut pas être accepté sans commentaire obligatoire.

### 5.5 Conformité

**EF-40 — Référentiels**
- CA1 : les référentiels ISO 27001 annexe A (93 mesures, 4 thèmes) et NIS2 art. 21 §2 a) à j) sont disponibles dès l'installation, sous forme d'identifiants + intitulés reformulés (RM-PI-1).
- CA2 : les référentiels sont versionnés (ex. ISO 27001:2022) ; une évaluation est rattachée à une version précise.

**EF-41 — Évaluation de conformité**
- CA1 : pour chaque exigence, l'utilisateur renseigne un statut (conforme, partiellement conforme, non conforme, non applicable, non évalué), un commentaire et les mesures associées.
- CA2 : le taux de conformité est calculé par référentiel et par thème ; les exigences « non applicables » sont exclues du calcul.
- CA3 : une exigence non conforme peut générer une mesure dans le plan de traitement en un clic.

**EF-42 — Déclaration d'applicabilité (SoA)**
- CA1 : pour chaque mesure de l'annexe A : applicable oui/non, justification d'inclusion ou d'exclusion, état de mise en œuvre.
- CA2 : une exclusion sans justification est refusée.
- CA3 : la SoA est validée par le RSSI ; la validation est horodatée et versionnée.

**EF-43 — Exigences du système de management (clauses 4 à 10 de l'ISO/IEC 27001)** *(V2, étape 10)*
- CA1 : le référentiel ISO/IEC 27001:2022 contient, avant l'annexe A, les exigences des clauses 4 à 10 (identifiants et intitulés reformulés, RM-PI-1), regroupées par clause et marquées « obligatoires ».
- CA2 : une exigence obligatoire ne peut pas être déclarée « non applicable » : le formulaire ne le propose pas et le service le refuse.
- CA3 : la SoA ne porte que sur l'annexe A ; évaluer une clause ne change ni ne bloque une SoA.
- CA4 : la page d'une évaluation affiche, en plus du taux global, le taux du système de management et celui des mesures de l'annexe A.
- CA5 : les évaluations ISO 27001 existantes reçoivent les clauses (« non évaluées ») à l'installation, sans modification des lignes déjà saisies ; les SoA déjà validées restent à jour.

**EF-44 — Correspondances entre référentiels (NIS2 ↔ ISO/IEC 27001)** *(V2, étape 11)*
- CA1 : chaque mesure de l'article 21 §2 de NIS2 est reliée aux exigences ISO/IEC 27001 correspondantes (clauses et annexe A), chargées à l'installation depuis `referentials/correspondances/` (identifiants seulement). Ces correspondances sont présentées comme **indicatives**, établies par l'auteur du projet.
- CA2 : sur une évaluation NIS2, l'utilisateur choisit une évaluation ISO 27001 active de **son** organisation ; chaque exigence affiche les statuts des exigences correspondantes et un statut suggéré (règle : « non applicable » ignorée ; aucune suggestion si une correspondance applicable n'est pas évaluée ; toutes conformes → conforme ; toutes non conformes → non conforme ; sinon partiellement conforme).
- CA3 : le RSSI ou le risk manager peut reprendre les suggestions en un clic ; seules les exigences **non évaluées** sont modifiées, jamais une saisie existante ; le commentaire indique l'origine du statut.
- CA4 : chaque reprise est tracée au journal d'audit ; une évaluation d'une autre organisation, archivée ou d'un référentiel sans correspondance est refusée.
- CA5 : le catalogue des référentiels affiche les correspondances de chaque exigence.

### 5.6 Tableau de bord

**EF-50 — Tableau de bord de l'organisation**
- CA1 : matrice des risques initiaux et résiduels côte à côte.
- CA2 : taux de conformité par référentiel.
- CA3 : avancement du plan de traitement (mesures par statut, mesures en retard).
- CA4 : chaque graphique dispose d'une alternative textuelle ou tabulaire (accessibilité).

### 5.7 Données de démonstration

**EF-60 — Jeu de démonstration**
- CA1 : une commande crée une organisation **fictive** (entité importante au sens de NIS2) avec une étude EBIOS RM complète, un plan de traitement et une évaluation de conformité.
- CA2 : comptes de démonstration pour chaque rôle ; leurs identifiants sont générés et documentés localement, jamais dans le dépôt.
- CA3 : aucune donnée réelle ni aucun nom d'organisation existante.

## 6. Exigences non fonctionnelles

### Sécurité (détail dans `THREAT_MODEL.md`)

| ID | Exigence |
|----|----------|
| ENF-SEC-1 | Autorisation vérifiée côté serveur sur chaque requête, filtrée par organisation (anti-IDOR). |
| ENF-SEC-2 | Mots de passe hachés avec Argon2 ; politique de mot de passe (longueur ≥ 12, vérification contre les mots de passe courants). |
| ENF-SEC-3 | Protection CSRF, échappement systématique des sorties, en-têtes de sécurité (CSP, HSTS en production, X-Frame-Options, Referrer-Policy). |
| ENF-SEC-4 | Journal d'audit des créations, modifications, suppressions, validations, acceptations de risque et événements d'authentification. Non modifiable depuis l'interface. |
| ENF-SEC-5 | Aucun secret dans le code source ; configuration par variables d'environnement ; fichier `.env.example` sans valeur réelle. |
| ENF-SEC-6 | Mode debug désactivé hors développement ; erreurs utilisateur sans trace technique. |
| ENF-SEC-7 | Dépendances épinglées et analysées (pip-audit) ; analyse statique (bandit). |
| ENF-SEC-8 | Suppression logique (archivage) par défaut pour les objets métier ; suppression définitive réservée et confirmée. |

### Accessibilité et ergonomie

| ID | Exigence |
|----|----------|
| ENF-UX-1 | Cible WCAG 2.2 niveau AA : navigation clavier, focus visible, libellés, contrastes, messages d'erreur liés aux champs. |
| ENF-UX-2 | Aucune information transmise uniquement par la couleur (niveaux de risque : couleur + libellé). |
| ENF-UX-3 | États vides, chargement, erreur et succès gérés sur chaque écran. |
| ENF-UX-4 | Interface responsive : bureau, portable, tablette ; consultation possible sur mobile. |
| ENF-UX-5 | Aide contextuelle méthodologique sur chaque atelier EBIOS RM. |

### Qualité et exploitation

| ID | Exigence |
|----|----------|
| ENF-Q-1 | Tests automatisés : règles de calcul (100 % des fonctions de calcul), autorisations (tests d'accès refusé), parcours principaux. |
| ENF-Q-2 | Analyse de code (ruff) sans erreur. |
| ENF-Q-3 | Interface en français, textes préparés pour la traduction (i18n Django). |
| ENF-Q-4 | Installation locale documentée en moins de 10 commandes. |
| ENF-Q-5 | Base SQLite en développement ; **Oracle** (19c ou plus récent) comme base de production cible : toute la suite de tests passe sur les deux moteurs. *(Décision du 2026-12-04, étape 9 : Oracle remplace PostgreSQL comme cible vérifiée ; le code PostgreSQL existant est conservé mais non vérifié.)* |

## 7. Règles métier

| ID | Règle |
|----|-------|
| RM-1 | Niveau de risque = matrice(gravité, vraisemblance) définie dans l'étude. |
| RM-2 | Niveau de menace d'une partie prenante (EBIOS RM) = (dépendance × pénétration) / (maturité cyber × confiance), chaque critère étant coté de 1 à 4. |
| RM-3 | La gravité d'un scénario stratégique est celle de l'événement redouté qu'il atteint. |
| RM-4 | La vraisemblance d'un scénario de risque est celle évaluée pour son scénario opérationnel le plus vraisemblable (choix modifiable avec justification). |
| RM-5 | Un risque résiduel ne peut être accepté que par un RSSI, avec date de revue. *(Mise en œuvre, étape 4b : date de revue au plus 3 ans ; acceptation en ajout seul ; « à réexaminer » si le risque est réévalué ou si la date de revue est atteinte.)* |
| RM-6 | Une exclusion dans la SoA exige une justification. *(Mise en œuvre, étape 5b : contrainte SQL ; à la validation, toute mesure, retenue OU exclue, doit être justifiée et décidée.)* |
| RM-7 | Le taux de conformité exclut les exigences « non applicables » et compte « partiellement conforme » pour 0,5. *(Mise en œuvre, étape 5a : une exigence « non évaluée » compte pour 0 ; le nombre d'exigences évaluées est affiché à côté du taux.)* |
| RM-8 | Une étude validée est figée ; toute modification passe par une nouvelle version. |

> RM-2, RM-4 et RM-7 sont des **choix de conception** à confirmer ; ils restent configurables.
>
> Mise en œuvre de RM-4 (étape 3d) : la vraisemblance calculée est le maximum des scénarios
> opérationnels du scénario stratégique ; l'analyste peut retenir une autre valeur, avec une
> justification obligatoire. Les deux valeurs restent visibles.
>
> Mise en œuvre de RM-2 (étape 3c) : zones de la cartographie par seuils propres à chaque
> étude, valeurs par défaut **indicatives** (danger ≥ 2,5 ; contrôle ≥ 1). La pertinence d'un
> couple SR/OV (somme motivation + ressources + activité) est une aide à la décision, non une
> règle : le choix de retenir un couple reste humain et justifié.

## 8. Hors périmètre (V1)

- Gestion des incidents et notification NIS2 (art. 23) — envisageable en V3.
- Connexion à des outils techniques (scanners, SIEM).
- Fonctionnalités d'IA générative.
- Facturation, multi-instance SaaS.

## 9. Exigences fonctionnelles — V2 : module d'audit

> Rédigées au lancement de la V2 (2026-12-04), d'après les pratiques de l'ISO 19011 (lignes
> directrices pour l'audit) et de l'ISO/IEC 27001 §9.2 (audit interne) et §10.2
> (non-conformité et action corrective). Ce sont des **choix de conception à confirmer**.
> Découpage : **8a** campagnes et constats ; **8b** preuves (fichiers) ; **8c** suivi des
> non-conformités et actions correctives.

**EF-70 — Rôle Auditeur** *(8a)*
- CA1 : un RSSI peut attribuer le rôle Auditeur à un membre.
- CA2 : l'auditeur gère les campagnes, constats et preuves ; il consulte le reste en lecture seule (études, plan de traitement, conformité) et ne modifie rien d'autre.
- CA3 : la double authentification est obligatoire pour l'auditeur, comme pour le RSSI.
- CA4 : l'auditeur consulte le journal d'audit de l'organisation, en lecture seule (décision R3 de la recette V2, 2026-12-04).

**EF-71 — Campagnes d'audit** *(8a)*
- CA1 : une campagne a un nom (unique dans l'organisation), un type (interne, externe), un périmètre, des objectifs, des dates prévues (fin ≥ début), un auditeur responsable (membre habilité à gérer les audits) et, facultativement, l'évaluation de conformité auditée.
- CA2 : statuts : planifiée → en cours → clôturée ; la clôture exige une conclusion.
- CA3 : une campagne clôturée est figée : ses constats ne peuvent plus être créés ni modifiés (le suivi des non-conformités continue, EF-73).
- CA4 : la liste des campagnes est consultable par tous les membres ; chaque action est tracée au journal d'audit.

**EF-72 — Constats** *(8a)*
- CA1 : un constat appartient à une campagne ; il a un numéro (C1, C2...), un type (conformité, non-conformité majeure, non-conformité mineure, observation, piste d'amélioration), un intitulé, une description et un critère d'audit : une exigence de l'évaluation auditée **ou** un critère saisi librement.
- CA2 : une non-conformité exige une description et un critère.
- CA3 : les constats d'une campagne sont filtrables par type ; la campagne affiche le nombre de constats par type.

**EF-73 — Preuves** *(8b)*
- CA1 : l'auditeur joint des fichiers à une campagne ou à un constat (PDF, images, textes, documents bureautiques), 10 Mo au plus.
- CA2 : le type réel du fichier est contrôlé (contenu, pas seulement l'extension) ; le fichier est stocké hors des fichiers publics, sous un nom aléatoire, avec son empreinte SHA-256.
- CA3 : le téléchargement passe par l'application et vérifie l'autorisation à chaque fois (RSSI, auditeur, risk manager).
- CA4 : une preuve n'est jamais modifiée ; elle peut être retirée (archivée), jamais effacée depuis l'interface.

**EF-74 — Non-conformités et actions correctives** *(8c)*
- CA1 : une non-conformité est suivie : ouverte → action corrective définie → close.
- CA2 : la cause et une ou plusieurs mesures du plan de traitement y sont associées (création en un clic, comme EF-41 CA3).
- CA3 : seul un auditeur ou le RSSI clôt une non-conformité, après vérification de l'efficacité, avec un commentaire.
- CA4 : le tableau de bord affiche les non-conformités ouvertes.

### Permissions du module d'audit

| Action | RSSI | Risk manager | Contributeur | Auditeur | Lecteur |
|--------|:----:|:------------:|:------------:|:--------:|:-------:|
| Consulter campagnes et constats | ✅ | ✅ | ✅ | ✅ | ✅ |
| Gérer campagnes, constats et preuves | ✅ | — | — | ✅ | — |
| Télécharger les preuves | ✅ | ✅ | — | ✅ | — |
| Définir la cause et les actions correctives d'une non-conformité | ✅ | ✅ | — | — | — |
| Clore une non-conformité | ✅ | — | — | ✅ | — |
| Consulter études, plan, conformité | ✅ | ✅ | ✅ | ✅ | ✅ |

### Règles métier (V2)

| ID | Règle |
|----|-------|
| RM-9 | Une campagne clôturée est figée (constats et preuves) ; seul le suivi des non-conformités continue. |
| RM-10 | Une non-conformité (majeure ou mineure) exige une description et un critère d'audit. |
| RM-11 | L'auditeur responsable d'une campagne doit être un membre actif habilité à gérer les audits. |
| RM-12 | Une non-conformité ne se clôt que si ses actions correctives sont réalisées : au moins une mesure terminée et aucune encore à faire ou en cours (mesures archivées ignorées). |

## 9 bis. Exigences fonctionnelles — V3 : livrables

**EF-80 — Export des livrables (PDF et Word)** *(V3, étape 13)*
- CA1 : le registre des risques d'une étude s'exporte en PDF et en Word (registre complet, sans les filtres de la page) : informations de l'étude (méthode, statut, validation, seuil, périmètre), synthèse par niveau, puis chaque risque (gravité, vraisemblance, niveau, traitement et justification, propriétaire, résiduel et justification). Une étude non validée porte la mention « document de travail ».
- CA2 : une version **validée** de la SoA s'exporte en PDF et en Word, avec la date, l'auteur, le commentaire de validation et l'empreinte SHA-256. L'empreinte est recalculée à chaque export : un contenu altéré n'est pas exporté. Seule l'annexe A y figure ; aucun texte de la norme (RM-PI-1).
- CA3 : l'export est réservé aux rôles ayant la permission « exporter les livrables » (RSSI, risk manager, lecteur) ; données de l'organisation courante seulement.
- CA4 : chaque export est tracé au journal d'audit (livrable, format, auteur) ; le fichier est produit en mémoire, téléchargé sans mise en cache.
- CA5 : chaque page indique l'organisation, la date et l'auteur de l'export, et sa numérotation (« page n / total »).

**EF-81 — Rapport de campagne d'audit (PDF et Word)** *(V3, étape 14)*
- CA1 : le rapport reprend, dans l'ordre de l'ISO 19011 : informations de la campagne (type, statut, dates, auditeur responsable, évaluation auditée), périmètre, objectifs, synthèse par type de constat, conclusion, constats (type, intitulé, critère d'audit, description), suivi des non-conformités (statut, cause, actions correctives avec leur statut actuel, vérification de l'efficacité) et preuves. Les constats archivés n'y figurent pas.
- CA2 : une campagne non clôturée porte la mention « document de travail ».
- CA3 : la liste des preuves (intitulé, constat, fichier, date, empreinte SHA-256) n'apparaît que pour les rôles autorisés à les télécharger ; les autres n'en voient que le nombre, comme sur la page de la campagne.
- CA4 : permission **dédiée** « exporter le rapport d'audit » : RSSI, risk manager, auditeur, lecteur. L'auditeur n'obtient pas pour autant les autres livrables (décision de l'utilisateur, étape 14 : moindre privilège).
- CA5 : mêmes garanties qu'EF-80 CA4 et CA5 (traçabilité, absence de cache, pagination, cloisonnement).

**EF-82 — Plan de traitement des risques (PDF et Word)** *(V3, étape 14)*
- CA1 : le plan exporté contient toutes les mesures non archivées de l'organisation (sans les filtres de la page) : type, responsable, échéance et retard, statut (justification d'un abandon), avancement, coût estimé, risques couverts (un risque retiré du registre est signalé).
- CA2 : en tête, la date de situation, le nombre de mesures ouvertes et en retard, le coût estimé total et la répartition par statut.
- CA3 : permission « exporter les livrables » (RSSI, risk manager, lecteur) ; mêmes garanties qu'EF-80 CA4 et CA5.

## 9 ter. Exigences fonctionnelles — V3 : pilotage du risque

> Rédigées à l'étape 15 (2026-12-04), d'après l'ISO 31000 §6.6 (suivi et revue),
> l'ISO/IEC 27005 §10 (surveillance et revue des risques) et l'ISO/IEC 27001 §8.2
> (appréciation des risques « à intervalles planifiés »). Ces choix de conception ont été
> **confirmés par l'utilisateur le 2026-12-05**, après la recette de la V3 (écart V3-5).

**EF-90 — Revue périodique des études de risques** *(V3, étape 15)*
- CA1 : une étude **de référence** se revoit : validée, non archivée, et sans version suivante validée. Une étude en brouillon ou en cours n'a pas besoin de revue (elle est en travail) ; une version remplacée non plus.
- CA2 : une revue enregistre la date de la revue (pas dans le futur, pas avant la validation de l'étude), les participants, les évolutions du contexte constatées (menaces, actifs, vulnérabilités, organisation), une conclusion (« étude toujours pertinente » ou « mise à jour nécessaire »), une synthèse des décisions (obligatoire) et la date de la prochaine revue (après la date de la revue, au plus 3 ans plus tard ; 12 mois proposés par défaut).
- CA3 : la revue conserve un **instantané** de la situation au moment de la revue : nombre de risques par niveau, risques au-dessus du seuil d'acceptation, acceptations à réexaminer.
- CA4 : une revue est **définitive** (ajout seul, dans le code et dans la base) : elle ne se modifie ni ne se supprime ; une erreur se corrige par une nouvelle revue.
- CA5 : échéance : la prochaine revue prévue par la dernière revue ; sans revue, 12 mois après la validation de l'étude. État : à jour, à prévoir (échéance dans les 30 jours), en retard.
- CA6 : la page de revue rappelle les acceptations de risque à réexaminer de l'étude (date de revue atteinte ou évaluation modifiée, EF-31).
- CA7 : « mise à jour nécessaire » ne modifie pas l'étude : la création d'une nouvelle version reste une action distincte, proposée sur la fiche de l'étude.
- CA8 : seul le RSSI enregistre une revue (elle reconduit ou remet en cause une étude qu'il a validée) ; tous les membres consultent l'historique ; chaque revue est tracée au journal d'audit.
- CA9 : le tableau de bord affiche l'échéancier des revues des études de référence, revues en retard en premier.

**EF-91 — Indicateurs de pilotage** *(V3, étape 16)*

> D'après l'ISO/IEC 27001 §9.1 (surveillance, mesure, analyse et évaluation) et l'ISO/IEC
> 27004 (fiches d'indicateurs : formule, source, sens d'évolution souhaité).

- CA1 : une page « Indicateurs », consultable par tous les membres, présente dix indicateurs calculés sur les données actuelles de l'organisation, chacun avec sa définition (formule), son unité et le sens d'évolution souhaité :
  1. risques des études de référence ; 2. risques élevés ou critiques (évaluation résiduelle, sinon initiale) ; 3. risques au-dessus du seuil d'acceptation **sans acceptation valide** ; 4. acceptations à réexaminer ; 5. taux de réalisation du plan de traitement (mesures terminées / mesures non abandonnées) ; 6. mesures en retard ; 7. taux de conformité ISO/IEC 27001 ; 8. taux de conformité NIS2 (évaluation non archivée la plus récente de chaque référentiel) ; 9. non-conformités d'audit non closes ; 10. revues d'étude en retard.
- CA2 : les indicateurs de risque ne portent que sur les études de référence (EF-90 CA1) : une étude en travail n'est pas encore une appréciation des risques.
- CA3 : un **relevé mensuel** fige les valeurs (un par mois et par organisation, définitif) ; il est enregistré par le RSSI ou le risk manager, ou par une commande planifiable (`capture_indicators`) pour toutes les organisations.
- CA4 : la page montre l'historique des 6 derniers relevés et, pour chaque indicateur, l'évolution depuis le relevé précédent, qualifiée (favorable, défavorable, stable) en texte et non par la seule couleur.
- CA5 : un indicateur sans donnée (par exemple aucune évaluation NIS2) affiche « non disponible », jamais 0.
- CA6 : chaque relevé est tracé au journal d'audit.

| ID | Règle |
|----|-------|
| RM-13 | Seule une étude de référence (validée, non archivée, sans version suivante validée) peut être revue. |
| RM-14 | Une revue est en ajout seul ; la prochaine revue est postérieure à la revue et au plus 3 ans après. |
| RM-15 | Un seul relevé d'indicateurs par organisation et par mois ; un relevé n'est jamais modifié. |

## 9 quater. Exigences fonctionnelles — V4 : assistant méthodologique

> Cadrage rédigé le 2026-12-07 à la demande de l'utilisateur : aider un analyste débutant
> ou une PME à mener une analyse juste, sans gêner l'expert. Deux niveaux retenus :
> **contrôles de cohérence** (niveau 1) et **suggestions selon le contexte** (niveau 2).
> L'intelligence artificielle générative est **hors périmètre** (confidentialité des
> analyses, fiabilité) : l'assistant repose sur des règles et un catalogue rédigés par le
> projet. **Validé le 2026-12-07** : l'utilisateur a délégué les trois choix ouverts, retenus
> ainsi : activation par personne, désactivé par défaut, cinq secteurs initiaux.

**EF-100 — Activation au choix**
- CA1 : l'assistant est **désactivé par défaut** ; chaque personne l'active ou le désactive pour elle-même, dans le menu du compte, comme la langue. Le choix est enregistré dans son compte et ne change rien pour les autres membres.
- CA2 : deux interrupteurs indépendants : « Contrôles de cohérence » (EF-101) et « Suggestions » (EF-102). Un expert peut garder l'un sans l'autre.
- CA3 : assistant désactivé, les pages sont identiques à aujourd'hui (les points d'avancement existants des ateliers restent affichés).
- CA4 : l'assistant **ne bloque jamais** une saisie ni une validation (EBIOS RM est itératif) : il informe, l'utilisateur décide.

**EF-101 — Niveau 1 : contrôles de cohérence**
- CA1 : un moteur de règles examine l'étude et produit des **constats** : un niveau (« à corriger », « à vérifier », « conseil »), un message court, une explication (pourquoi c'est un problème, ce que dit la méthode) et un **lien direct** vers l'élément concerné.
- CA2 : les constats s'affichent dans un panneau de chaque atelier (ceux de l'atelier) et dans une page « Contrôle de l'étude » qui les regroupe tous, du plus grave au moins grave.
- CA3 : règles minimales, EBIOS RM :
  - atelier 1 : événement redouté de gravité 3 ou 4 sans impact décrit ; valeur métier sans responsable ; bien support relié à aucune valeur métier ;
  - atelier 2 : couple retenu sans justification étayée ; couple d'activité forte (3 ou 4) écarté sans justification ;
  - atelier 3 : partie prenante en zone de danger sans mesure ni cotation résiduelle ; cotation résiduelle **plus défavorable** que la cotation initiale ; scénario stratégique sans chemin d'attaque ;
  - atelier 4 : scénario stratégique sans scénario opérationnel ; vraisemblance 3 ou 4 avec une justification très courte ; bien support jamais visé par un mode opératoire ;
  - atelier 5 : registre pas à jour par rapport aux scénarios ; risque au-dessus du seuil sans stratégie de traitement ; stratégie « réduire » sans mesure au plan de traitement ; niveau résiduel supérieur au niveau initial.
- CA4 : règles minimales, MEHARI : mesure « efficace » ou « très efficace » sans description ; scénario d'impact 4 sans aucune mesure de confinement, palliation ou récupération.
- CA5 : règles minimales, traitement et conformité : mesure sans responsable ou sans échéance ; mesure en retard ; mesure de l'annexe A exclue de la SoA alors qu'une mesure du plan de traitement s'y rattache.
- CA6 : avant de valider une étude, le RSSI qui a activé les contrôles voit le nombre de constats « à corriger » ; la validation reste possible (CA4 d'EF-100).
- CA7 : chaque règle est une **fonction pure** testée unitairement (cas conforme, cas en défaut, cas limite) ; ajouter une règle ne demande pas de modifier les pages.

**EF-102 — Niveau 2 : suggestions selon le contexte**
- CA1 : une étude peut recevoir un **profil de contexte** : secteur, types de système d'information (cloud, réseau industriel, portail web exposé, poste de travail et messagerie, application métier interne…), données traitées (santé, paiement, personnelles, propriété intellectuelle…), exposition à Internet, statut NIS2 repris de l'organisation. Le profil est facultatif et modifiable tant que l'étude l'est.
- CA2 : selon le profil, chaque atelier propose des éléments du **catalogue** : valeurs métier et biens supports typiques (atelier 1), événements redoutés courants (atelier 1), sources de risque et objectifs visés probables (atelier 2), parties prenantes typiques (atelier 3), mesures ISO/IEC 27001 et exigences NIS2 prioritaires (traitement et conformité).
- CA3 : une suggestion **n'est jamais ajoutée automatiquement** : « Utiliser » ouvre le formulaire habituel prérempli, que l'utilisateur relit, adapte et enregistre. L'ajout suit les mêmes droits (modifier l'étude) et la même traçabilité qu'une saisie manuelle.
- CA4 : une suggestion déjà utilisée dans l'étude n'est plus proposée ; l'utilisateur peut masquer une suggestion non pertinente pour cette étude.
- CA5 : chaque suggestion indique **pourquoi** elle est proposée (« proposé car : données de santé, portail exposé à Internet »).
- CA6 : le catalogue est **rédigé par le projet** (RM-PI-1) : aucun texte de norme, aucun contenu de la base de connaissances MEHARI ; il est versionné dans le code, relu, et disponible en français et en anglais.
- CA7 : catalogue initial : 5 secteurs (santé, finance et assurance, industrie, collectivité et service public, PME générique) et 6 types de système d'information.

**EF-103 — Exigences transverses de l'assistant**
- CA1 : aucune donnée ne quitte le serveur : pas d'appel à un service externe.
- CA2 : l'assistant n'affiche que ce que la personne a le droit de voir, dans son organisation (cloisonnement, refus par défaut).
- CA3 : panneaux accessibles (titres, listes, niveau écrit en toutes lettres et pas seulement en couleur, liens utilisables au clavier) ; textes traduits en anglais.
- CA4 : le calcul des constats d'une étude reste rapide (nombre de requêtes borné, indépendant du nombre d'éléments).

| ID | Règle |
|----|-------|
| RM-16 | L'assistant conseille, il ne décide pas : aucune règle ne bloque une saisie ou une validation, aucune suggestion n'est enregistrée sans action de l'utilisateur. |
| RM-17 | Le catalogue de suggestions ne contient que des formulations propres au projet (RM-PI-1, RM-PI-3). |

**Découpage proposé**

| Étape | Contenu |
|-------|---------|
| 19a | Préférences d'activation (EF-100) et moteur de constats ; règles EBIOS RM des ateliers 1 et 2 ; panneau d'atelier |
| 19b | Règles des ateliers 3 à 5, MEHARI, traitement et SoA ; page « Contrôle de l'étude » ; rappel avant validation |
| 19c | Profil de contexte de l'étude et catalogue (secteurs, types de SI) |
| 19d | Suggestions dans les ateliers et le traitement ; masquage ; traduction du catalogue |
| Recette V4 | Vérification d'EF-100 à EF-103 |

## 10. Questions ouvertes

1. Échéance de la première version présentable.
2. NIS2 : texte européen seul, ou également la transposition française ?
3. Diffusion : démonstration en ligne ou uniquement en local (captures, vidéo) ? Contrainte : **pas de Docker** sur le poste de développement (problème d'hyperviseur) — exécution locale via environnement virtuel Python.
4. Nom définitif de l'application.
