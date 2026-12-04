"""Tests des pièces justificatives d'audit, étape 8b (EF-73, RM-9)."""

import hashlib
import io
import zipfile

import pytest
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction

from apps.audit_log.models import AuditAction, AuditEvent
from apps.audit_log.services import verify_chain
from apps.audit_log.views import describe_changes
from apps.audits import evidence as evidence_files
from apps.audits import services
from apps.audits.models import AuditEvidence, EvidenceKind
from apps.audits.services import AuditError, EvidenceFileError, EvidenceIntegrityError
from apps.organizations.models import Role

from .test_audits import add_finding, close, login, new_campaign, url

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


def zip_bytes(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def ooxml(main_part: str, **extra) -> bytes:
    return zip_bytes({"[Content_Types].xml": b"<Types/>", main_part: b"<x/>", **extra})


def odf(mimetype: str) -> bytes:
    return zip_bytes({"mimetype": mimetype.encode(), "content.xml": b"<x/>"})


def upload(name="rapport.pdf", content=PDF):
    return SimpleUploadedFile(name, content, content_type="application/octet-stream")


# --------------------------------------------------------------------------- #
# Fixtures (mêmes rôles que test_audits)                                      #
# --------------------------------------------------------------------------- #


@pytest.fixture
def auditor(org_a):
    return org_a[1][Role.AUDITOR]


@pytest.fixture
def manager(org_a):
    return org_a[1][Role.RISK_MANAGER]


@pytest.fixture
def campaign(auditor):
    return new_campaign(auditor)


@pytest.fixture
def running(auditor, campaign):
    return services.start_campaign(actor=auditor, campaign=campaign)


def add(actor, campaign, file=None, **data):
    return services.add_evidence(
        actor=actor,
        campaign=campaign,
        data={"title": "", "finding": None, **data},
        upload=file or upload(),
    )


def stored_files(settings) -> list:
    root = settings.PRIVATE_MEDIA_ROOT
    return [p for p in root.rglob("*") if p.is_file()] if root.exists() else []


# --------------------------------------------------------------------------- #
# Contrôle du fichier (EF-73 CA1, CA2)                                        #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("name", "content", "kind"),
    [
        ("rapport.pdf", PDF, "PDF"),
        ("capture.png", PNG, "PNG"),
        ("photo.jpg", JPEG, "JPEG"),
        ("photo.JPEG", JPEG, "JPEG"),
        ("notes.txt", "Accès revus le 3 mars.\r\n".encode(), "TEXT"),
        ("export.csv", "nom;rôle\nDémo;RSSI\n".encode("cp1252"), "TEXT"),
        ("pv.docx", ooxml("word/document.xml"), "DOCX"),
        ("suivi.xlsx", ooxml("xl/workbook.xml"), "XLSX"),
        ("bilan.pptx", ooxml("ppt/presentation.xml"), "PPTX"),
        ("pv.odt", odf("application/vnd.oasis.opendocument.text"), "ODT"),
        ("suivi.ods", odf("application/vnd.oasis.opendocument.spreadsheet"), "ODS"),
        ("bilan.odp", odf("application/vnd.oasis.opendocument.presentation"), "ODP"),
    ],
)
def test_formats_acceptes(name, content, kind):
    result = evidence_files.inspect(upload(name, content))
    assert result.kind == kind
    assert result.sha256 == hashlib.sha256(content).hexdigest()
    assert result.size == len(content)


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("rapport.pdf", b"<!DOCTYPE html><script>alert(1)</script>"),  # HTML déguisé
        ("rapport.pdf", b"MZ\x90\x00\x03\x00\x00\x00"),  # exécutable Windows déguisé
        ("photo.jpg", PNG),  # vrai PNG, mauvaise extension
        ("notes.txt", PDF),  # le contenu prime : un PDF n'est pas un texte
        ("pv.docx", ooxml("word/document.xml", **{"word/vbaProject.bin": b"x"})),  # macros
        ("pv.docx", zip_bytes({"word/document.xml": b"<x/>"})),  # archive incomplète
        ("pv.docx", ooxml("xl/workbook.xml")),  # classeur renommé en .docx
        ("pv.odt", odf("application/x-autre")),
        ("pv.docx", b"PK\x03\x04 archive tronquee"),
        ("image.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>"),
        ("page.html", b"<html></html>"),
        ("outil.exe", b"MZ\x90\x00"),
        ("archive.zip", zip_bytes({"a.txt": b"a"})),
        ("sans_extension", b"texte"),
        ("donnees.bin", b"\x00\x01\x02"),
        ("notes.txt", b"texte\x00binaire"),
    ],
)
def test_fichiers_refuses(name, content):
    with pytest.raises(evidence_files.InvalidFile):
        evidence_files.inspect(upload(name, content))


