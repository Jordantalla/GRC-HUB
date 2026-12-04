"""
Langue de l'interface (étape 17).

Ordre de priorité : la langue enregistrée sur le compte ; avant connexion, le cookie
posé par le sélecteur ; sinon le français. La langue du navigateur (Accept-Language)
n'est volontairement PAS utilisée : l'utilisateur choisit (décision de l'étape 17).
"""

from django.conf import settings
from django.utils import translation
from django.utils.cache import patch_vary_headers

SUPPORTED = {code for code, _ in settings.LANGUAGES}


def language_for(request) -> str:
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated and user.language in SUPPORTED:
        return user.language
    cookie = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME)
    return cookie if cookie in SUPPORTED else settings.LANGUAGE_CODE


class UserLanguageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        language = language_for(request)
        translation.activate(language)
        request.LANGUAGE_CODE = language
        response = self.get_response(request)
        response.headers.setdefault("Content-Language", language)
        # La réponse dépend du cookie de langue : un cache ne doit pas la resservir
        # à un utilisateur qui a choisi l'autre langue.
        patch_vary_headers(response, ["Cookie"])
        translation.deactivate()
        return response
