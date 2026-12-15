# Système de design de GRC-HUB — direction « Registre »

Politique de référence : instructions « Adaptive Design System » de l'utilisateur
(produit d'abord, pas d'esthétique générée par défaut). Ce document dit ce qui a été
décidé pour GRC-HUB, pourquoi, et comment l'appliquer. Les valeurs exactes vivent
dans `static/css/app.css` (jetons) : ce document ne les recopie pas toutes.

## 1. Produit et utilisateurs

- **Produit** : conduire des analyses de risques (EBIOS RM, MEHARI), tenir un registre,
  suivre un plan de traitement et prouver la conformité (ISO/IEC 27001, NIS2).
- **Utilisateurs** : RSSI, risk managers, contributeurs, auditeurs, lecteurs, souvent en
  PME ou en établissement de santé ; niveaux d'expertise variés.
- **Attentes du domaine** : preuve, traçabilité, précision, lisibilité de la gravité.

## 2. Direction retenue : « Registre » (décidée le 2026-12-15)

L'application doit ressembler à un **dossier de travail** qu'on pourrait poser devant un
auditeur, pas à une vitrine SaaS. Alternatives écartées : « Console » (dense et sombre :
cliché, hostile aux non-experts) et « Guidé » (trop peu dense pour les experts) ; le
guidage par étapes de cette dernière est repris dans les ateliers.

| Fondation | Règle | Raison |
|-----------|-------|--------|
| Couleur | Papier légèrement chaud, encre presque noire, **une seule** couleur d'action (bleu-vert encre). Couleurs d'état et de risque réservées à leur sens. | Sérieux, sobre ; la couleur signale, elle ne décore pas. |
| Sombre | Gris chauds neutres, pas de bleu nuit. | Même feuille, lue de nuit. |
| Typographie | Police du système ; chiffres tabulaires partout ; références (R1, M8, A.8.13) en monospace. | Aucun chargement externe ; colonnes de chiffres alignées. |
| Formes | Arrondis 2 à 4 px ; **aucune ombre** sauf éléments flottants (palette de recherche, menu mobile). | La hiérarchie vient des filets et des titres, pas de l'élévation. |
| Sections | Un titre et un **filet d'encre** (`.card` par défaut, `.content > h2`). | Pas de boîte autour de chaque bloc. |
| Boîtes | Réservées aux éléments qu'on parcourt et ouvre : organisations, ateliers. | Une boîte = un objet. |
| Étiquettes | Badges et pastilles rectangulaires ; le texte dit toujours l'état. | Pas de pilules ; jamais la couleur seule (WCAG 1.4.1). |
| Messages | Bande colorée à gauche + libellé (« Succès : »). | Lisible sans la couleur. |
| Navigation | Page courante : fond teinté **et** trait à gauche. | Repère non coloré. |
| Marque | Le mot « GRC-HUB » seul. | Pas d'icône décorative. |

## 3. Composants

- **Boutons** : `.btn` (secondaire, par défaut), `.btn-primary` (une action principale par
  écran ou par ligne en attente de décision), `.btn-danger` (destructif, confirmé), `.btn-ghost`.
  À plat, sans ombre, zone cliquable ≥ 36 px.
- **Tableaux** : premier choix pour comparer des enregistrements ; en-tête sur fond de marge,
  défilement horizontal dans leur cadre sur petit écran.
- **Niveaux de risque** (`.risk-*`, `.level-*`) : aplat + nom du niveau écrit.
- **Relevé de chiffres** (`.kpis`, liste de définitions) : une ligne entre deux filets,
  colonnes séparées par un filet fin ; 2 colonnes sous 75rem, 1 sous 30rem. Pas de tuiles.
- **Liste « À traiter »** (`.inbox`) : un point par ligne, trait de gravité à gauche
  (`.tone-line-*`) et état écrit dans une étiquette ; pas d'icône en pastille.
- **Références** (`.ref-cell` en tableau, `.ref` en ligne) : monospace, gras, sans retour à la ligne.
- **Index de rubriques** (`.index-list`) : une ligne par entrée (titre-lien, description),
  filets fins ; remplace les grilles de cartes « modules ».
- **États vides** (`.empty-state`) : note alignée à gauche, fond de marge et bande grise ;
  dit ce qui manque et quoi faire. Pas d'encadré centré en pointillés.
- **Légendes de tableau** : alignées à gauche, en gras.
- **Formulaires** : libellé visible, aide et erreur reliées au champ (`includes/field.html`).

## 4. Règles à respecter

1. Aucune couleur en dur hors des jetons.
2. Pas de dégradé, d'ombre décorative, de pilule, d'icône sans fonction.
3. Un nouvel écran réutilise les composants existants avant d'en créer.
4. Chaque état est prévu : vide, erreur, lecture seule, droits insuffisants, désactivé.
5. Contrastes vérifiés dans les deux thèmes (texte ≥ 4,5:1, bordures de champ et focus ≥ 3:1).
6. Revue du rendu réel (largeur bureau, tablette, 320 px ; deux thèmes) avant de livrer.

## 5. Suivi

| Étape | Contenu | État |
|-------|---------|------|
| 1 | Jetons, composants de base, structure (barre du haut, menu, marque, connexion) | Fait |
| 2 | Écrans clés : tableau de bord réordonné (« À traiter » et échéances d'abord, relevé de chiffres en une ligne, sans salutation), références en monospace dans les registres (risques, mesures, acceptations, non-conformités) ; fiche d'étude, ateliers, traitement et conformité vérifiés sans changement nécessaire | Fait |
| 3 | Accueil d'organisation (index au lieu de cartes), états vides, recherche (icônes décoratives retirées), journal d'audit (dates sur une ligne), légendes de tableau ; revue de 17 écrans à 320, 768 et 1280 px dans les deux thèmes, sans débordement ; contrastes, focus visible, lien d'évitement et réduction des animations vérifiés | Fait |