def test_extension_inconnue_liste_les_formats_acceptes():
    with pytest.raises(evidence_files.InvalidFile, match="Formats acceptés : .csv, .docx"):
        evidence_files.inspect(upload("outil.exe", b"MZ"))


def test_fichier_vide_refuse():
    with pytest.raises(evidence_files.InvalidFile, match="vide"):
        evidence_files.inspect(upload("notes.txt", b""))


def test_taille_maximale_10_mo():
    assert evidence_files.inspect(upload("gros.txt", b"a" * evidence_files.MAX_SIZE)).size
    with pytest.raises(evidence_files.InvalidFile, match="10 Mo"):
        evidence_files.inspect(upload("gros.txt", b"a" * (evidence_files.MAX_SIZE + 1)))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../etc/passwd.txt", "passwd.txt"),
        ("C:\\Users\\x\\rapport.pdf", "rapport.pdf"),
        ("rap\x00port\u202e.pdf", "rapport.pdf"),  # caractères de contrôle et de direction
        ("  note.txt ", "note.txt"),
    ],
)
def test_nom_de_fichier_nettoye(raw, expected):
    assert evidence_files.clean_name(raw) == expected


def test_nom_trop_long_tronque_en_gardant_l_extension():
    name = evidence_files.clean_name("a" * 300 + ".pdf")
    assert len(name) == evidence_files.MAX_NAME_LENGTH
    assert name.endswith(".pdf")


def test_types_du_modele_alignes_sur_le_controle():
    assert set(EvidenceKind.values) == set(evidence_files.KINDS)


@pytest.mark.parametrize(
    "name",
    [
        "../secret",
        "preuves/x/../../a",
        "preuves/abc/def",
        "",
        "preuves/00000000-0000-0000-0000-000000000000/" + "a" * 32 + "\n",
        "/preuves/00000000-0000-0000-0000-000000000000/" + "a" * 32,
    ],
)
def test_seuls_les_noms_de_stockage_generes_sont_ouverts(name):
    with pytest.raises(evidence_files.InvalidFile):
        evidence_files.check_storage_name(name)


def test_nom_de_stockage_genere_accepte():
    name = evidence_files.new_storage_name("00000000-0000-0000-0000-000000000000")
    assert evidence_files.check_storage_name(name) == name


# --------------------------------------------------------------------------- #
# Service : dépôt (EF-73 CA1, CA2 ; RM-9)                                     #
# --------------------------------------------------------------------------- #


