"""
Journal d'audit : QUI a fait QUOI, QUAND, sur QUOI, et depuis OÙ.

Trois propriétés de sécurité (docs/THREAT_MODEL.md, R1, R2, B6) :

1. AJOUT SEUL (append-only) : un événement ne peut être ni modifié ni supprimé.
   - dans le code : save() et delete() refusent toute modification ;
   - dans la base : des déclencheurs SQL bloquent UPDATE et DELETE
     (voir migrations/0002_append_only_triggers.py).

2. CHAÎNAGE INFALSIFIABLE : chaque événement contient l'empreinte du précédent
   et sa propre empreinte HMAC-SHA256, calculée avec une clé conservée HORS de la
   base (AUDIT_LOG_HMAC_KEY). Modifier, supprimer ou insérer un événement casse
   la chaîne ; sans la clé, impossible de recalculer des empreintes valides.
   Vérification : python manage.py verify_audit_log

3. MINIMISATION (RGPD) : on enregistre ce qui est nécessaire à la traçabilité,
   jamais de mot de passe ni de secret. L'adresse IP n'est affichée qu'aux
   administrateurs de la plateforme.
"""

import uuid

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class AuditAction(models.TextChoices):
    # --- Sécurité des comptes ---
    LOGIN = "auth.login", _("Connexion réussie")
    LOGIN_FAILED = "auth.login_failed", _("Échec de connexion")
    LOGOUT = "auth.logout", _("Déconnexion")
    PASSWORD_CHANGED = "auth.password_changed", _("Mot de passe modifié")
    PASSWORD_RESET = "auth.password_reset", _("Mot de passe réinitialisé")
    MFA_ADDED = "mfa.added", _("Double authentification activée")
    MFA_REMOVED = "mfa.removed", _("Double authentification désactivée")
    MFA_RESET = "mfa.reset", _("Codes de récupération régénérés")
    MFA_FAILED = "mfa.failed", _("Code de double authentification erroné")
    # --- Organisations ---
    ORG_CREATED = "org.created", _("Organisation créée")
    MEMBER_ADDED = "member.added", _("Membre ajouté")
    MEMBER_REACTIVATED = "member.reactivated", _("Membre réactivé")
    MEMBER_ROLE_CHANGED = "member.role_changed", _("Rôle modifié")
    MEMBER_REMOVED = "member.removed", _("Membre retiré")
    # --- Études de risques ---
    STUDY_CREATED = "study.created", _("Étude créée")
    STUDY_UPDATED = "study.updated", _("Étude modifiée")
    STUDY_SCALES_UPDATED = "study.scales_updated", _("Échelles de cotation modifiées")
    STUDY_STARTED = "study.started", _("Étude démarrée")
    STUDY_VALIDATED = "study.validated", _("Étude validée")
    STUDY_VERSION_CREATED = "study.version_created", _("Nouvelle version d'étude")
    STUDY_ARCHIVED = "study.archived", _("Étude archivée")
    STUDY_RESTORED = "study.restored", _("Étude restaurée")
    STUDY_REVIEWED = "study.reviewed", _("Revue périodique d'une étude")
    STUDY_CONTEXT_UPDATED = "study.context_updated", _("Contexte de l'étude modifié")
    INDICATORS_RECORDED = "indicators.recorded", _("Relevé mensuel des indicateurs")
    # --- Ateliers EBIOS RM ---
    WORKSHOP_ITEM_CREATED = "workshop.item_created", _("Élément d'atelier créé")
    WORKSHOP_ITEM_UPDATED = "workshop.item_updated", _("Élément d'atelier modifié")
    WORKSHOP_ITEM_DELETED = "workshop.item_deleted", _("Élément d'atelier supprimé")
    THREAT_THRESHOLDS_UPDATED = (
        "workshop.thresholds_updated",
        _("Seuils de la cartographie de menace modifiés"),
    )
    # --- Scénarios MEHARI ---
    MEHARI_SCENARIO_CREATED = "mehari.scenario_created", _("Scénario MEHARI créé")
    MEHARI_SCENARIO_UPDATED = "mehari.scenario_updated", _("Scénario MEHARI modifié")
    MEHARI_SCENARIO_DELETED = "mehari.scenario_deleted", _("Scénario MEHARI supprimé")
    # --- Livrables ---
    DELIVERABLE_EXPORTED = "deliverable.exported", _("Livrable exporté")
    # --- Registre des risques ---
    RISK_REGISTER_UPDATED = "risk.register_updated", _("Registre des risques mis à jour")
    RISK_UPDATED = "risk.updated", _("Risque modifié")
    # --- Plan de traitement ---
    MEASURE_CREATED = "measure.created", _("Mesure créée")
    MEASURE_UPDATED = "measure.updated", _("Mesure modifiée")
    MEASURE_PROGRESS_UPDATED = "measure.progress_updated", _("Avancement d'une mesure mis à jour")
    MEASURE_ARCHIVED = "measure.archived", _("Mesure archivée")
    MEASURE_RESTORED = "measure.restored", _("Mesure restaurée")
    RISK_ACCEPTED = "risk.accepted", _("Risque accepté (acceptation formelle)")
    ASSESSMENT_CREATED = "compliance.assessment_created", _("Évaluation de conformité créée")
    ASSESSMENT_UPDATED = "compliance.assessment_updated", _("Évaluation de conformité modifiée")
    ASSESSMENT_ARCHIVED = "compliance.assessment_archived", _("Évaluation de conformité archivée")
    ASSESSMENT_RESTORED = "compliance.assessment_restored", _("Évaluation de conformité restaurée")
    REQUIREMENT_ASSESSED = "compliance.requirement_assessed", _("Exigence évaluée")
    SOA_VALIDATED = "compliance.soa_validated", _("Déclaration d'applicabilité validée")
    CAMPAIGN_CREATED = "audits.campaign_created", _("Campagne d'audit créée")
    CAMPAIGN_UPDATED = "audits.campaign_updated", _("Campagne d'audit modifiée")
    CAMPAIGN_STARTED = "audits.campaign_started", _("Campagne d'audit démarrée")
    CAMPAIGN_CLOSED = "audits.campaign_closed", _("Campagne d'audit clôturée")
    CAMPAIGN_ARCHIVED = "audits.campaign_archived", _("Campagne d'audit archivée")
    CAMPAIGN_RESTORED = "audits.campaign_restored", _("Campagne d'audit restaurée")
    FINDING_CREATED = "audits.finding_created", _("Constat d'audit créé")
    FINDING_UPDATED = "audits.finding_updated", _("Constat d'audit modifié")
    FINDING_ARCHIVED = "audits.finding_archived", _("Constat d'audit archivé")
    FINDING_RESTORED = "audits.finding_restored", _("Constat d'audit restauré")
    EVIDENCE_ADDED = "audits.evidence_added", _("Preuve d'audit ajoutée")
    EVIDENCE_ARCHIVED = "audits.evidence_archived", _("Preuve d'audit retirée")
    EVIDENCE_RESTORED = "audits.evidence_restored", _("Preuve d'audit restaurée")
    EVIDENCE_DOWNLOADED = "audits.evidence_downloaded", _("Preuve d'audit téléchargée")
    NC_ACTION_DEFINED = "audits.nc_action_defined", _("Action corrective définie")
    NC_MEASURE_CREATED = "audits.nc_measure_created", _("Mesure créée pour une non-conformité")
    NC_CLOSED = "audits.nc_closed", _("Non-conformité close")


