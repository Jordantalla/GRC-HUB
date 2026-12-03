# Étape 2 (partie 2) — Système de design et htmx

> Guide pédagogique. Objectif : comprendre comment rendre une page **plus
> confortable** (pas de rechargement complet) **sans** affaiblir la sécurité ni
> l'accessibilité, et pourquoi on a choisi de **ne pas** ajouter certains outils.

## Sommaire

1. [Le problème : le rechargement complet](#1-le-problème--le-rechargement-complet)
2. [Choisir ses outils, c'est aussi renoncer](#2-choisir-ses-outils-cest-aussi-renoncer)
3. [Le système de design : des jetons CSS](#3-le-système-de-design--des-jetons-css)
4. [htmx en une phrase](#4-htmx-en-une-phrase)
5. [Servir la bibliothèque soi-même : SRI](#5-servir-la-bibliothèque-soi-même--sri)
6. [Une configuration durcie](#6-une-configuration-durcie)
7. [L'amélioration progressive](#7-lamélioration-progressive)
8. [Côté Django : une vue, deux réponses](#8-côté-django--une-vue-deux-réponses)
9. [Le message « hors bande » (OOB)](#9-le-message--hors-bande--oob)
10. [Accessibilité : ne pas perdre le focus](#10-accessibilité--ne-pas-perdre-le-focus)
11. [Limites connues](#11-limites-connues)
12. [Exercices](#12-exercices)
13. [Questions d'entretien](#13-questions-dentretien)

---

## 1. Le problème : le rechargement complet

Sans JavaScript, changer le rôle d'un membre se passe ainsi : le navigateur envoie le
formulaire (POST), le serveur répond « va voir la page des membres » (redirection 302),
et le navigateur **recharge toute la page**. Cela fonctionne, mais l'écran clignote,
la position de défilement est perdue et l'utilisateur au clavier repart du haut de la page.

Sur les futurs écrans métier (registre des risques, déclaration d'applicabilité avec des
dizaines de lignes), ce confort deviendra important.

---

## 2. Choisir ses outils, c'est aussi renoncer

L'architecture initiale prévoyait **Tailwind CSS**, **Alpine.js** et **htmx**. Après analyse,
seul htmx a été retenu :

| Outil | Décision | Pourquoi |
|-------|----------|----------|
| Tailwind | Écarté | Nos jetons CSS existants suffisent. Tailwind imposerait un exécutable de compilation et une étape de « build » de plus. |
| Alpine.js | Écarté | Sa version standard évalue du code écrit dans les attributs HTML (`x-on:click="ouvert = !ouvert"`). Cela exige `'unsafe-eval'` dans la CSP, c'est-à-dire **affaiblir** notre protection contre le XSS. |
| htmx | Retenu | Couvre le besoin réel (mises à jour partielles) et peut fonctionner **sans** `eval`. |

> **À retenir** — Chaque dépendance est du code que vous n'avez pas écrit mais dont vous
> êtes responsable (principes YAGNI et KISS, menace E3 du modèle de menace). Savoir
> justifier un **refus** est une compétence aussi valorisée que savoir intégrer un outil.

---

## 3. Le système de design : des jetons CSS

Un **jeton de design** est une valeur nommée, définie une seule fois et réutilisée
partout. Dans `static/css/app.css` :

```css
:root {
    --color-primary: #1f4fa3;       /* contraste ~7:1 avec le blanc */
    --radius: 0.5rem;
}
.btn-primary { background: var(--color-primary); }
```

Changer `--color-primary` modifie tous les boutons d'un coup : cohérence garantie,
aucune couleur « au hasard ». C'est exactement ce que fait Tailwind… sans l'outil.

---

## 4. htmx en une phrase

htmx permet à **n'importe quel élément HTML** d'envoyer une requête et de remplacer une
partie de la page par la réponse, grâce à des attributs :

```html
<form hx-post="/…/role/"          <!-- envoie le formulaire en POST, en arrière-plan -->
      hx-target="#member-42"      <!-- l'élément à remplacer                         -->
      hx-swap="outerHTML">        <!-- remplacer l'élément entier (balise comprise)  -->
```

Le serveur renvoie du **HTML** (pas du JSON) : toute la logique reste côté Django, avec
ses protections (échappement automatique, CSRF, permissions).

---

## 5. Servir la bibliothèque soi-même : SRI

On aurait pu écrire `<script src="https://cdn.exemple/htmx.js">`. Problèmes :

- si le CDN est compromis, le code malveillant s'exécute chez **tous** nos utilisateurs ;
- le CDN apprend quelles pages nos utilisateurs visitent ;
- la CSP devrait autoriser un domaine tiers.

Nous servons donc le fichier depuis `static/js/vendor/`, **et** nous ajoutons une
empreinte d'intégrité (*Subresource Integrity*) :

```html
<script src="/static/js/vendor/htmx-2.0.11.min.js"
        integrity="sha384-2OatzQy1H+Zd…" defer></script>
```

Le navigateur calcule l'empreinte SHA-384 du fichier reçu et **refuse de l'exécuter** si
elle diffère. Avant l'intégration, l'empreinte a été comparée à celle publiée par
jsDelivr, et le fichier à la copie d'unpkg (deux sources indépendantes).

Le test `test_empreinte_sri_conforme_au_fichier_htmx` (`tests/test_frontend.py`)
recalcule l'empreinte : si quelqu'un remplace le fichier sans mettre à jour le gabarit,
le test échoue **avant** que l'application ne casse.

---

## 6. Une configuration durcie

htmx se configure par une balise `<meta name="htmx-config">` dans `templates/base.html` :

| Option | Valeur | Effet |
|--------|--------|-------|
| `allowEval` | `false` | htmx n'exécute jamais de code construit à partir de texte → compatible avec notre CSP sans `'unsafe-eval'`. |
| `allowScriptTags` | `false` | Un `<script>` présent dans une réponse n'est pas exécuté. |
| `includeIndicatorStyles` | `false` | htmx n'injecte pas de `<style>` (bloqué par la CSP de toute façon). |
| `historyCacheSize` | `0` | Par défaut, htmx copie les pages dans le `localStorage` pour le bouton « Précédent ». Des données GRC sensibles y resteraient après déconnexion → désactivé. |
| `refreshOnHistoryMiss` | `true` | Sans ce cache, « Précédent » recharge simplement la page depuis le serveur. |
| `selfRequestsOnly` | `true` | htmx refuse de contacter un autre domaine que le nôtre. |

Le test `test_configuration_htmx_durcie` vérifie ces valeurs.

---

## 7. L'amélioration progressive

Regardez `templates/organizations/_member_row.html` : le formulaire garde **à la fois**
`action`/`method` (HTML classique) **et** `hx-post` (htmx).

- htmx ne s'est pas chargé (réseau lent, empreinte invalide, JavaScript désactivé) ?
  → le formulaire fonctionne comme avant, avec rechargement.
- htmx est là ? → mise à jour de la seule ligne.

L'application reste **utilisable sans JavaScript** : le JavaScript n'ajoute que du confort.

`hx-disabled-elt="find button"` désactive le bouton pendant l'envoi : impossible de
soumettre deux fois par un double-clic.

---

## 8. Côté Django : une vue, deux réponses

htmx ajoute l'en-tête `HX-Request: true` à ses requêtes. La vue
`MemberRoleUpdateView` (`apps/organizations/views.py`) choisit le **format** de la
réponse selon cet en-tête :

```python
def _respond(self, target):
    if not _is_htmx(self.request):
        return HttpResponseRedirect(_members_url(self.organization))  # page complète
    target.refresh_from_db()  # relire le rôle RÉELLEMENT enregistré
    return render(self.request, "organizations/_member_row_htmx.html", {...})  # fragment
```

Trois points importants :

1. **L'en-tête ne donne aucun droit.** N'importe qui peut l'envoyer. Les contrôles
   (connexion, appartenance, MFA, permission) sont faits **avant**, par
   `OrganizationAccessMixin`, exactement comme sans htmx. Le test
   `test_htmx_ne_contourne_pas_les_droits` le prouve.
2. **`refresh_from_db()`** : en cas de refus (ex. modifier son propre rôle), la ligne
   renvoyée affiche le rôle réel et non le choix refusé.
3. **Un seul gabarit de ligne** (`_member_row.html`) sert à la page complète et au
   fragment : aucune duplication (DRY).

---

## 9. Le message « hors bande » (OOB)

La réponse doit mettre à jour **deux** endroits : la ligne du tableau **et** la zone de
messages en haut de page. `_member_row_htmx.html` contient :

```html
{% include "organizations/_member_row.html" %}        {# va dans hx-target #}
<div id="messages" hx-swap-oob="innerHTML">…</div>   {# va dans #messages, ailleurs #}
```

`hx-swap-oob` (*out-of-band*) dit à htmx : « cet élément ne va pas dans la cible, place-le
dans l'élément de la page qui porte le même `id` ». Comme `#messages` porte
`aria-live="polite"`, les lecteurs d'écran annoncent « Succès : le rôle de … ».

---

## 10. Accessibilité : ne pas perdre le focus

Quand htmx remplace la ligne, le bouton sur lequel l'utilisateur venait d'appuyer
**disparaît** : le focus clavier retombe sur `<body>`, en haut de la page (critère
WCAG 2.4.3 « Parcours du focus »). `static/js/app.js` écoute l'événement
`htmx:afterSwap` et replace le focus dans la nouvelle ligne.

**Bogue trouvé pendant la vérification dans le navigateur** : la première version
cherchait `"select, input, button"`. Or `querySelector` renvoie le premier élément
**dans l'ordre du document**, et le premier `input` de la ligne est le jeton CSRF
caché, qui ne peut pas recevoir le focus. Le focus était donc perdu. Correction :

```js
const FOCUSABLE = "select, textarea, input:not([type=hidden]), button";
```

> **Leçon** — Les tests automatisés passaient tous : ils vérifient le HTML renvoyé
> par le serveur, pas le comportement du navigateur. D'où la règle : *un build réussi
> ne prouve pas que l'interface fonctionne* ; il faut aussi la tester réellement.

---

## 11. Limites connues

| Limite | Parade actuelle | À faire |
|--------|-----------------|---------|
| Pas de tests automatisés du JavaScript (focus, échanges htmx). | Vérification manuelle dans le navigateur. | Tests de bout en bout (Playwright) avant les écrans métier. |
| Mise à jour de htmx manuelle, sans alerte de vulnérabilité automatique (RR9). | Procédure dans `static/js/vendor/README.md`. | Surveiller les avis de sécurité de htmx. |
| Une seule interaction utilise htmx pour l'instant. | — | Généraliser aux écrans métier. |

---

## 12. Exercices

1. **Observation** — Ouvrez les outils de développement du navigateur (F12), onglet
   « Réseau », puis changez un rôle. Repérez l'en-tête `HX-Request` et la réponse :
   pourquoi ne contient-elle pas `<html>` ?
2. **Amélioration progressive** — Désactivez JavaScript dans le navigateur et changez
   un rôle. Que se passe-t-il ? Quel code Python est exécuté à la place ?
3. **SRI** — Ajoutez un espace à la fin de `htmx-2.0.11.min.js`, lancez `pytest
   tests/test_frontend.py`, puis rechargez la page avec la console ouverte. Annulez
   ensuite la modification.
4. **Réflexion** — Pourquoi `historyCacheSize: 0` est-il important sur un poste partagé ?

---

## 13. Questions d'entretien

- « Pourquoi ne pas charger vos bibliothèques depuis un CDN ? Qu'est-ce que le SRI ? »
- « Comment votre CSP influence-t-elle le choix de vos bibliothèques front-end ? »
- « Un attaquant peut envoyer l'en-tête `HX-Request`. Est-ce un problème ? »
- « Qu'est-ce que l'amélioration progressive, et pourquoi l'appliquer ? »
- « Comment gérez-vous le focus clavier après une mise à jour partielle de la page ? »