class TestDepot:
    def test_stockage_prive_nom_aleatoire_empreinte(self, auditor, running, settings):
        evidence = add(auditor, running)
        files = stored_files(settings)
        assert len(files) == 1
        stored = files[0]
        assert stored.read_bytes() == PDF
        assert stored.suffix == ""  # aucun élément du nom fourni (ni extension)
        assert "rapport" not in str(stored)
        assert evidence.storage_name.startswith(f"preuves/{running.organization_id}/")
        assert evidence.sha256 == hashlib.sha256(PDF).hexdigest()
        assert evidence.title == "rapport.pdf"  # intitulé par défaut : le nom du fichier
        assert (evidence.kind, evidence.content_type) == ("PDF", "application/pdf")

    def test_preuve_d_un_constat_tracee(self, auditor, running):
        finding = add_finding(auditor, running)
        evidence = add(auditor, running, finding=finding, title="Journal des sauvegardes")
        event = AuditEvent.objects.get(action=AuditAction.EVIDENCE_ADDED)
        assert event.changes["sha256"] == evidence.sha256
        assert describe_changes(event) == (
            "Preuve d'audit — Journal des sauvegardes — rapport.pdf (constat C1)"
        )
        assert verify_chain().ok

    def test_campagne_planifiee_acceptee(self, auditor, campaign):
        assert add(auditor, campaign).campaign == campaign  # ex. plan d'audit

    @pytest.mark.parametrize("role", [Role.RISK_MANAGER, Role.CONTRIBUTOR, Role.READER])
    def test_seuls_auditeur_et_rssi_deposent(self, org_a, running, role, settings):
        with pytest.raises(PermissionDenied):
            add(org_a[1][role], running)
        assert not AuditEvidence.objects.exists()
        assert stored_files(settings) == []

    def test_rssi_depose(self, org_a, running):
        assert add(org_a[1][Role.RSSI], running)

    def test_campagne_cloturee_figee(self, auditor, running, settings):
        close(auditor, running)
        with pytest.raises(AuditError, match="clôturée"):
            add(auditor, running)
        assert stored_files(settings) == []

    def test_campagne_archivee_refusee(self, auditor, running, settings):
        services.set_campaign_archived(actor=auditor, campaign=running, archived=True)
        with pytest.raises(AuditError, match="archivée"):
            add(auditor, running)
        assert stored_files(settings) == []

    def test_constat_d_une_autre_campagne_refuse(self, auditor, running, settings):
        other = services.start_campaign(
            actor=auditor, campaign=new_campaign(auditor, name="Autre audit")
        )
        foreign = add_finding(auditor, other)
        with pytest.raises(PermissionDenied):
            add(auditor, running, finding=foreign)
        assert stored_files(settings) == []

    def test_constat_archive_refuse(self, auditor, running):
        finding = add_finding(auditor, running)
        services.set_finding_archived(actor=auditor, finding=finding, archived=True)
        with pytest.raises(AuditError, match="archivé"):
            add(auditor, running, finding=finding)

    def test_campagne_d_une_autre_organisation(self, running, org_b):
        with pytest.raises(PermissionDenied):
            add(org_b[1][Role.RSSI], running)

    def test_fichier_refuse(self, auditor, running, settings):
        with pytest.raises(EvidenceFileError):
            add(auditor, running, file=upload("rapport.pdf", b"<html></html>"))
        assert stored_files(settings) == []

    def test_intitule_trop_long(self, auditor, running):
        with pytest.raises(AuditError, match="200"):
            add(auditor, running, title="x" * 201)

    def test_champ_hors_liste_blanche(self, auditor, running):
        with pytest.raises(PermissionDenied):
            add(auditor, running, sha256="0" * 64)

    def test_echec_d_enregistrement_efface_le_fichier(self, auditor, running, settings,
                                                      monkeypatch):  # fmt: skip
        def boom(*args, **kwargs):
            raise RuntimeError("panne du journal")

        monkeypatch.setattr(services, "_audit", boom)
        with pytest.raises(RuntimeError):
            add(auditor, running)
        assert stored_files(settings) == []
        assert not AuditEvidence.objects.exists()


# --------------------------------------------------------------------------- #
# Service : retrait (EF-73 CA4)                                               #
# --------------------------------------------------------------------------- #


class TestRetrait:
    def test_retirer_puis_restaurer_sans_effacer(self, auditor, running, settings):
        evidence = add(auditor, running)
        retired = services.set_evidence_archived(actor=auditor, evidence=evidence, archived=True)
        assert retired.is_archived
        assert len(stored_files(settings)) == 1  # le fichier reste
        with pytest.raises(AuditError, match="déjà retirée"):
            services.set_evidence_archived(actor=auditor, evidence=evidence, archived=True)
        restored = services.set_evidence_archived(actor=auditor, evidence=evidence, archived=False)
        assert not restored.is_archived
        actions = list(AuditEvent.objects.values_list("action", flat=True))
        assert AuditAction.EVIDENCE_ARCHIVED in actions
        assert AuditAction.EVIDENCE_RESTORED in actions

    def test_figee_apres_cloture(self, auditor, running):
        evidence = add(auditor, running)
        close(auditor, running)
        with pytest.raises(AuditError, match="clôturée"):
            services.set_evidence_archived(actor=auditor, evidence=evidence, archived=True)

    def test_reserve_aux_gestionnaires(self, auditor, manager, running):
        evidence = add(auditor, running)
        with pytest.raises(PermissionDenied):
            services.set_evidence_archived(actor=manager, evidence=evidence, archived=True)


# --------------------------------------------------------------------------- #
# Service : téléchargement (EF-73 CA3)                                        #
# --------------------------------------------------------------------------- #


