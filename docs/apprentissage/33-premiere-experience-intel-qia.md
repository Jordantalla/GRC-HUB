# Première expérience GRC-HUB : scénario « Intel QIA »

> Guide pratique. Il fait passer une équipe fictive par tout le cycle GRC : analyse de
> risques, traitement, conformité, audit, pilotage. Prérequis : guide 32 (compte
> administrateur créé, organisation Intel QIA créée).

## 0. Avant de commencer

- **Noms et e-mails fictifs** : le domaine `.test` est réservé aux essais et n'envoie rien.
- **Un mot de passe différent par compte**, noté dans un gestionnaire de mots de passe
  (Bitwarden, KeePass…), jamais dans un fichier texte.
- **Changer d'utilisateur sans se déconnecter** : une fenêtre de navigation privée par
  personne, ou des navigateurs différents.
- Ces comptes de test vont dans la base réelle. Après l'essai, désactivez-les dans
  `/admin-plateforme/` (décocher « Actif »).

## 1. L'équipe à créer (5 comptes, un par rôle)

Avec `scripts\creer-compte.bat`, en répondant **N** à « administrateur » :

| Nom complet | E-mail | Rôle dans Intel QIA | Ce qu'il fait |
|-------------|--------|---------------------|---------------|
| Claire Mendès | `claire.mendes@intelqia.test` | **RSSI** | Pilote tout, accepte les risques, gère l'équipe |
| Julien Ferrand | `julien.ferrand@intelqia.test` | **Gestionnaire de risques** | Mène l'étude de risques, définit les mesures |
| Sofia Benali | `sofia.benali@intelqia.test` | **Contributeur** | Réalise les mesures qui lui sont confiées |
| Marc Delorme | `marc.delorme@intelqia.test` | **Auditeur** | Conduit les audits, relève les constats |
| Emma Roussel | `emma.roussel@intelqia.test` | **Lecteur** | Consulte (direction, comité) |

> Si un RSSI existe déjà, gardez-le à la place de Claire Mendès.

## 2. Constituer l'équipe

1. `/admin-plateforme/` → **Organisations** → **Intel QIA** : vérifier que Claire est
   rattachée avec le rôle **RSSI**.
2. Se connecter en **Claire** et activer la double authentification (obligatoire pour
   le RSSI).
3. **Administration → Membres** : ajouter les quatre autres personnes avec leur rôle.

## 3. Le scénario fil rouge

> **Contexte (fictif)** : Intel QIA exploite un **dossier patient informatisé** et un
> **service de prise de rendez-vous en ligne**. La direction veut connaître ses risques,
> se mettre en conformité ISO 27001 et vérifier par un audit que les mesures sont
> appliquées.

### Étape A — L'étude de risques (Julien, gestionnaire de risques)

1. **Études de risques** → nouvelle étude « Système d'information patient 2026 »,
   méthode EBIOS RM.
2. Dans les ateliers, saisir :
   - **Valeurs métier** : « Prise en charge des patients », « Gestion des rendez-vous » ;
   - **Biens supports** : « Serveur du dossier patient », « Portail web de
     rendez-vous », « Postes des soignants » ;
   - **Événements redoutés** : « Indisponibilité du dossier patient plus de 4 h »,
     « Fuite de données de santé » ;
   - **Sources de risque** : « Cybercriminel (rançongiciel) », « Prestataire négligent ».
3. Dans le **registre**, créer 3 risques :
   - **R1** « Rançongiciel paralysant le dossier patient » (gravité et vraisemblance
     élevées) ;
   - **R2** « Vol de données via le portail de rendez-vous » ;
   - **R3** « Erreur de manipulation d'un prestataire ».

### Étape B — Le plan de traitement (Julien)

**Plan de traitement** → 3 mesures confiées à **Sofia** :

| Mesure | Risque couvert | Échéance |
|--------|----------------|----------|
| M1 « Sauvegardes hors ligne quotidiennes » | R1 | dans 1 mois |
| M2 « Authentification forte sur le portail » | R2 | dans 2 mois |
| M3 « Clause sécurité dans les contrats prestataires » | R3 | **date passée** (pour voir l'alerte de retard) |

### Étape C — Les actions (Sofia, contributrice)

1. En Sofia, **Mes actions** : elle ne voit que ses mesures.
2. Passer **M1 à « Terminée »** et **M2 à « En cours »**.

### Étape D — L'acceptation du risque (Claire, RSSI)

**Acceptation des risques** : accepter formellement le **risque résiduel R3** (faible
après traitement), avec une justification et une date de revue.

### Étape E — La conformité (Claire)

1. **Conformité** → nouvelle évaluation « ISO 27001 — état initial 2026 ».
2. Évaluer une dizaine d'exigences (conforme, partiel, non conforme) et relier si
   possible M1 et M2 aux exigences concernées (sauvegarde, contrôle d'accès).

### Étape F — L'audit (Marc, auditeur)

1. En **Marc** : activer la double authentification (obligatoire pour l'auditeur).
2. **Audits** → nouvelle campagne « Audit interne sauvegardes et accès », puis la
   **démarrer**.
3. Relever deux constats :
   - **C1** — *non-conformité* : « Test de restauration des sauvegardes jamais réalisé » ;
   - **C2** — *observation* : « Procédure de gestion des comptes à formaliser ».
4. La NC apparaît dans **Non-conformités** : Claire peut y définir une action corrective.

### Étape G — Le pilotage (Claire, puis Emma)

1. En **Claire** : **Indicateurs** → capturer le relevé du mois.
2. **Tableau de bord** : indicateurs clés, « À traiter » (M3 en retard, NC ouverte),
   prochaines échéances, activité récente.
3. **Ctrl K** : taper `M3`, `R1` ou « sauvegarde ».
4. **Journal d'audit** : toutes les actions de l'équipe y sont tracées.
5. En **Emma** (lectrice) : elle voit tout, ne peut rien modifier, et n'a ni le menu
   Membres ni le journal d'audit.

## 4. Ce que vous aurez vérifié

| Point | Où le constater |
|-------|-----------------|
| Chaque rôle voit et fait ce qui lui revient | Menus différents selon la personne connectée |
| Le cycle complet risque → mesure → action → acceptation → audit | Étapes A à F |
| Le suivi et les alertes | Tableau de bord (étape G) |
| La traçabilité | Journal d'audit |
| La double authentification | Comptes de Claire et de Marc |

## 5. Pour aller plus loin : le cloisonnement

Créer une deuxième organisation dans `/admin-plateforme/` (par exemple « Clinique
Test ») avec un autre RSSI. Depuis cette organisation, chercher « sauvegarde » : rien
d'Intel QIA ne doit apparaître.

> Si un libellé de bouton ou de champ diffère légèrement de ce guide, fiez-vous à
> l'écran et signalez l'écart pour corriger le guide.
