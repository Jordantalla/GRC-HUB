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


class AuditAction(models.TextChoices):
    # --- Sécurité des comptes ---
    LOGIN = "auth.login", "Connexion réussie"
    LOGIN_FAILED = "auth.login_failed", "Échec de connexion"
    LOGOUT = "auth.logout", "Déconnexion"
    PASSWORD_CHANGED = "auth.password_changed", "Mot de passe modifié"
    PASSWORD_RESET = "auth.password_reset", "Mot de passe réinitialisé"
    MFA_ADDED = "mfa.added", "Double authentification activée"
    MFA_REMOVED = "mfa.removed", "Double authentification désactivée"
    MFA_RESET = "mfa.reset", "Codes de récupération régénérés"
    MFA_FAILED = "mfa.failed", "Code de double authentification erroné"
    # --- Organisations ---
    ORG_CREATED = "org.created", "Organisation créée"
    MEMBER_ADDED = "member.added", "Membre ajouté"
    MEMBER_REACTIVATED = "member.reactivated", "Membre réactivé"
    MEMBER_ROLE_CHANGED = "member.role_changed", "Rôle modifié"
    MEMBER_REMOVED = "member.removed", "Membre retiré"
    # --- Études de risques ---
    STUDY_CREATED = "study.created", "Étude créée"
    STUDY_UPDATED = "study.updated", "Étude modifiée"
    STUDY_SCALES_UPDATED = "study.scales_updated", "Échelles de cotation modifiées"
    STUDY_STARTED = "study.started", "Étude démarrée"
    STUDY_VALIDATED = "study.validated", "Étude validée"
    STUDY_VERSION_CREATED = "study.version_created", "Nouvelle version d'étude"
    STUDY_ARCHIVED = "study.archived", "Étude archivée"
    STUDY_RESTORED = "study.restored", "Étude restaurée"
    STUDY_REVIEWED = "study.reviewed", "Revue périodique d'une étude"
    INDICATORS_RECORDED = "indicators.recorded", "Relevé mensuel des indicateurs"
    # --- Ateliers EBIOS RM ---
    WORKSHOP_ITEM_CREATED = "workshop.item_created", "Élément d'atelier créé"
    WORKSHOP_ITEM_UPDATED = "workshop.item_updated", "Élément d'atelier modifié"
    WORKSHOP_ITEM_DELETED = "workshop.item_deleted", "Élément d'atelier supprimé"
    THREAT_THRESHOLDS_UPDATED = (
        "workshop.thresholds_updated",
        "Seuils de la cartographie de menace modifiés",
    )
    # --- Scénarios MEHARI ---
    MEHARI_SCENARIO_CREATED = "mehari.scenario_created", "Scénario MEHARI créé"
    MEHARI_SCENARIO_UPDATED = "mehari.scenario_updated", "Scénario MEHARI modifié"
    MEHARI_SCENARIO_DELETED = "mehari.scenario_deleted", "Scénario MEHARI supprimé"
    # --- Livrables ---
    DELIVERABLE_EXPORTED = "deliverable.exported", "Livrable exporté"
    # --- Registre des risques ---
    RISK_REGISTER_UPDATED = "risk.register_updated", "Registre des risques mis à jour"
    RISK_UPDATED = "risk.updated", "Risque modifié"
    # --- Plan de traitement ---
    MEASURE_CREATED = "measure.created", "Mesure créée"
    MEASURE_UPDATED = "measure.updated", "Mesure modifiée"
    MEASURE_PROGRESS_UPDATED = "measure.progress_updated", "Avancement d'une mesure mis à jour"
    MEASURE_ARCHIVED = "measure.archived", "Mesure archivée"
    MEASURE_RESTORED = "measure.restored", "Mesure restaurée"
    RISK_ACCEPTED = "risk.accepted", "Risque accepté (acceptation formelle)"
    ASSESSMENT_CREATED = "compliance.assessment_created", "Évaluation de conformité créée"
    ASSESSMENT_UPDATED = "compliance.assessment_updated", "Évaluation de conformité modifiée"
    ASSESSMENT_ARCHIVED = "compliance.assessment_archived", "Évaluation de conformité archivée"
    ASSESSMENT_RESTORED = "compliance.assessment_restored", "Évaluation de conformité restaurée"
    REQUIREMENT_ASSESSED = "compliance.requirement_assessed", "Exigence évaluée"
    SOA_VALIDATED = "compliance.soa_validated", "Déclaration d'applicabilité validée"
    CAMPAIGN_CREATED = "audits.campaign_created", "Campagne d'audit créée"
    CAMPAIGN_UPDATED = "audits.campaign_updated", "Campagne d'audit modifiée"
    CAMPAIGN_STARTED = "audits.campaign_started", "Campagne d'audit démarrée"
    CAMPAIGN_CLOSED = "audits.campaign_closed", "Campagne d'audit clôturée"
    CAMPAIGN_ARCHIVED = "audits.campaign_archived", "Campagne d'audit archivée"
    CAMPAIGN_RESTORED = "audits.campaign_restored", "Campagne d'audit restaurée"
    FINDING_CREATED = "audits.finding_created", "Constat d'audit créé"
    FINDING_UPDATED = "audits.finding_updated", "Constat d'audit modifié"
    FINDING_ARCHIVED = "audits.finding_archived", "Constat d'audit archivé"
    FINDING_RESTORED = "audits.finding_restored", "Constat d'audit restauré"
    EVIDENCE_ADDED = "audits.evidence_added", "Preuve d'audit ajoutée"
    EVIDENCE_ARCHIVED = "audits.evidence_archived", "Preuve d'audit retirée"
    EVIDENCE_RESTORED = "audits.evidence_restored", "Preuve d'audit restaurée"
    EVIDENCE_DOWNLOADED = "audits.evidence_downloaded", "Preuve d'audit téléchargée"
    NC_ACTION_DEFINED = "audits.nc_action_defined", "Action corrective définie"
    NC_MEASURE_CREATED = "audits.nc_measure_created", "Mesure créée pour une non-conformité"
    NC_CLOSED = "audits.nc_closed", "Non-conformité close"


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
    sequence = models.PositiveBigIntegerField("n° d'ordre", unique=True)
    occurred_at = models.DateTimeField("date", db_index=True)

    # on_delete=PROTECT : un utilisateur ou une organisation qui figure dans le
    # journal ne peut pas être supprimé (on désactive / archive à la place).
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="auteur",
    )
    # « Photo » de l'adresse au moment de l'action (elle peut changer ensuite).
    actor_email = models.CharField("e-mail de l'auteur", max_length=254, blank=True)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_events",
        verbose_name="organisation",
    )

    action = models.CharField("action", max_length=40, choices=AuditAction.choices)
    target_type = models.CharField("type de cible", max_length=60, blank=True)
    target_id = models.CharField("identifiant de la cible", max_length=64, blank=True)
    target_repr = models.CharField("cible", max_length=255, blank=True)
    changes = models.JSONField("détails", default=dict, blank=True)

    ip_address = models.GenericIPAddressField("adresse IP", null=True, blank=True)
    user_agent = models.CharField("navigateur", max_length=255, blank=True)

    previous_hash = models.CharField("empreinte précédente", max_length=64)
    hash = models.CharField("empreinte", max_length=64, unique=True)

    objects = AuditEventQuerySet.as_manager()

    class Meta:
        verbose_name = "événement d'audit"
        verbose_name_plural = "journal d'audit"
        ordering = ["-sequence"]
        indexes = [models.Index(fields=["organization", "-sequence"])]

    def __str__(self) -> str:
        return f"#{self.sequence} {self.get_action_display()} — {self.actor_email or 'système'}"

    # --- Immuabilité au niveau du code ---
    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionError("Le journal d'audit est en ajout seul : modification interdite.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Le journal d'audit est en ajout seul : suppression interdite.")
