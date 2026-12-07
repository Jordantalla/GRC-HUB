"""
Préférences personnelles, en POST seulement, protégées par le jeton CSRF :
langue (étape 17) et assistant méthodologique (EF-100).
"""

from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseBadRequest, HttpResponseRedirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View

from .middleware import SUPPORTED

COOKIE_MAX_AGE = 365 * 24 * 3600


def safe_next(request) -> str:
    """
    Retour à la page d'origine, seulement si elle est sur ce site (anti-redirection
    ouverte : un lien piégé ne peut pas renvoyer vers un site tiers).
    """
    target = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        target = reverse("home")
    return target


class SetLanguageView(View):
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        language = request.POST.get("language")
        if language not in SUPPORTED:
            return HttpResponseBadRequest()
        target = safe_next(request)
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


class SetAssistantView(LoginRequiredMixin, View):
    """
    Active ou désactive l'un des deux interrupteurs de l'assistant (EF-100 CA2), pour la
    personne connectée seulement : « checks » (contrôles de cohérence) ou « suggestions ».
    « 1 » active, « 0 » désactive ; tout le reste est refusé (un seul interrupteur à la fois).
    """

    http_method_names = ["post"]
    SWITCHES = {"checks": "assistant_checks", "suggestions": "assistant_suggestions"}

    def post(self, request, *args, **kwargs):
        sent = [name for name in self.SWITCHES if name in request.POST]
        if len(sent) != 1 or request.POST[sent[0]] not in ("0", "1"):
            return HttpResponseBadRequest()
        field = self.SWITCHES[sent[0]]
        enabled = request.POST[sent[0]] == "1"
        if getattr(request.user, field) != enabled:
            setattr(request.user, field, enabled)
            request.user.save(update_fields=[field])
        return HttpResponseRedirect(safe_next(request))
