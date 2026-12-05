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

/*
 * Thème clair / sombre (étape 18a). Le thème est déjà posé sur <html data-theme> par le
 * petit script de base.html, avant l'affichage. Ici : le bouton de bascule, qui mémorise
 * le choix sur l'appareil (localStorage : une préférence d'affichage, aucune donnée GRC).
 * Nom fixe « Thème sombre » ; l'état est annoncé par aria-pressed (bouton bascule).
 */
const themeToggle = document.querySelector("[data-theme-toggle]");
if (themeToggle) {
    const root = document.documentElement;
    const sync = () => themeToggle.setAttribute("aria-pressed", String(root.dataset.theme === "dark"));
    sync();
    themeToggle.hidden = false;
    themeToggle.addEventListener("click", () => {
        root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
        try {
            localStorage.setItem("theme", root.dataset.theme);
        } catch {
            // Stockage indisponible (navigation privée stricte) : le choix vaut pour la page.
        }
        sync();
    });
}

/*
 * Menu latéral sur petit écran : panneau qui s'ouvre par le bouton ☰.
 * Accessibilité : aria-expanded sur le bouton, focus déplacé dans le menu à l'ouverture,
 * fermeture par Échap, par le bouton ✕ ou par un clic sur le voile, focus rendu au bouton.
 */
const palette = document.getElementById("cmdk");
const sidebar = document.getElementById("sidebar");
const openButton = document.querySelector("[data-sidebar-open]");
if (sidebar && openButton) {
    const closers = document.querySelectorAll("[data-sidebar-close]");
    const backdrop = document.querySelector(".sidebar-backdrop");
    const setOpen = (open) => {
        sidebar.classList.toggle("is-open", open);
        openButton.setAttribute("aria-expanded", String(open));
        if (backdrop) backdrop.hidden = !open;
        if (open) {
            sidebar.querySelector("a, button")?.focus();
        } else {
            openButton.focus();
        }
    };
    openButton.hidden = false;
    for (const element of closers) {
        if (element.matches("button")) element.hidden = false;
        element.addEventListener("click", () => setOpen(false));
    }
    openButton.addEventListener("click", () => setOpen(true));
    document.addEventListener("keydown", (event) => {
        // Échap ferme d'abord la palette de recherche si elle est ouverte (elle est au-dessus).
        if (event.key === "Escape" && sidebar.classList.contains("is-open") && !palette?.open) {
            setOpen(false);
        }
    });
}

/*
 * Palette de recherche (étape 18c) : Ctrl K (⌘ K sur Mac) ou le bouton « Rechercher… ».
 * - <dialog> natif ouvert avec showModal() : focus piégé, fond inerte, Échap ferme, et le
 *   navigateur rend le focus à l'élément qui l'avait ;
 * - les résultats viennent du serveur (htmx, déclencheur « cmdk-open » puis à la frappe) :
 *   la page ne contient aucune donnée cachée, et les droits sont vérifiés côté serveur ;
 * - motif ARIA « combobox » : le focus reste dans le champ, ↑ ↓ déplacent l'option active
 *   (aria-activedescendant), Entrée ouvre l'option active ; sans option active, le
 *   formulaire envoie vers la page de recherche complète.
 * Sans JavaScript, le formulaire du menu latéral mène à cette même page.
 */
if (palette) {
    const input = document.getElementById("cmdk-input");
    const results = document.getElementById("cmdk-results");
    const status = palette.querySelector(".cmdk-status");
    const triggers = document.querySelectorAll("[data-cmdk-open]");
    const sidebarForm = document.querySelector(".sidebar-search");
    let active = -1;

    const options = () => Array.from(results.querySelectorAll("[role='option']"));

    const setActive = (index) => {
        const list = options();
        active = list.length ? (index + list.length) % list.length : -1;
        list.forEach((option, i) => option.setAttribute("aria-selected", String(i === active)));
        if (active >= 0) {
            input.setAttribute("aria-activedescendant", list[active].id);
            list[active].scrollIntoView({ block: "nearest" });
        } else {
            input.removeAttribute("aria-activedescendant");
        }
    };

    const announce = () => {
        const list = results.querySelector("[data-count]");
        const count = list ? Number(list.dataset.count) : 0;
        const key = count === 0 ? "templateNone" : count === 1 ? "templateOne" : "templateMany";
        status.textContent = status.dataset[key].replace("{count}", String(count));
    };

    const open = () => {
        if (palette.open) return;
        palette.showModal();
        input.value = "";
        input.focus();
        window.htmx?.trigger(input, "cmdk-open");  // pages accessibles, avant toute saisie
    };

    for (const trigger of triggers) {
        trigger.hidden = false;
        trigger.addEventListener("click", open);
    }
    if (sidebarForm) sidebarForm.hidden = true;  // remplacé par le bouton qui ouvre la palette

    document.addEventListener("keydown", (event) => {
        if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === "k") {
            event.preventDefault();  // Ctrl K : sinon, la barre de recherche du navigateur
            open();
        }
    });

    input.addEventListener("keydown", (event) => {
        if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            setActive(active + (event.key === "ArrowDown" ? 1 : -1));
        } else if (event.key === "Enter" && active >= 0) {
            event.preventDefault();
            window.location.assign(options()[active].href);
        }
    });

    // Survol à la souris : même repère visuel que le clavier.
    results.addEventListener("mousemove", (event) => {
        const option = event.target.closest("[role='option']");
        if (option) setActive(options().indexOf(option));
    });

    // Clic sur le fond assombri (en dehors du cadre) : fermeture.
    palette.addEventListener("click", (event) => {
        if (event.target === palette) palette.close();
    });

    results.addEventListener("htmx:afterSwap", () => {
        setActive(0);
        announce();
    });
}

