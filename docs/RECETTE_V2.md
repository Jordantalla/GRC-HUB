# Recette de la V2 (module d'audit)

> Vérification, critère par critère, que le module d'audit répond à `REQUIREMENTS.md` §9
> (EF-70 à EF-74, RM-9 à RM-12).
> Date : 2026-12-04. Base : commits des étapes 8a, 8b et 8c, et correctifs de recette.

## 1. Méthode

Même démarche que la [recette V1](RECETTE_V1.md) :

1. Chaque critère d'acceptation (CA) est rapproché du code et des tests qui le vérifient
   (matrice de traçabilité, §2).
2. Contrôles transverses par outil : permissions, dépendances, configuration de
   production (§3).
3. Recette manuelle dans le navigateur avec le compte risk manager de démonstration :
   listes, campagne, preuves, suivi d'une non-conformité, tableau de bord, à 1280 px et
   375 px.
4. Chaque écart trouvé est corrigé et testé, ou reporté avec une décision (§4).

## 2. Exigences fonctionnelles

| Critère | Résultat | Preuve principale |
|---------|----------|-------------------|
| EF-70 CA1 — le RSSI attribue le rôle Auditeur | ✅ **après correctif** | Aucun test ne le prouvait : `test_le_rssi_attribue_le_role_auditeur` (ajout et changement de rôle ; refus pour un non-RSSI). Écart R1 |
| EF-70 CA2 — l'auditeur gère l'audit, lecture seule ailleurs | ✅ | Matrice `test_permissions.py` ; `test_auditeur_en_lecture_seule_sur_le_reste` ; contrôle transverse §3 |
| EF-70 CA3 — double authentification obligatoire | ✅ **après correctif** | `test_auditeur_sans_double_authentification_redirige` ; le message citait le RSSI à tort. Écart R2 |
| EF-71 CA1 — attributs d'une campagne | ✅ | `TestCampagne` (nom unique par organisation, dates ordonnées, responsable habilité, évaluation de l'organisation) |
| EF-71 CA2 — planifiée → en cours → clôturée, conclusion | ✅ | `test_cycle_de_vie`, `test_cloture_exige_une_conclusion`, contrainte `campaign_closed_complete` |
| EF-71 CA3 — campagne clôturée figée, suivi des NC poursuivi | ✅ | `test_campagne_cloturee_figee` ; `test_suivi_continue_apres_cloture_de_campagne` |
| EF-71 CA4 — consultation par tous, chaque action tracée | ✅ **après correctif** | `test_consultation_par_tous_les_membres` ; la traçabilité n'était testée que pour 2 actions sur 10 : `test_chaque_action_est_tracee`. Écart R1 |
| EF-72 CA1 — constat numéroté, typé, critère | ✅ | `TestConstat` (numérotation sans doublon, exigence de l'évaluation auditée seulement) |
| EF-72 CA2 — NC : description et critère | ✅ | Service et contrainte `finding_nc_documented` |
| EF-72 CA3 — filtre et comptes par type | ✅ | `test_compteurs_et_filtre`, `test_compteurs_ignorent_les_constats_archives` |
| EF-73 CA1 — fichiers joints, formats, 10 Mo | ✅ | `test_evidence.py` (12 formats acceptés, 16 refusés, borne exacte de 10 Mo) |
| EF-73 CA2 — type réel, stockage privé, nom aléatoire, SHA-256 | ✅ | `TestDepot`, `test_seuls_les_noms_de_stockage_generes_sont_ouverts` ; empreinte recalculée dans le navigateur identique à l'affichage |
| EF-73 CA3 — téléchargement autorisé à chaque fois | ✅ | `TestTelechargement`, `test_telechargement_en_piece_jointe_isolee` (en-têtes vérifiés aussi dans le navigateur) |
| EF-73 CA4 — jamais modifiée, retrait sans effacement | ✅ | Aucun service de modification ; `test_retirer_puis_restaurer_sans_effacer` |
| EF-74 CA1 — ouverte → action définie → close | ✅ | `TestEntreeDansLeSuivi`, contraintes `finding_nc_*` |
| EF-74 CA2 — cause et mesures, création en un clic | ✅ | `TestActionCorrective` ; parcours manuel réalisé dans le navigateur |
| EF-74 CA3 — clôture par l'auditeur ou le RSSI, après vérification | ✅ | `TestCloture` (RM-12, commentaire et confirmation obligatoires) |
| EF-74 CA4 — NC ouvertes au tableau de bord | ✅ | `test_tableau_de_bord` ; vérifié dans le navigateur |

Règles métier : RM-9 à RM-12 sont chacune couvertes par des tests de service **et** des
contraintes de base. Tests de mutation : toutes les mutations des étapes 8a (40), 8b (41)
et 8c (39) sont détectées, sauf deux mutations équivalentes expliquées (guide 17).

## 3. Contrôles transverses

| Contrôle | Résultat | Vérification |
|----------|----------|--------------|
| Lecture seule de l'auditeur | ✅ | Parcours de **toutes** les routes : aucune vue protégée par une simple permission de consultation (`org.view`, `study.view`) n'accepte de requête d'écriture |
| Dépendances (ENF-SEC-7) | ✅ | `pip-audit` : aucune vulnérabilité connue ; `bandit` sans constat ; aucune dépendance ajoutée en V2 |
| Configuration de production | ✅ | `check --deploy` (paramètres `prod`) : aucune alerte |
| Responsive (ENF-UX-4) | ✅ | Aucun débordement horizontal à 375 px : liste des campagnes, campagne, preuves, liste et suivi des non-conformités |
| Clavier (WCAG 2.1.1) | ✅ | Les tableaux de constats et de preuves qui débordent reçoivent le focus clavier (correctif E2 de la V1) |
| Couleur seule (WCAG 1.4.1) | ✅ | Statuts de campagne, types de constat et états de suivi : badge coloré **et** texte |
| Aide méthodologique (ENF-UX-5) | ✅ **après ajout** | Aide repliable sur la page de suivi d'une non-conformité (correction ≠ action corrective, qui fait quoi) |
| Qualité (ENF-Q-1, Q-2) | ✅ | 1107 tests ; `ruff` sans erreur ; `makemigrations --check` sans changement |

## 4. Écarts

| ID | Écart | Traitement |
|----|-------|------------|
| R1 | Preuves manquantes : l'attribution du rôle Auditeur (EF-70 CA1) et la traçabilité de 8 actions sur 10 (EF-71 CA4) n'étaient pas testées. Le code était correct ; rien ne l'aurait protégé d'une régression. | **Corrigé** : deux tests ajoutés. |
| R2 | Le message de redirection vers la double authentification disait « Votre rôle de RSSI exige… » à tout rôle concerné, donc aussi à l'auditeur. | **Corrigé** (`apps/organizations/access.py`) : le message nomme le rôle réel ; test sur le texte exact. |
| R3 | L'auditeur ne peut pas consulter le journal d'audit (`audit.view` réservé au RSSI). En pratique, un auditeur examine souvent les traces. | **Décidé (étape 10)** : l'auditeur reçoit `audit.view`, en lecture seule (EF-70 CA4) ; tests de la matrice et de la page. |
| R4 | La fiche d'une mesure du plan de traitement n'indique pas les non-conformités qu'elle corrige. | **Amélioration possible** (non exigée) : lien inverse `audit_findings` déjà disponible. |
| E3 | Écart de la recette V1 (traduction). | Toujours **en attente de décision** lors de cette recette. **Résolu à l'étape 17** (textes marqués, interface en anglais). |
| E4 | Écart de la recette V1 (base de production non vérifiée). | **Résolu par l'étape 9** : Oracle retenu comme base cible ; suite complète exécutée sur Oracle XE 21c. |

## 5. Limites de cette recette

- Les parcours réservés à l'auditeur et au RSSI (dépôt de preuve, clôture d'une campagne
  ou d'une non-conformité) n'ont pas été rejoués à la main : ils exigent la double
  authentification. Ils sont couverts par les tests de vues.
- Le jeu de démonstration chargé dans la base de développement date d'avant la V2 (pas
  de compte auditeur) ; `load_demo` sur une base neuve crée le jeu complet, vérifié par
  `apps/demo/tests`.
- Mêmes limites que la V1 : pas de lecteur d'écran réel, Chromium uniquement.
