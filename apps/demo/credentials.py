"""
Identifiants des comptes de démonstration (EF-60 CA2).

- Les mots de passe sont générés par `secrets` (générateur cryptographique), jamais
  écrits dans le code ni affichés dans le terminal.
- Ils sont AJOUTÉS à un fichier local : on n'écrase jamais un fichier existant (il peut
  contenir d'autres identifiants).
- Ce fichier ne doit jamais entrer dans le dépôt : dans le projet, seul le nom
  `demo_credentials.txt`, ignoré par git, est accepté ; sinon, un chemin HORS du projet.
"""

import datetime
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

DEFAULT_FILE_NAME = "demo_credentials.txt"  # ignoré par git (.gitignore)
_ATTEMPTS = 5


class CredentialsError(Exception):
    """Fichier d'identifiants refusé ou mot de passe impossible à générer."""


@dataclass(frozen=True)
class Credential:
    role: str
    email: str
    password: str


def generate_password(user=None) -> str:
    """Mot de passe aléatoire (~130 bits), vérifié par les règles de mot de passe du projet."""
    for _ in range(_ATTEMPTS):
        password = secrets.token_urlsafe(24)
        try:
            validate_password(password, user)
        except ValidationError:
            continue  # extrêmement rare (ex. ressemblance avec l'adresse) : on retire au sort
        return password
    raise CredentialsError("Impossible de générer un mot de passe conforme.")


def default_path() -> Path:
    return Path(settings.BASE_DIR) / DEFAULT_FILE_NAME


def check_output_path(path) -> Path:
    """
    Refuse tout fichier DANS le projet sauf `demo_credentials.txt` à la racine (ignoré
    par git) : un autre nom risquerait d'être versionné par erreur.
    """
    path = Path(path).resolve()
    project = Path(settings.BASE_DIR).resolve()
    if path.is_relative_to(project) and path != default_path().resolve():
        raise CredentialsError(
            f"Dans le projet, seul « {DEFAULT_FILE_NAME} » (ignoré par git) est accepté. "
            "Choisissez ce nom ou un chemin hors du projet."
        )
    if path.is_dir():
        raise CredentialsError("Le chemin indiqué est un dossier, pas un fichier.")
    return path


def append_credentials(path: Path, organization_name: str, credentials) -> None:
    """Ajoute un bloc daté à la fin du fichier (créé avec des droits restreints si absent)."""
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        "",
        f"# Comptes de démonstration générés le {stamp} (commande load_demo)",
        f"# Organisation : {organization_name}",
        "# NE JAMAIS VERSIONNER. Le RSSI active la double authentification à sa 1re connexion.",
    ]
    lines += [f"{c.role}\t{c.email}\t{c.password}" for c in credentials]
    # O_APPEND : jamais d'écrasement. 0o600 : lisible par le seul propriétaire (Unix).
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
