"""
Chiffrement des secrets de double authentification (TOTP).

Le problème
-----------
Pour vérifier un code à 6 chiffres, le serveur doit connaître le « secret TOTP »
partagé avec l'application d'authentification du téléphone. Par défaut,
django-allauth stocke ce secret EN CLAIR dans la base de données. Quiconque
obtient une copie de la base (sauvegarde volée, injection SQL...) pourrait alors
générer des codes valides et neutraliser la double authentification.

La solution
-----------
On chiffre le secret avec Fernet (bibliothèque `cryptography`, chiffrement
symétrique authentifié AES + HMAC) avant de l'enregistrer. La clé
(MFA_ENCRYPTION_KEY) est stockée HORS de la base, dans la configuration
du serveur : voler la base seule ne suffit plus.

On n'invente aucun algorithme : on utilise une bibliothèque standard et reconnue.
"""

from functools import cache

from allauth.mfa.adapter import DefaultMFAAdapter
from cryptography.fernet import Fernet
from django.conf import settings


@cache  # l'objet Fernet est créé une seule fois puis réutilisé
def _fernet() -> Fernet:
    return Fernet(settings.MFA_ENCRYPTION_KEY)


class EncryptedMFAAdapter(DefaultMFAAdapter):
    """Adaptateur allauth qui chiffre/déchiffre les secrets MFA."""

    def encrypt(self, text: str) -> str:
        return _fernet().encrypt(text.encode()).decode()

    def decrypt(self, encrypted_text: str) -> str:
        return _fernet().decrypt(encrypted_text.encode()).decode()