class AuditEventQuerySet(models.QuerySet):
    """Interdit les modifications « en masse » (Model.objects.filter(...).update/delete)."""

    def update(self, **kwargs):
        raise PermissionError("Le journal d'audit est en ajout seul : modification interdite.")

    def delete(self):
        raise PermissionError("Le journal d'audit est en ajout seul : suppression interdite.")


class AuditEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Numéro d'ordre strictement croissant : sert à ordonner la chaîne et,
    # grâce à l'unicité, empêche deux événements d'occuper la même place.
    sequence = models.PositiveBigIntegerField(_("n° d'ordre"), unique=True)
    occurred_at = models.DateTimeField(_("date"), db_index=True)

    # on_delete=PROTECT : un utilisateur ou une organisation qui figure dans le
    # journal ne peut pas être supprimé (on désactive / archive à la place).
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("auteur"),
    )
    # « Photo » de l'adresse au moment de l'action (elle peut changer ensuite).
    actor_email = models.CharField(_("e-mail de l'auteur"), max_length=254, blank=True)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_events",
        verbose_name=_("organisation"),
    )

    action = models.CharField(_("action"), max_length=40, choices=AuditAction.choices)
    target_type = models.CharField(_("type de cible"), max_length=60, blank=True)
    target_id = models.CharField(_("identifiant de la cible"), max_length=64, blank=True)
    target_repr = models.CharField(_("cible"), max_length=255, blank=True)
    changes = models.JSONField(_("détails"), default=dict, blank=True)

    ip_address = models.GenericIPAddressField(_("adresse IP"), null=True, blank=True)
    user_agent = models.CharField(_("navigateur"), max_length=255, blank=True)

    previous_hash = models.CharField(_("empreinte précédente"), max_length=64)
    hash = models.CharField(_("empreinte"), max_length=64, unique=True)

    objects = AuditEventQuerySet.as_manager()

    class Meta:
        verbose_name = _("événement d'audit")
        verbose_name_plural = _("journal d'audit")
        ordering = ["-sequence"]
        indexes = [models.Index(fields=["organization", "-sequence"])]

    def __str__(self) -> str:
        actor = self.actor_email or _("système")
        return f"#{self.sequence} {self.get_action_display()} — {actor}"

    # --- Immuabilité au niveau du code ---
    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionError("Le journal d'audit est en ajout seul : modification interdite.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Le journal d'audit est en ajout seul : suppression interdite.")