def read(handle) -> bytes:
    with handle:
        return handle.read()


class TestTelechargement:
    @pytest.mark.parametrize("role", [Role.RSSI, Role.AUDITOR, Role.RISK_MANAGER])
    def test_roles_autorises(self, org_a, auditor, running, role):
        evidence = add(auditor, running)
        found, handle = services.open_evidence(actor=org_a[1][role], evidence=evidence)
        assert read(handle) == PDF
        assert found == evidence

    @pytest.mark.parametrize("role", [Role.CONTRIBUTOR, Role.READER])
    def test_roles_refuses(self, org_a, auditor, running, role):
        evidence = add(auditor, running)
        with pytest.raises(PermissionDenied):
            services.open_evidence(actor=org_a[1][role], evidence=evidence)

    def test_autre_organisation_refusee(self, auditor, running, org_b):
        evidence = add(auditor, running)
        with pytest.raises(PermissionDenied):
            services.open_evidence(actor=org_b[1][Role.RSSI], evidence=evidence)

    def test_telechargement_trace(self, auditor, manager, running):
        evidence = add(auditor, running)
        read(services.open_evidence(actor=manager, evidence=evidence)[1])
        event = AuditEvent.objects.get(action=AuditAction.EVIDENCE_DOWNLOADED)
        assert event.actor == manager.user

    def test_fichier_altere_non_transmis(self, auditor, manager, running, settings):
        evidence = add(auditor, running)
        stored_files(settings)[0].write_bytes(PDF + b"modifie")
        with pytest.raises(EvidenceIntegrityError, match="altéré"):
            services.open_evidence(actor=manager, evidence=evidence)
        assert not AuditEvent.objects.filter(action=AuditAction.EVIDENCE_DOWNLOADED).exists()

    def test_fichier_disparu(self, auditor, manager, running, settings):
        evidence = add(auditor, running)
        stored_files(settings)[0].unlink()
        with pytest.raises(EvidenceIntegrityError, match="introuvable"):
            services.open_evidence(actor=manager, evidence=evidence)

    def test_preuve_retiree_reste_consultable(self, auditor, manager, running):
        evidence = add(auditor, running)
        services.set_evidence_archived(actor=auditor, evidence=evidence, archived=True)
        assert read(services.open_evidence(actor=manager, evidence=evidence)[1]) == PDF


def test_contrainte_taille_en_base(auditor, running):
    evidence = add(auditor, running)
    with pytest.raises(IntegrityError), transaction.atomic():
        AuditEvidence.objects.filter(pk=evidence.pk).update(size=0)


# --------------------------------------------------------------------------- #
# Vues                                                                        #
# --------------------------------------------------------------------------- #


def download(client, org, campaign, evidence):
    return client.get(
        url(org, "detail", campaign).removesuffix("/") + f"/preuves/{evidence.id}/telecharger/"
    )


