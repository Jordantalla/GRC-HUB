"""
Contexte de la requête en cours (adresse IP, navigateur) pour le journal d'audit.

Problème : les services métier (ex. change_role) ne reçoivent pas l'objet
`request`, et on ne veut pas le leur passer partout.

Solution : un middleware place ces informations dans une « variable de contexte »
(contextvars), propre à chaque requête, même si plusieurs requêtes sont traitées
en parallèle. Le service d'audit la lit au moment d'enregistrer un événement.
"""

from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class RequestContext:
    ip_address: str | None = None
    user_agent: str = ""


_EMPTY = RequestContext()  # hors requête HTTP (commande, test...) : pas d'IP
_current: ContextVar[RequestContext | None] = ContextVar("audit_request_context", default=None)


def get_request_context() -> RequestContext:
    return _current.get() or _EMPTY


def context_from_request(request) -> RequestContext:
    # SÉCURITÉ : on utilise REMOTE_ADDR (adresse vue par le serveur) et PAS
    # l'en-tête X-Forwarded-For, que n'importe quel client peut falsifier.
    # Derrière un proxy de confiance en production, il faudra le configurer
    # explicitement (voir DEPLOYMENT.md, V3).
    return RequestContext(
        ip_address=request.META.get("REMOTE_ADDR") or None,
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:255],
    )


class AuditContextMiddleware:
    """Enregistre le contexte de la requête pendant toute sa durée."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _current.set(context_from_request(request))
        try:
            return self.get_response(request)
        finally:
            _current.reset(token)  # on nettoie, quoi qu'il arrive
