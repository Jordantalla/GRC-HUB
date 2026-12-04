"""
Écriture et vérification du journal d'audit.

Comment fonctionne le chaînage ?
--------------------------------
    événement n°1 : empreinte_1 = HMAC(clé, contenu_1 + "000...0")
    événement n°2 : empreinte_2 = HMAC(clé, contenu_2 + empreinte_1)
    événement n°3 : empreinte_3 = HMAC(clé, contenu_3 + empreinte_2)

Si quelqu'un modifie l'événement n°2 directement en base, son empreinte ne
correspond plus à son contenu, et l'événement n°3 ne pointe plus vers la bonne
empreinte : la vérification le signale. Sans la clé (stockée hors de la base),
l'attaquant ne peut pas recalculer des empreintes valides.

HMAC (Hash-based Message Authentication Code) = empreinte SHA-256 « signée » par
une clé secrète. Module standard de Python : aucune cryptographie maison.
"""

import hashlib
import hmac
import json
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.functional import Promise

from apps.i18n import reference_language

from .context import get_request_context
from .models import AuditAction, AuditEvent

GENESIS_HASH = "0" * 64  # « empreinte précédente » du tout premier événement


def _canonical_payload(event: AuditEvent) -> bytes:
    """
    Représentation CANONIQUE de l'événement : toujours les mêmes octets pour
    le même contenu (clés triées, format fixe). Indispensable pour qu'une
    vérification ultérieure recalcule exactement la même empreinte.
    """
    data = {
        "sequence": event.sequence,
        "occurred_at": event.occurred_at.isoformat(),
        "actor_id": str(event.actor_id) if event.actor_id else None,
        "actor_email": event.actor_email,
        "organization_id": str(event.organization_id) if event.organization_id else None,
        "action": event.action,
        "target_type": event.target_type,
        "target_id": event.target_id,
        "target_repr": event.target_repr,
        "changes": event.changes,
        "ip_address": event.ip_address,
        "user_agent": event.user_agent,
        "previous_hash": event.previous_hash,
    }
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def compute_hash(event: AuditEvent) -> str:
    key = settings.AUDIT_LOG_HMAC_KEY.encode()
    return hmac.new(key, _canonical_payload(event), hashlib.sha256).hexdigest()


def _lock_last_event() -> AuditEvent | None:
    """
    Verrouille le dernier événement de la chaîne : deux écritures simultanées ne
    peuvent pas s'accrocher au même maillon (sinon la chaîne se dédoublerait).

    On lit le dernier numéro, puis on verrouille CETTE ligne par sa clé (Oracle
    refuse un verrou combiné à `.first()`). Si un autre écrivain a ajouté un maillon
    pendant qu'on attendait le verrou, on recommence avec le nouveau dernier.
    Journal vide : la contrainte d'unicité de `sequence` arbitre les deux premiers.
    """
    while True:
        last_id = AuditEvent.objects.order_by("-sequence").values_list("pk", flat=True).first()
        if last_id is None:
            return None
        last = AuditEvent.objects.select_for_update().get(pk=last_id)
        if not AuditEvent.objects.filter(sequence__gt=last.sequence).exists():
            return last


@transaction.atomic
def record_event(
    *,
    action: AuditAction,
    actor=None,
    organization=None,
    target=None,
    target_repr: str = "",
    changes: dict | None = None,
    actor_email: str = "",
) -> AuditEvent:
    """
    Enregistre un événement à la suite de la chaîne.

    Appelé à l'intérieur de la transaction de l'action métier : si l'écriture du
    journal échoue, l'action est annulée elle aussi (« pas d'action sans trace »).

    Les libellés différés (`gettext_lazy`) reçus dans `changes` sont figés dans la
    langue de référence : le journal ne dépend pas de la langue de l'utilisateur.
    """
    with reference_language():
        changes = _resolve(changes or {})
        target_repr = str(target_repr or (target if target is not None else ""))
    last = _lock_last_event()
    request_context = get_request_context()

    event = AuditEvent(
        sequence=(last.sequence + 1) if last else 1,
        occurred_at=timezone.now(),
        actor=actor,
        actor_email=(actor.email if actor else actor_email)[:254],
        organization=organization,
        action=action,
        target_type=type(target).__name__ if target is not None else "",
        target_id=str(target.pk) if target is not None else "",
        target_repr=target_repr[:255],
        changes=changes,
        # Normalisée comme le fera la base (ex. adresses IPv6), pour que
        # l'empreinte calculée maintenant corresponde à la valeur relue plus tard.
        ip_address=AuditEvent._meta.get_field("ip_address").get_prep_value(
            request_context.ip_address
        ),
        user_agent=request_context.user_agent,
        previous_hash=last.hash if last else GENESIS_HASH,
    )
    event.hash = compute_hash(event)
    event.save()
    return event


def _resolve(value):
    """Convertit les libellés différés en texte (récursivement), sans toucher au reste."""
    if isinstance(value, Promise):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _resolve(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_resolve(v) for v in value]
    return value


@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    checked: int
    error: str = ""
    last_sequence: int = 0  # dernier maillon vérifié (« ancre » à conserver hors du système)
    last_hash: str = GENESIS_HASH


def verify_chain() -> VerificationResult:
    """
    Parcourt tout le journal dans l'ordre et vérifie chaque maillon.

    LIMITE CONNUE : supprimer les DERNIERS événements (troncature) laisse une
    chaîne cohérente. Parade : noter régulièrement le dernier maillon
    (last_sequence / last_hash) HORS du système, puis vérifier avec
    `verify_audit_log --min-sequence N` que le journal n'a pas raccourci.
    """
    expected_previous = GENESIS_HASH
    expected_sequence = 1
    checked = 0
    # iterator() lit les lignes par paquets : la mémoire reste faible même
    # avec des millions d'événements.
    for event in AuditEvent.objects.order_by("sequence").iterator(chunk_size=1000):
        if event.sequence != expected_sequence:
            return VerificationResult(
                False,
                checked,
                f"Événement manquant : n°{expected_sequence} attendu, n°{event.sequence} trouvé.",
            )
        if event.previous_hash != expected_previous:
            return VerificationResult(
                False, checked, f"Chaîne rompue à l'événement n°{event.sequence}."
            )
        # compare_digest : comparaison en temps constant (pas de fuite par le temps de réponse).
        if not hmac.compare_digest(event.hash, compute_hash(event)):
            return VerificationResult(
                False, checked, f"Contenu modifié à l'événement n°{event.sequence}."
            )
        expected_previous = event.hash
        expected_sequence += 1
        checked += 1
    return VerificationResult(True, checked, last_sequence=checked, last_hash=expected_previous)
