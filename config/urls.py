"""
Table de routage principale : associe chaque début d'URL à un module.

    /                 -> redirection vers la liste des organisations
    /comptes/...      -> connexion, mot de passe, double authentification (allauth)
    /org/...          -> organisations et, plus tard, tout le contenu métier
    /admin-plateforme/ -> interface d'administration Django
"""

from allauth.account.decorators import secure_admin_login
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from apps.accounts.views import SetAssistantView, SetLanguageView

# SÉCURITÉ : l'administration Django possède sa propre page de connexion, qui
# ignore la double authentification. On la remplace par celle d'allauth pour
# qu'il n'existe qu'UNE seule porte d'entrée, protégée par le MFA.
admin.site.login = secure_admin_login(admin.site.login)
admin.site.site_header = "Administration de la plateforme GRC"

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="organizations:list"), name="home"),
    path("comptes/", include("allauth.urls")),
    path("langue/", SetLanguageView.as_view(), name="set_language"),
    path("assistant/", SetAssistantView.as_view(), name="set_assistant"),
    path("org/", include("apps.organizations.urls")),
    path("org/<uuid:org_id>/journal/", include("apps.audit_log.urls")),
    path("org/<uuid:org_id>/etudes/", include("apps.risk_core.urls")),
    path("org/<uuid:org_id>/traitement/", include("apps.treatment.urls")),
    path("org/<uuid:org_id>/conformite/", include("apps.compliance.urls")),
    path("org/<uuid:org_id>/tableau-de-bord/", include("apps.dashboard.urls")),
    path("org/<uuid:org_id>/audits/", include("apps.audits.urls")),
    path("org/<uuid:org_id>/livrables/", include("apps.exports.urls")),
    path("org/<uuid:org_id>/indicateurs/", include("apps.indicators.urls")),
    path("org/<uuid:org_id>/recherche/", include("apps.search.urls")),
    path(
        "org/<uuid:org_id>/etudes/<uuid:study_id>/",
        include("apps.ebios.urls"),
    ),
    path(
        "org/<uuid:org_id>/etudes/<uuid:study_id>/controle/",
        include("apps.assistant.urls"),
    ),
    path(
        "org/<uuid:org_id>/etudes/<uuid:study_id>/mehari/",
        include("apps.mehari.urls"),
    ),
    path(
        "org/<uuid:org_id>/etudes/<uuid:study_id>/revues/",
        include("apps.reviews.urls"),
    ),
    # Adresse non standard : réduit le bruit des robots qui ciblent "/admin/".
    # Ce n'est PAS une mesure de sécurité en soi (sécurité par l'obscurité) :
    # la vraie protection reste l'authentification forte des administrateurs.
    path("admin-plateforme/", admin.site.urls),
]
