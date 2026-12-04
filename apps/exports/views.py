"""
Téléchargement des livrables (EF-80).

Chaque vue réutilise le mixin de la page d'origine (étude, évaluation) : l'objet est
cherché DANS l'organisation courante, puis la permission « exporter les livrables »
est exigée. Le fichier est construit en mémoire, jamais écrit sur le disque, et chaque
téléchargement est tracé dans le journal d'audit (qui a sorti quoi, quand).
"""

from django.contrib import messages
from django.db import transaction
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.utils import timezone
from django.views import View

from apps.audit_log.models import AuditAction
from apps.audit_log.services import record_event
from apps.compliance import selectors as compliance_selectors
from apps.compliance import soa
from apps.compliance.views import SoAMixin
from apps.organizations.permissions import Perm
from apps.risk_core import selectors as risk_selectors
from apps.risk_core.views import StudyMixin

from . import deliverables
from .pdf import render_pdf
from .word import render_word

FORMATS = {
    "pdf": ("PDF", render_pdf, "application/pdf", "pdf"),
    "word": (
        "Word",
        render_word,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "docx",
    ),
}


class _DeliverableMixin:
    """
    Mixin SANS classe de base : il se place AVANT le mixin d'accès, et View en
    DERNIER. Si ce mixin héritait de View, l'ordre de résolution des méthodes
    (MRO) ferait passer View.dispatch avant le contrôle d'accès : un test le vérifie.
    """

    required_permission = Perm.DELIVERABLE_EXPORT
    http_method_names = ["get"]
    label = ""

    def get_format(self):
        fmt = FORMATS.get(self.kwargs["fmt"])
        if fmt is None:
            raise Http404("Format inconnu.")
        return fmt

    def author(self) -> str:
        user = self.request.user
        return user.get_full_name() or user.email

    def respond(self, document, target) -> HttpResponse:
        name, render, content_type, extension = self.get_format()
        with transaction.atomic():
            content = render(document)
            # Pas de fichier sans trace : si l'écriture du journal échoue, rien ne sort.
            record_event(
                action=AuditAction.DELIVERABLE_EXPORTED,
                actor=self.request.user,
                organization=self.organization,
                target=target,
                target_repr=str(target),
                changes={"livrable": self.label, "format": name},
            )
        response = HttpResponse(content, content_type=content_type)
        response["Content-Disposition"] = f'attachment; filename="{document.filename}.{extension}"'
        # Données internes de l'organisation : aucune copie dans un cache partagé.
        response["Cache-Control"] = "private, no-store"
        response["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return response


class RiskRegisterExportView(_DeliverableMixin, StudyMixin, View):
    label = "Registre des risques"

    def get(self, request, *args, **kwargs):
        study = self.get_study()
        self.get_format()  # format inconnu : 404 avant tout travail
        document = deliverables.risk_register(
            study=study,
            risks=risk_selectors.risks_of(study),
            generated_by=self.author(),
            generated_at=timezone.localtime(),
        )
        return self.respond(document, study)


class SoAVersionExportView(_DeliverableMixin, SoAMixin, View):
    label = "Déclaration d'applicabilité"

    def get(self, request, *args, **kwargs):
        assessment = self.get_assessment()
        self.get_format()
        version = compliance_selectors.get_soa_version(assessment, self.kwargs["number"])
        if version is None:
            raise Http404("Version introuvable.")
        if soa.digest(version.snapshot) != version.digest:
            # Contenu altéré depuis la validation : on ne diffuse pas un document
            # qui ne correspond plus à ce qui a été signé.
            messages.error(
                request,
                "Export refusé : le contenu de cette version ne correspond plus à son "
                "empreinte de validation. Prévenez le RSSI.",
            )
            return HttpResponseRedirect(self.soa_url())
        document = deliverables.soa_version(
            assessment=assessment,
            version=version,
            generated_by=self.author(),
            generated_at=timezone.localtime(),
        )
        return self.respond(document, version)
