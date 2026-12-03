"""
Récepteurs de signaux : enregistrent les événements de SÉCURITÉ des comptes.

Un « signal » est une notification émise par Django ou allauth quand quelque
chose se produit (connexion, échec, activation du MFA...). On s'y abonne avec
@receiver : notre fonction est appelée automatiquement. Avantage : aucune
modification du code d'allauth n'est nécessaire.
"""

from allauth.account import signals as account_signals
from allauth.mfa import signals as mfa_signals
from django.contrib.auth import signals as auth_signals
from django.dispatch import receiver

from .models import AuditAction
from .services import record_event


@receiver(auth_signals.user_logged_in)
def on_login(sender, request, user, **kwargs):
    record_event(action=AuditAction.LOGIN, actor=user, target=user)


@receiver(auth_signals.user_logged_out)
def on_logout(sender, request, user, **kwargs):
    if user is not None:  # déconnexion d'une session déjà expirée : rien à tracer
        record_event(action=AuditAction.LOGOUT, actor=user, target=user)


@receiver(auth_signals.user_login_failed)
def on_login_failed(sender, credentials, request=None, **kwargs):
    # Django a déjà masqué le mot de passe dans `credentials` ("********").
    # On ne conserve QUE l'identifiant saisi, utile pour détecter une attaque
    # par force brute ciblant un compte. Jamais le mot de passe.
    attempted = str(credentials.get("email") or credentials.get("username") or "")[:254]
    record_event(
        action=AuditAction.LOGIN_FAILED,
        actor_email=attempted,
        changes={"identifiant_saisi": attempted},
    )


@receiver(account_signals.password_changed)
def on_password_changed(sender, request, user, **kwargs):
    record_event(action=AuditAction.PASSWORD_CHANGED, actor=user, target=user)


@receiver(account_signals.password_reset)
def on_password_reset(sender, request, user, **kwargs):
    record_event(action=AuditAction.PASSWORD_RESET, actor=user, target=user)


def _mfa_event(action: AuditAction, user, authenticator):
    record_event(
        action=action,
        actor=user,
        target=user,
        changes={"type": authenticator.type},  # "totp" ou "recovery_codes" — jamais le secret
    )


@receiver(mfa_signals.authenticator_added)
def on_mfa_added(sender, request, user, authenticator, **kwargs):
    _mfa_event(AuditAction.MFA_ADDED, user, authenticator)


@receiver(mfa_signals.authenticator_removed)
def on_mfa_removed(sender, request, user, authenticator, **kwargs):
    _mfa_event(AuditAction.MFA_REMOVED, user, authenticator)


@receiver(mfa_signals.authenticator_reset)
def on_mfa_reset(sender, request, user, authenticator, **kwargs):
    _mfa_event(AuditAction.MFA_RESET, user, authenticator)


@receiver(mfa_signals.authentication_failed)
def on_mfa_failed(sender, request, user, authenticator, **kwargs):
    _mfa_event(AuditAction.MFA_FAILED, user, authenticator)
