/*
 * Comportements JavaScript de l'application.
 *
 * Règle du projet : l'application doit rester UTILISABLE SANS JavaScript
 * (amélioration progressive). Ce fichier n'ajoute que du confort.
 * Aucun script « en ligne » dans les gabarits : tout le JavaScript est ici,
 * ce qui permet une CSP stricte (script-src 'self').
 */
"use strict";

/*
 * Accessibilité après une mise à jour partielle par htmx :
 * le bouton sur lequel l'utilisateur venait d'appuyer a été remplacé par du
 * nouveau contenu, donc le « focus » clavier serait perdu (il retomberait en
 * haut de la page). On le replace sur le premier champ du contenu inséré.
 *
 * Attention : querySelector renvoie le premier élément correspondant DANS L'ORDRE
 * DU DOCUMENT. Le jeton CSRF (<input type="hidden">) précède la liste déroulante
 * et ne peut pas recevoir le focus : il faut donc l'exclure explicitement.
 */
const FOCUSABLE = "select, textarea, input:not([type=hidden]), button";

document.addEventListener("htmx:afterSwap", (event) => {
    let target = event.detail.target;
    if (target && !target.isConnected && target.id) {
        // Remplacement complet (outerHTML) : l'ancien élément a disparu, on
        // retrouve le nouveau grâce à son identifiant.
        target = document.getElementById(target.id);
    }
    target?.querySelector(FOCUSABLE)?.focus();
});
