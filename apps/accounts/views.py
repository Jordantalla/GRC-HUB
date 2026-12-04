"""Sélecteur de langue (étape 17) : POST seulement, protégé par le jeton CSRF."""

from django.conf import settings
from django.http import HttpResponseBadRequest, HttpResponseRedirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View

from .middleware import SUPPORTED

COOKIE_MAX_AGE = 365 * 24 * 3600


class SetLanguageView(View):
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        language = request.POST.get("language")
        if language not in SUPPORTED:
            return HttpResponseBadRequest()
        # Retour à la page d'origine, seulement si elle est sur ce site (anti-redirection
        # ouverte : un lien piégé ne peut pas renvoyer vers un site tiers).
        target = request.POST.get("next", "")
        if not url_has_allowed_host_and_scheme(
            target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            target = reverse("home")
        if request.user.is_authenticated and request.user.language != language:
            request.user.language = language
            request.user.save(update_fields=["language"])
        response = HttpResponseRedirect(target)
        response.set_cookie(
            settings.LANGUAGE_COOKIE_NAME,
            language,
            max_age=COOKIE_MAX_AGE,
            secure=settings.LANGUAGE_COOKIE_SECURE,
            httponly=settings.LANGUAGE_COOKIE_HTTPONLY,
            samesite=settings.LANGUAGE_COOKIE_SAMESITE,
        )
        return response
