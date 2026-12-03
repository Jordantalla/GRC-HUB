# Bibliothèques JavaScript tierces

Fichiers servis **depuis notre propre serveur** (jamais depuis un CDN), pour que la
politique CSP reste limitée à `'self'` et qu'aucun tiers ne puisse modifier le code
exécuté dans le navigateur des utilisateurs.

| Fichier | Version | Licence | Source | Intégrité vérifiée le |
|---------|---------|---------|--------|-----------------------|
| `htmx-2.0.11.min.js` | 2.0.11 | 0BSD | npm `htmx.org`, via jsDelivr | 2026-12-03 |

Vérifications effectuées avant intégration :
- SHA-256 identique à l'empreinte publiée par jsDelivr
  (`1v3HXyBOa976mbab8ebUrGm4o2T3eSn0XBNHa0AA9xc=`) ;
- fichier identique octet pour octet à la copie distribuée par unpkg (seconde source).

L'empreinte SRI (sha384) est déclarée dans `templates/base.html` ; un test
automatisé (`tests/test_frontend.py`) vérifie qu'elle correspond au fichier.
Pour mettre à jour : télécharger la nouvelle version, refaire ces vérifications,
renommer le fichier avec sa version et mettre à jour l'empreinte SRI.
