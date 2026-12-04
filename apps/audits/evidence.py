"""
Pièces justificatives (EF-73) : contrôle du fichier reçu et stockage privé.

Principes (OWASP « File Upload Cheat Sheet ») :
- liste BLANCHE de types ; le type est déduit du CONTENU (signature binaire, structure
  de l'archive), puis comparé à l'extension : un « rapport.pdf » qui est en réalité une
  page HTML est refusé ;
- taille plafonnée ;
- le nom fourni par l'utilisateur ne sert JAMAIS de chemin : le fichier est rangé sous
  un nom aléatoire, dans un dossier privé que le serveur web ne sert pas ;
- l'empreinte SHA-256 est calculée à l'arrivée et revérifiée à chaque téléchargement.

Aucune dépendance externe (python-magic exigerait la bibliothèque système libmagic) :
les signatures des quelques types acceptés suffisent.
"""

import hashlib
import re
import unicodedata
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.translation import gettext_lazy as _

MAX_SIZE = 10 * 1024 * 1024  # 10 Mo (EF-73 CA1)
MAX_ZIP_ENTRIES = 5000  # un document bureautique en compte quelques dizaines
MAX_NAME_LENGTH = 200


@dataclass(frozen=True)
class Kind:
    label: str
    content_type: str
    extensions: frozenset[str]


KINDS: dict[str, Kind] = {
    "PDF": Kind("PDF", "application/pdf", frozenset({".pdf"})),
    "PNG": Kind(_("Image PNG"), "image/png", frozenset({".png"})),
    "JPEG": Kind(_("Image JPEG"), "image/jpeg", frozenset({".jpg", ".jpeg"})),
    "TEXT": Kind(_("Texte"), "text/plain", frozenset({".txt", ".csv", ".log", ".md"})),
    "DOCX": Kind(
        _("Document Word"),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        frozenset({".docx"}),
    ),
    "XLSX": Kind(
        _("Classeur Excel"),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        frozenset({".xlsx"}),
    ),
    "PPTX": Kind(
        _("Présentation PowerPoint"),
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        frozenset({".pptx"}),
    ),
    "ODT": Kind(
        _("Texte OpenDocument"), "application/vnd.oasis.opendocument.text", frozenset({".odt"})
    ),  # fmt: skip
    "ODS": Kind(
        _("Classeur OpenDocument"),
        "application/vnd.oasis.opendocument.spreadsheet",
        frozenset({".ods"}),
    ),  # fmt: skip
    "ODP": Kind(
        _("Présentation OpenDocument"),
        "application/vnd.oasis.opendocument.presentation",
        frozenset({".odp"}),
    ),  # fmt: skip
}

ACCEPTED_EXTENSIONS = sorted({ext for kind in KINDS.values() for ext in kind.extensions})

# Partie principale de chaque format Office Open XML (ISO/IEC 29500).
_OOXML_PARTS = {"DOCX": "word/document.xml", "XLSX": "xl/workbook.xml",
                "PPTX": "ppt/presentation.xml"}  # fmt: skip
_ODF_MIMETYPES = {KINDS[k].content_type: k for k in ("ODT", "ODS", "ODP")}


class InvalidFile(Exception):
    """Fichier refusé ; le message est affiché à l'utilisateur."""


@dataclass(frozen=True)
class Inspected:
    kind: str
    content_type: str
    size: int
    sha256: str
    original_name: str


def clean_name(name: str) -> str:
    """Nom d'affichage sûr : sans dossier ni caractère de contrôle, longueur bornée."""
    # PurePosixPath : même résultat sous Windows et Linux (« \ » ramené à « / » avant).
    name = PurePosixPath(name.replace("\\", "/")).name
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C").strip()
    if len(name) > MAX_NAME_LENGTH:
        stem, dot, ext = name.rpartition(".")
        name = (
            (stem[: MAX_NAME_LENGTH - len(ext) - 1] + dot + ext) if dot else name[:MAX_NAME_LENGTH]
        )
    return name


