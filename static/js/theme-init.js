/*
 * Thème et classe « js », posés AVANT l'affichage de la page (étape 18a).
 *
 * Ce fichier est chargé SANS « defer » dans <head> : il s'exécute avant que le navigateur
 * dessine la page. Sans lui, un utilisateur en thème sombre verrait un éclair blanc, et le
 * menu latéral sauterait sur mobile. Il reste minuscule pour ne pas retarder l'affichage.
 * Fichier séparé (et non script en ligne) : la CSP n'autorise que nos propres fichiers.
 */
"use strict";
document.documentElement.classList.add("js");
try {
    let theme = localStorage.getItem("theme");
    if (theme !== "light" && theme !== "dark") {
        theme = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    }
    document.documentElement.dataset.theme = theme;
} catch {
    // Stockage indisponible : le thème clair par défaut s'applique.
}
