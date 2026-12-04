# Recette de la V1

> Vérification, critère par critère, que la V1 (MVP) répond à `REQUIREMENTS.md`.
> Date : 2026-12-04. Base : commit de l'étape 7 et correctifs de recette.

## 1. Méthode

1. Chaque exigence fonctionnelle (EF) et chaque critère d'acceptation (CA) est rapproché
   du code et des tests qui le vérifient (matrice de traçabilité, §2).
2. Les exigences non fonctionnelles (ENF) sont contrôlées par outil quand c'est possible
   (§3).
3. Recette manuelle dans le navigateur sur le jeu de démonstration (`load_demo`) :
   affichage à 375 px (mobile) et sur grand écran, accès au clavier.
4. Chaque écart trouvé est corrigé et testé, ou reporté avec une décision (§4).

## 2. Exigences fonctionnelles

| Exigence | Résultat | Preuve principale |
|----------|----------|-------------------|
| EF-01 Authentification (CA1 à CA4) | ✅ | `apps/accounts/tests/test_accounts.py` (connexion, TOTP obligatoire pour le RSSI, limitation `5/300s`, réinitialisation sans énumération) |
| EF-02 Organisations et membres | ✅ | `apps/organizations/tests` (404 hors organisation, dernier RSSI protégé) |
| EF-10 Étude de risques | ✅ | `apps/risk_core/tests` (statuts, gel, nouvelle version) |
| EF-11 Échelles de cotation | ✅ | `apps/risk_core/tests` (4 niveaux, matrice configurable) |
| EF-12 Registre des risques | ✅ | Filtres niveau / traitement / propriétaire et tri (`RegisterFilterForm`) |
| EF-20 Atelier 1 | ✅ **après correctif** | CA3 (lien socle ↔ conformité) manquait : voir §4, écart E1 |
| EF-21 Atelier 2 | ✅ | `apps/ebios/tests/test_strategic.py` |
| EF-22 Atelier 3 | ✅ | `apps/ebios/tests/test_threat.py` (niveau de menace, radar, seuils, menace résiduelle) |
| EF-23 Atelier 4 | ✅ | `apps/ebios/tests/test_register.py` |
| EF-24 Atelier 5 | ✅ | Matrice de synthèse, stratégie, lien « Ajouter une mesure » vers le plan (CA3) |
| EF-30 Plan de traitement | ✅ | `apps/treatment/tests/test_treatment.py` (« Mes actions », retard en texte et en couleur) |
| EF-31 Risque résiduel et acceptation | ✅ | `apps/treatment/tests/test_acceptance.py` |
| EF-40 Référentiels | ✅ | Chargés par migration ; évaluation liée à une version |
| EF-41 Évaluation de conformité | ✅ | `apps/compliance/tests/test_compliance.py` (taux par thème, mesure en un clic) |
| EF-42 SoA | ✅ | `apps/compliance/tests/test_soa.py` (justifications, versions figées) |
| EF-50 Tableau de bord | ✅ | `apps/dashboard/tests/test_dashboard.py` (alternatives textuelles) |
| EF-60 Démonstration | ✅ | `apps/demo/tests/test_demo.py` |

La matrice des permissions (§3 de `REQUIREMENTS.md`) est vérifiée par les tests d'accès
refusé de chaque module. Seule exception assumée : « Exporter les livrables » n'a pas encore
d'écran, les exports étant prévus en V3.

## 3. Exigences non fonctionnelles

| Exigence | Résultat | Vérification |
|----------|----------|--------------|
| ENF-SEC-1 à 6, 8 | ✅ | Tests d'autorisation par module ; `check --deploy` sans alerte (hors clé factice du contrôle) ; pages 403/404/500 sans trace technique |
| ENF-SEC-7 Dépendances | ✅ | `pip-audit` : aucune vulnérabilité connue (production et développement) ; `bandit` sans constat |
| ENF-UX-1 WCAG 2.2 AA | ✅ **après correctif** | Lien d'évitement, focus visible ; tableaux défilants inaccessibles au clavier : écart E2 |
| ENF-UX-2 Couleur seule | ✅ | Niveaux et retards toujours accompagnés d'un texte |
| ENF-UX-3 États | ✅ | États vides et messages sur chaque écran testé |
| ENF-UX-4 Responsive | ✅ | Aucun débordement horizontal de page à 375 px (tableau de bord, ateliers 1, 3, 5, registre, plan, conformité, SoA) |
| ENF-UX-5 Aide méthodologique | ✅ | Aide repliable sur chaque section des ateliers |
| ENF-Q-1, Q-2, Q-4 | ✅ | 839 tests ; `ruff` sans erreur ; installation en 6 commandes |
| ENF-Q-3 i18n | ❌ **écart E3** | Interface en français, mais aucun texte n'est marqué pour la traduction |
| ENF-Q-5 PostgreSQL | ⚠️ **écart E4** | Code prévu pour PostgreSQL (déclencheurs, verrous), mais jamais exécuté sur PostgreSQL |

## 4. Écarts

| ID | Écart | Traitement |
|----|-------|------------|
| E1 | EF-20 CA3 : le socle de sécurité n'était pas relié au module Conformité (reporté à l'étape 3b, puis oublié à l'étape 5a). | **Corrigé** : un référentiel du socle peut être relié à une évaluation de la même organisation ; l'atelier 1 affiche son taux et son nombre d'écarts. 16 tests, mutation 11/11. |
| E2 | WCAG 2.1.1 : sur petit écran, un tableau trop large défile dans son conteneur, que le clavier ne pouvait pas atteindre. | **Corrigé** (`static/js/app.js`) : seuls les conteneurs qui débordent reçoivent `tabindex="0"`, `role="region"` et un nom tiré de la légende du tableau. Vérifié dans le navigateur à 375 px et 1600 px. |
| E3 | ENF-Q-3 : textes non préparés pour la traduction. | **Décision à prendre** : chantier transversal (tous les gabarits et messages), lié à la traduction anglaise prévue en V3. |
| E4 | ENF-Q-5 : compatibilité PostgreSQL non vérifiée par exécution. | **Décision à prendre** : nécessite d'installer PostgreSQL en local (pas de Docker) ou une intégration continue. |

## 5. Limites de cette recette

- Pas d'audit par un lecteur d'écran réel (NVDA, Narrateur) ni d'outil automatique de type
  axe : les contrôles d'accessibilité reposent sur la structure HTML et les tests.
- Recette manuelle réalisée sur Chromium uniquement.