def _zip_kind(upload) -> str | None:
    try:
        with zipfile.ZipFile(upload) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                return None
            names = {info.filename for info in infos}
            # Macros (VBA) : jamais acceptées, même dans un fichier .docx renommé.
            if any(n.lower().endswith("vbaproject.bin") for n in names):
                return None
            if "[Content_Types].xml" in names:
                for kind, part in _OOXML_PARTS.items():
                    if part in names:
                        return kind
                return None
            # OpenDocument : une entrée « mimetype » non compressée, en tête d'archive.
            first = infos[0] if infos else None
            if first and first.filename == "mimetype" and first.file_size < 100:
                return _ODF_MIMETYPES.get(archive.read(first).decode("ascii", "replace"))
    except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError):
        return None
    return None


# Octets de contrôle absents d'un vrai texte (on tolère tabulation, retours à la ligne,
# saut de page et ESC) : leur présence signale un fichier binaire.
_BINARY_BYTES = frozenset(range(0, 32)) - {9, 10, 12, 13, 27}


def _is_text(upload) -> bool:
    """Texte UTF-8 ou Windows-1252 (CSV exportés d'Excel) sans octet de contrôle."""
    upload.seek(0)
    data = upload.read()
    return not _BINARY_BYTES.intersection(data)


def _detect(upload) -> str | None:
    upload.seek(0)
    head = upload.read(8)
    if head.startswith(b"%PDF-"):
        return "PDF"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if head.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if head.startswith(b"PK\x03\x04"):
        upload.seek(0)
        return _zip_kind(upload)
    if _is_text(upload):
        return "TEXT"
    return None


def _sha256(upload) -> str:
    digest = hashlib.sha256()
    upload.seek(0)
    for chunk in upload.chunks():
        digest.update(chunk)
    return digest.hexdigest()


def inspect(upload) -> Inspected:
    """Contrôle un fichier reçu (UploadedFile). Lève InvalidFile s'il est refusé."""
    name = clean_name(upload.name or "")
    extension = PurePosixPath(name).suffix.lower()
    if not name or extension not in ACCEPTED_EXTENSIONS:
        raise InvalidFile(
            _("Type de fichier non accepté. Formats acceptés : %(formats)s")
            % {"formats": ", ".join(ACCEPTED_EXTENSIONS)}
        )
    if upload.size == 0:
        raise InvalidFile(_("Le fichier est vide."))
    if upload.size > MAX_SIZE:
        raise InvalidFile(_("Le fichier dépasse la taille maximale de 10 Mo."))
    kind = _detect(upload)
    if kind is None or extension not in KINDS[kind].extensions:
        raise InvalidFile(
            _("Le contenu du fichier ne correspond pas à son extension ou à un format accepté.")
        )
    sha256 = _sha256(upload)
    upload.seek(0)
    return Inspected(kind, KINDS[kind].content_type, upload.size, sha256, name)


# --------------------------------------------------------------------------- #
# Stockage privé                                                              #
# --------------------------------------------------------------------------- #

_STORAGE_NAME = re.compile(r"preuves/[0-9a-f-]{36}/[0-9a-f]{32}")


def storage() -> FileSystemStorage:
    """Dossier privé (PRIVATE_MEDIA_ROOT), relu à chaque appel : jamais servi par le web."""
    return FileSystemStorage(
        location=settings.PRIVATE_MEDIA_ROOT,
        base_url=None,
        file_permissions_mode=0o600,
        directory_permissions_mode=0o700,
    )


def new_storage_name(organization_id) -> str:
    """Nom aléatoire, sans extension ni élément fourni par l'utilisateur."""
    return f"preuves/{organization_id}/{uuid.uuid4().hex}"


def check_storage_name(name: str) -> str:
    """Défense en profondeur : seul un nom produit par new_storage_name est ouvert."""
    if not _STORAGE_NAME.fullmatch(name):  # fullmatch : pas de « \n » final toléré
        raise InvalidFile(_("Nom de stockage invalide."))
    return name


def stored_sha256(name: str) -> str:
    digest = hashlib.sha256()
    with storage().open(check_storage_name(name), "rb") as handle:
        for chunk in iter(lambda: handle.read(64 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
