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

/*
 * Tableaux larges (WCAG 2.1.1 « Clavier ») : sur petit écran, un tableau trop large
 * défile dans son conteneur .table-wrapper. Sans souris ni écran tactile, il faut
 * pouvoir atteindre ce conteneur avec Tab pour le faire défiler avec les flèches.
 *
 * On ne rend atteignables QUE les conteneurs qui débordent vraiment : ajouter un arrêt
 * de tabulation inutile sur chaque tableau ralentirait la navigation au clavier.
 * Le conteneur reçoit un rôle « region » et un nom (la légende du tableau) pour que
 * le lecteur d'écran annonce ce qui a reçu le focus.
 */
function updateScrollableTables(root = document) {
    for (const wrapper of root.querySelectorAll(".table-wrapper")) {
        const overflows = wrapper.scrollWidth > wrapper.clientWidth + 1;
        if (overflows && !wrapper.hasAttribute("tabindex")) {
            const caption = wrapper.querySelector("caption")?.textContent.trim();
            wrapper.setAttribute("tabindex", "0");
            wrapper.setAttribute("role", "region");
            wrapper.setAttribute(
                "aria-label",
                caption ? `${caption} (tableau défilant)` : "Tableau défilant",
            );
            wrapper.dataset.scrollable = "true";
        } else if (!overflows && wrapper.dataset.scrollable) {
            // Écran agrandi : le tableau tient de nouveau, on retire l'arrêt de tabulation.
            wrapper.removeAttribute("tabindex");
            wrapper.removeAttribute("role");
            wrapper.removeAttribute("aria-label");
            delete wrapper.dataset.scrollable;
        }
    }
}

updateScrollableTables();  // script chargé avec « defer » : le document est prêt
document.addEventListener("htmx:afterSwap", () => updateScrollableTables());

let resizeTimer;
window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(updateScrollableTables, 200);
});
