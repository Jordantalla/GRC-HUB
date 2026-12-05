# Système de design : jetons, thème sombre et menu accessible

> Guide pédagogique de l'étape 18a. Objectif : comprendre comment toute l'interface
> a changé d'apparence **sans toucher aux pages métier**, et pourquoi chaque choix
> respecte la sécurité (CSP stricte) et l'accessibilité (WCAG 2.2 AA).

## 1. Les jetons de design : une couleur = un nom

Au lieu d'écrire `#4f46e5` à cinquante endroits, la feuille `static/css/app.css`
déclare des **variables CSS** (on dit « jetons ») une seule fois :

```css
:root, [data-theme="light"] {
    --color-primary: #4f46e5;      /* indigo : boutons, liens actifs */
    --color-surface: #ffffff;      /* fond des cartes */
    --color-text: #18181b;
}
```

Puis chaque composant **utilise le nom**, jamais la valeur :

```css
.button { background: var(--color-primary); }
```

Avantage : pour changer l'identité visuelle, on modifie quelques lignes. C'est ce qui
a permis de garder les anciens noms (`--color-*`) en leur donnant de nouvelles
valeurs : les styles des modules (EBIOS, MEHARI, conformité…) ont suivi tout seuls.

## 2. Le thème sombre : redéfinir les jetons, pas les composants

Le thème sombre ne réécrit aucun bouton ni tableau. Il **redonne une autre valeur
aux mêmes jetons** :

```css
[data-theme="dark"] {
    --color-surface: #18181b;
    --color-text: #f4f4f5;
}
```

Il suffit donc de poser `data-theme="dark"` sur la balise `<html>`. Les couleurs de
niveaux de risque, du radar EBIOS et des graphiques ont, elles aussi, leurs jetons
(`--risk-1-bg`, `--radar-*`) : aucune couleur « en dur » ne subsiste.

**Contraste** : chaque paire texte/fond a été calculée dans les deux thèmes
(≥ 4,5:1 pour le texte, ≥ 3:1 pour les bordures de champs et l'anneau de focus,
critères WCAG 1.4.3 et 1.4.11). Un niveau de risque est toujours écrit en toutes
lettres, jamais signalé par la couleur seule (WCAG 1.4.1).

## 3. Pourquoi un petit script *bloquant* dans un fichier séparé

Le thème doit être posé **avant** que le navigateur dessine la page, sinon on voit un
éclair blanc avant le noir. D'habitude, on écrit trois lignes de JavaScript
directement dans `<head>`. Ici, c'est interdit :

- la **CSP** du projet (`script-src 'self'` + nonce) refuse tout script non prévu ;
- la règle du projet, vérifiée par `test_aucun_script_en_ligne`, interdit tout
  script écrit dans les gabarits.

Solution : un fichier minuscule, `static/js/theme-init.js`, chargé **sans** `defer`
ni `async`, et placé **avant** la feuille de style :

```html
<script src="{% static 'js/theme-init.js' %}"></script>
<link rel="stylesheet" href="{% static 'css/app.css' %}">
```

Il lit le choix enregistré (`localStorage`), sinon la préférence du système
(`prefers-color-scheme`), et ajoute la classe `js` à `<html>`. Le tout est dans un
`try … catch` : si le stockage est bloqué, la page s'affiche quand même. Le test
`tests/test_layout.py::TestTheme` vérifie cet ordre.

## 4. L'amélioration progressive

Une règle simple : **la page fonctionne sans JavaScript**, le JavaScript la rend
plus agréable.

| Élément | Sans JavaScript | Avec JavaScript |
|---------|-----------------|-----------------|
| Thème | Celui du système | Bouton de bascule, choix mémorisé |
| Menu sur mobile | Empilé au-dessus du contenu | Panneau coulissant |
| Menu du compte | `<details>` natif | Identique (rien à ajouter) |
| Déconnexion | Formulaire POST + jeton CSRF | Identique |

C'est pourquoi les boutons « thème » et « ouvrir le menu » portent l'attribut
`hidden` dans le gabarit : `app.js` ne les affiche que s'il peut les faire
fonctionner. Un bouton qui ne fait rien serait pire qu'un bouton absent.

Les styles du panneau mobile ne s'appliquent que sous `.js .sidebar` : sans la
classe `js`, aucun menu ne reste caché hors de l'écran.

## 5. Un menu mobile utilisable au clavier et au lecteur d'écran

Ouvrir un panneau ne suffit pas ; il faut que tout le monde puisse s'en servir :

- `aria-controls="sidebar"` et `aria-expanded` disent au lecteur d'écran ce que le
  bouton ouvre, et si c'est ouvert ;
- à l'ouverture, le **focus entre dans le menu** ; à la fermeture, il **revient sur
  le bouton** (sinon l'utilisateur du clavier est « perdu » en haut de la page) ;
- `Échap` ferme le panneau, tout comme un clic sur le fond assombri ;
- fermé, le panneau est en `visibility: hidden` : ses liens ne sont plus atteignables
  avec `Tab`.

Piège rencontré : la transition CSS de `visibility` retardait l'apparition du
panneau, et le focus ne pouvait pas y entrer. Correction : la visibilité change
**immédiatement à l'ouverture** et **après l'animation à la fermeture** :

```css
.js .sidebar { visibility: hidden; transition: transform .2s, visibility 0s linear .2s; }
.js .sidebar.is-open { visibility: visible; transition: transform .2s, visibility 0s; }
```

## 6. Le menu latéral n'affiche que ce qui est permis

Les liens « Membres » (RSSI) et « Journal d'audit » (RSSI, auditeur) n'apparaissent
que si le rôle a la permission (`can.org_manage_members`, `can.audit_view`). C'est du
**confort**, pas de la sécurité : chaque vue vérifie de nouveau la permission côté
serveur. Les tests `TestMenuLateral` vérifient l'affichage pour chaque rôle.

## 7. Les icônes : un seul fichier, aucune requête

`templates/includes/icons.html` contient un « sprite » SVG : chaque icône est un
`<symbol id="i-…">`, réutilisé par `<use href="#i-risk">`. Pas de police d'icônes,
pas de bibliothèque externe, pas d'appel réseau. Les icônes sont **décoratives** :
elles portent `aria-hidden="true"`, et le texte du lien reste le nom lu à voix haute.

## À retenir

1. Nommer les couleurs (jetons) avant de les utiliser.
2. Un thème = un jeu de valeurs pour les mêmes jetons.
3. Sous une CSP stricte, même trois lignes de script vont dans un fichier.
4. Ce que le JavaScript ajoute doit pouvoir manquer sans rien casser.
5. Un menu accessible gère le focus, `Échap` et `aria-expanded`.
