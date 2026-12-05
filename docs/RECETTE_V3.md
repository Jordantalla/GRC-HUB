# Recette de la V3 (livrables, pilotage, traduction)

> Vérification, critère par critère, que la V3 répond à `REQUIREMENTS.md` §9 bis et §9 ter
> (EF-80 à EF-82, EF-90, EF-91, RM-13 à RM-15) et à la décision de traduction (ENF-Q-3).
> Date : 2026-12-05. Base : commits des étapes 13 à 17d, et correctifs de recette.
> Le déploiement en ligne, prévu au périmètre initial de la V3, en a été retiré
> (décision de l'utilisateur) : il n'est pas recetté.

## 1. Méthode

Même démarche que les recettes [V1](RECETTE_V1.md) et [V2](RECETTE_V2.md) :

1. Chaque critère d'acceptation (CA) est rapproché du code et des tests qui le vérifient
   (matrice de traçabilité, §2 et §3).
2. Contrôles transverses par outil : dépendances, analyse de sécurité, configuration de
   production, qualité (§4).
3. Exploration automatique de **239 pages en anglais** (compte RSSI, catalogue réel) sur
   une copie jetable de la base : recherche des textes restés en français et des erreurs.
4. Recette manuelle dans le navigateur (compte lecteur, en français et en anglais) :
   revues, indicateurs, tableau de bord, à 375 px. Les livrables anglais ont été générés
   et relus (texte extrait des quatre PDF et Word, plan de traitement relu visuellement).
5. Chaque écart trouvé est corrigé et testé, ou reporté avec une décision (§5).

## 2. Exigences fonctionnelles — livrables

| Critère | Résultat | Preuve principale |
|---------|----------|-------------------|
| EF-80 CA1 — registre complet, mention « document de travail » | ✅ | `TestRegistre` (`test_pdf`, `test_word`, `test_etude_validee`, `test_registre_vide`) |
| EF-80 CA2 — SoA validée, empreinte recalculée, annexe A seule | ✅ | `TestSoA` (`test_pdf_et_word`, `test_contenu_altere_refuse`, `test_referentiel_sans_soa_404`) |
| EF-80 CA3 — permission « exporter les livrables », cloisonnement | ✅ | `TestDroitsEtCloisonnement` (matrice des rôles, autre organisation → 404, contrôle d'accès avant la vue) |
| EF-80 CA4 — trace au journal, fichier en mémoire, sans cache | ✅ | `TestTraceEtEntetes` (`Cache-Control: private, no-store`, CSP `sandbox`) |
| EF-80 CA5 — organisation, date, auteur, « page n / total » | ✅ | `test_pied_de_page`, `test_rendu_pdf_sur_plusieurs_pages` |
| EF-81 CA1 — ordre ISO 19011, constats archivés exclus | ✅ | `TestRapportAudit` (`test_pdf`, `test_word`, `test_campagne_sans_constat`) |
| EF-81 CA2 — campagne non clôturée = document de travail | ✅ | `test_pdf` (mention présente), `test_campagne_cloturee` (absente) |
| EF-81 CA3 — preuves listées selon le droit de téléchargement | ✅ | `test_preuves_listees_pour_qui_peut_les_telecharger`, `test_preuves_comptees_seulement_pour_le_lecteur` |
| EF-81 CA4 — permission dédiée, auditeur sans les autres livrables | ✅ | `TestRapportAuditDroits.test_matrice` ; matrices des autres livrables (auditeur → 403) |
| EF-81 CA5 / EF-82 CA3 — mêmes garanties qu'EF-80 | ✅ | Vue commune `_DeliverableMixin` (trace, en-têtes) ; `test_trace_au_journal`, `test_autre_organisation_404`, `test_le_controle_d_acces_passe_avant_la_vue` pour chaque livrable |
| EF-82 CA1 — mesures non archivées, risques couverts, risque retiré signalé | ✅ | `TestPlanDeTraitement` (`test_pdf`, `test_risques_couverts`, `test_plan_vide`) |
| EF-82 CA2 — situation, ouvertes, en retard, coût total, répartition | ✅ **après correctif** | `test_pdf` ; le décompte s'écrivait « ouverte(s) », « mesure(s) chiffrée(s) ». Écart V3-1 |

## 3. Exigences fonctionnelles — pilotage et traduction

| Critère | Résultat | Preuve principale |
|---------|----------|-------------------|
| EF-90 CA1 / RM-13 — seule une étude de référence se revoit | ✅ | `TestEtudeDeReference` (en cours, archivée, version suivante en travail ou validée) |
| EF-90 CA2 — contenu et dates de la revue | ✅ | `test_dates_valides`, `test_dates_refusees`, `test_texte_obligatoire`, `test_revue_avant_la_validation_refusee` |
| EF-90 CA3 — instantané de la situation | ✅ **après correctif** | `test_revue_enregistree_avec_instantane` ; l'affichage découpait une phrase en fragments intraduisibles. Écart V3-2 |
| EF-90 CA4 / RM-14 — ajout seul, dans le code et dans la base | ✅ | `TestAjoutSeul` (modification refusée par le service **et** par un déclencheur) |
| EF-90 CA5 — échéance et état | ✅ | `TestEcheancier`, `test_etat_de_l_echeance`, `test_add_months` |
| EF-90 CA6 — acceptations à réexaminer rappelées | ✅ | `test_acceptation_a_reexaminer` |
| EF-90 CA7 — « mise à jour nécessaire » ne modifie pas l'étude | ✅ | `test_mise_a_jour_necessaire_ne_modifie_pas_l_etude` |
| EF-90 CA8 — RSSI seul, consultation par tous, trace | ✅ | `test_seul_le_rssi_enregistre`, `test_historique_consultable_par_tous`, `test_trace_au_journal` |
| EF-90 CA9 — échéancier au tableau de bord, retards en premier | ✅ | `test_tableau_de_bord_le_plus_urgent_d_abord`, `test_echeancier_cloisonne` |
| EF-91 CA1 — dix indicateurs avec formule, unité, sens | ✅ | `test_dix_indicateurs_aux_codes_uniques`, `test_chaque_fiche_est_complete`, `TestCalcul` |
| EF-91 CA2 — études de référence seulement | ✅ | `test_risques_des_etudes_de_reference_seulement` |
| EF-91 CA3 / RM-15 — relevé mensuel unique et définitif, commande | ✅ | `TestReleve` (`test_un_seul_releve_par_mois`, `test_releve_definitif`, `test_droits`, `test_commande_pour_toutes_les_organisations`) |
| EF-91 CA4 — 6 derniers relevés, évolution qualifiée en texte | ✅ **après correctif** | `test_evolution_depuis_le_dernier_releve`, `test_evolution_selon_le_sens_souhaite` ; la limite de 6 relevés n'était pas testée. Écart V3-4 |
| EF-91 CA5 — « non disponible », jamais 0 | ✅ | `test_organisation_vide`, `test_ratio_sans_denominateur`, `test_affichage` |
| EF-91 CA6 — relevé tracé | ✅ | `test_releve_fige_les_valeurs` (événement `INDICATORS_RECORDED`) |
| ENF-Q-3 — interface traduisible, anglais complet | ✅ **après correctif** | `tests/test_i18n.py` (catalogue complet, sans entrée floue ; pluriels ; contexte ; nombres) ; exploration de 239 pages ; le journal d'audit mélangeait les langues. Écart V3-3 |
| Décision 17 — livrables dans la langue de l'exportateur, langue déclarée | ✅ | `TestLivrablesEnAnglais`, `TestEnAnglais` (`/Lang (en-GB)`, propriété `language` du Word, empreinte SoA inchangée) |
| Décision 17 — preuves en langue de référence | ✅ | `test_journal_d_audit_en_langue_de_reference`, `test_instantane_de_revue_en_langue_de_reference`, `test_la_trace_reste_en_langue_de_reference` |

## 4. Contrôles transverses

| Contrôle | Résultat | Vérification |
|----------|----------|--------------|
| Dépendances (ENF-SEC-7) | ✅ | `pip-audit` : aucune vulnérabilité connue ; `bandit` (code applicatif) sans constat |
| Configuration de production | ✅ | `check --deploy` (paramètres `prod`) : aucune alerte |
| Livrables | ✅ | Fichiers produits en mémoire, `Cache-Control: private, no-store`, CSP `sandbox`, caractères de contrôle retirés (`test_clean_retire_les_caracteres_de_controle`) |
| Responsive (ENF-UX-4) | ✅ | Aucun débordement horizontal à 375 px : revues, indicateurs, tableau de bord (français et anglais) |
| Clavier (WCAG 2.1.1) | ✅ | Le tableau des indicateurs, qui défile, reçoit le focus clavier |
| Couleur seule (WCAG 1.4.1) | ✅ | État des revues et évolution des indicateurs : badge **et** texte (« Évolution défavorable ») |
| Langue déclarée (WCAG 3.1.1) | ✅ | `<html lang>` suit la langue active ; PDF et Word déclarent la leur |
| Bases de données (ENF-Q-5) | ✅ | Suite complète sur SQLite et sur Oracle XE 21c (1505 tests avant cette recette, migration `accounts.0003` appliquée) |
| Qualité (ENF-Q-1, Q-2) | ✅ | 1508 tests sur SQLite ; `ruff` (format et règles) sans erreur ; `makemigrations --check` sans changement |

## 5. Écarts

| ID | Écart | Traitement |
|----|-------|------------|
| V3-1 | Trois mentions des livrables utilisaient des pseudo-pluriels : « 92 applicable(s), 1 exclue(s) », « 2 dont 2 ouverte(s) », « 1 mesure(s) chiffrée(s) ». En anglais : « 1 costed measure(s) ». | **Corrigé** (`apps/exports/deliverables.py`) : formulation « libellé : valeur » (« applicables : 92 ; exclues : 1 ») et vrai pluriel (`ngettext`) pour les mesures chiffrées ; tests en français et en anglais. |
| V3-2 | La « Situation lors de la revue » était une phrase coupée en deux entrées du catalogue (« 4 risques ( » et « ), 1 au-dessus du seuil… ») : contraire à la règle « une phrase entière par entrée », l'ordre des mots ne pouvait pas changer. | **Corrigé** (`templates/reviews/review_list.html`) : une liste, une entrée complète par ligne ; test de la page en anglais. |
| V3-3 | En anglais, le journal d'audit affichait « Rôle : Auditor » : libellé français, rôle traduit. | **Corrigé** (`apps/audit_log/views.py`) : la description d'un événement est rendue entière dans la langue de référence, comme les détails enregistrés ; test. |
| V3-4 | Preuve manquante : la limite d'historique à 6 relevés (EF-91 CA4) n'était pas testée. | **Corrigé** : `test_historique_des_six_derniers_releves`. |
| V3-5 | Les exigences EF-90 et EF-91 sont des « choix de conception à confirmer » (§9 ter). | **En attente de confirmation** par l'utilisateur ; la recette vérifie l'implémentation des choix tels qu'écrits. |

## 6. Limites de cette recette

- **Contenus restés en français par décision** (étape 17) : données saisies et de
  démonstration, intitulés des référentiels (RM-PI-1), journal d'audit et instantanés de
  revue (libellés de niveau « Critique », « Élevé » dans une page anglaise). Ce n'est pas
  un défaut, mais un lecteur anglophone le remarquera.
- Le parcours d'enregistrement d'une revue n'a pas été rejoué à la main : il est réservé
  au RSSI, qui exige la double authentification. Il est couvert par les tests de vues.
- La suite Oracle n'a pas été relancée après les correctifs de cette recette, qui ne
  touchent ni le modèle de données ni les requêtes.
- Mêmes limites que les recettes précédentes : pas de lecteur d'écran réel, Chromium
  uniquement ; livrables relus dans le navigateur, pas dans Word ni Acrobat.