class TestVues:
    def test_depot_par_formulaire(self, client, org_a, running):
        login(client, org_a, Role.AUDITOR)
        response = client.post(
            url(org_a[0], "evidence_create", running),
            {"file": upload(), "title": "Rapport de test d'intrusion", "finding": ""},
        )
        assert response.status_code == 302
        assert response["Location"] == url(org_a[0], "detail", running) + "#preuves"
        assert AuditEvidence.objects.get().title == "Rapport de test d'intrusion"

    def test_fichier_refuse_message_sur_le_champ(self, client, org_a, running):
        login(client, org_a, Role.AUDITOR)
        response = client.post(
            url(org_a[0], "evidence_create", running),
            {"file": upload("rapport.pdf", b"<html></html>")},
        )
        assert response.status_code == 200
        html = response.content.decode()
        assert 'id="id_file_error"' in html and "ne correspond pas" in html
        assert 'enctype="multipart/form-data"' in html
        assert not AuditEvidence.objects.exists()

    def test_constat_preselectionne(self, client, org_a, auditor, running):
        finding = add_finding(auditor, running)
        login(client, org_a, Role.AUDITOR)
        response = client.get(url(org_a[0], "evidence_create", running) + f"?constat={finding.id}")
        assert f'<option value="{finding.id}" selected>' in response.content.decode()

    def test_depot_interdit(self, client, org_a, running):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(url(org_a[0], "evidence_create", running), {"file": upload()})
        assert response.status_code == 403

    def test_depot_sur_campagne_cloturee_redirige(self, client, org_a, auditor, running):
        close(auditor, running)
        login(client, org_a, Role.AUDITOR)
        response = client.get(url(org_a[0], "evidence_create", running))
        assert response.status_code == 302

    def test_telechargement_en_piece_jointe_isolee(self, client, org_a, auditor, running):
        evidence = add(auditor, running, file=upload("Rapport d'audit é.pdf"))
        login(client, org_a, Role.RISK_MANAGER)
        response = download(client, org_a[0], running, evidence)
        assert response.status_code == 200
        assert b"".join(response.streaming_content) == PDF
        response.close()
        assert response["Content-Type"] == "application/pdf"
        assert response["Content-Disposition"].startswith("attachment;")
        assert response["Content-Security-Policy"] == "default-src 'none'; sandbox"
        assert response["X-Content-Type-Options"] == "nosniff"
        assert "no-store" in response["Cache-Control"]

    @pytest.mark.parametrize("role", [Role.CONTRIBUTOR, Role.READER])
    def test_telechargement_interdit(self, client, org_a, auditor, running, role):
        evidence = add(auditor, running)
        login(client, org_a, role)
        assert download(client, org_a[0], running, evidence).status_code == 403

    def test_telechargement_autre_organisation_404(self, client, org_b, auditor, running):
        evidence = add(auditor, running)
        login(client, org_b, Role.RSSI)
        assert download(client, org_b[0], running, evidence).status_code == 404

    def test_preuve_d_une_autre_campagne_404(self, client, org_a, auditor, running):
        evidence = add(auditor, running)
        other = new_campaign(auditor, name="Autre audit")
        login(client, org_a, Role.AUDITOR)
        assert download(client, org_a[0], other, evidence).status_code == 404

    def test_fichier_altere_message(self, client, org_a, auditor, running, settings):
        evidence = add(auditor, running)
        stored_files(settings)[0].write_bytes(b"autre contenu")
        login(client, org_a, Role.AUDITOR)
        response = download(client, org_a[0], running, evidence)
        assert response.status_code == 302
        page = client.get(response["Location"]).content.decode()
        assert "altéré" in page

    def test_liste_reservee_aux_roles_habilites(self, client, org_a, auditor, running):
        add(auditor, running, file=upload("confidentiel.pdf"))
        login(client, org_a, Role.READER)
        html = client.get(url(org_a[0], "detail", running)).content.decode()
        assert "confidentiel.pdf" not in html
        assert "1 preuve jointe" in html
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(url(org_a[0], "detail", running)).content.decode()
        assert "confidentiel.pdf" in html
        assert "Joindre une preuve" not in html and "Retirer" not in html
        login(client, org_a, Role.AUDITOR)
        html = client.get(url(org_a[0], "detail", running)).content.decode()
        assert "Joindre une preuve" in html and "Retirer" in html

    def test_preuves_retirees_dans_leur_vue(self, client, org_a, auditor, running):
        evidence = add(auditor, running, title="Ancienne capture")
        login(client, org_a, Role.AUDITOR)
        client.post(url(org_a[0], "detail", running) + f"preuves/{evidence.id}/retirer/")
        evidence.refresh_from_db()
        assert evidence.is_archived
        detail = url(org_a[0], "detail", running)
        client.get(detail)  # consomme le message « La preuve … a été retirée. »
        assert "Ancienne capture" not in client.get(detail).content.decode()
        assert "Ancienne capture" in client.get(detail + "?preuves=retirees").content.decode()

    def test_campagne_cloturee_sans_retrait(self, client, org_a, auditor, running):
        add(auditor, running)
        close(auditor, running)
        login(client, org_a, Role.AUDITOR)
        html = client.get(url(org_a[0], "detail", running)).content.decode()
        assert "Retirer" not in html and "Joindre une preuve" not in html
        assert "Télécharger" in html

    def test_nombre_de_requetes_fixe(self, client, org_a, auditor, running,
                                     django_assert_max_num_queries):  # fmt: skip
        for number in range(5):
            finding = add_finding(auditor, running, title=f"Constat {number}")
            add(auditor, running, finding=finding)
        login(client, org_a, Role.AUDITOR)
        with django_assert_max_num_queries(20):
            assert client.get(url(org_a[0], "detail", running)).status_code == 200
