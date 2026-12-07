"""
Catalogue de suggestions de l'assistant (EF-102) et moteur de correspondance.

Le catalogue est RÉDIGÉ PAR LE PROJET (RM-17) : aucune phrase de norme, aucun contenu
de la base de connaissances MEHARI. Les mesures citent seulement des IDENTIFIANTS de
référentiels (ISO/IEC 27001 annexe A, NIS2 article 21.2), avec des intitulés propres.

Chaque suggestion déclare :
- sa cible (le formulaire qu'elle préremplira : valeur métier, bien support...) ;
- les valeurs proposées (champs descriptifs seulement : les cotations restent à
  l'analyste) ;
- ses conditions : secteurs, types de SI, données, exposition à Internet, entité NIS2.
  Sans condition, elle fait partie du socle commun proposé à tous.

Le moteur (suggest) est une FONCTION PURE : il reçoit un profil et renvoie les
suggestions qui s'y appliquent, avec la raison de chacune (EF-102 CA5).
"""

from dataclasses import dataclass, field

from django.utils.translation import gettext_lazy as _

from apps.ebios.models import (
    AssetType,
    BusinessValueNature,
    ImpactCategory,
    RiskSourceCategory,
    SecurityCriterion,
    StakeholderCategory,
)
from apps.treatment.models import MeasureType

from .models import DataType, Sector, SystemType

# Cibles : slug du type d'élément d'EBIOS RM, ou « mesures » (plan de traitement).
BUSINESS_VALUES = "valeurs-metier"
SUPPORTING_ASSETS = "biens-supports"
FEARED_EVENTS = "evenements-redoutes"
RISK_ORIGINS = "sources-de-risque"
STAKEHOLDERS = "parties-prenantes"
MEASURES = "mesures"

TARGETS = {
    BUSINESS_VALUES: _("Valeurs métier"),
    SUPPORTING_ASSETS: _("Biens supports"),
    FEARED_EVENTS: _("Événements redoutés"),
    RISK_ORIGINS: _("Sources de risque et objectifs visés"),
    STAKEHOLDERS: _("Parties prenantes"),
    MEASURES: _("Mesures de sécurité"),
}

# Champs que chaque cible accepte de recevoir d'une suggestion (descriptifs seulement).
PREFILLABLE = {
    BUSINESS_VALUES: {"name", "nature", "description"},
    SUPPORTING_ASSETS: {"name", "asset_type", "description"},
    FEARED_EVENTS: {"criterion", "description", "impact_categories"},
    RISK_ORIGINS: {"risk_source", "source_category", "target_objective"},
    STAKEHOLDERS: {"name", "category", "description"},
    MEASURES: {"title", "measure_type", "description"},
}


@dataclass(frozen=True)
class Profile:
    """Ce que le moteur sait du contexte (construit depuis le modèle par from_context)."""

    sector: str = ""
    systems: frozenset = frozenset()
    data: frozenset = frozenset()
    internet: bool = False
    nis2: bool = False


@dataclass(frozen=True)
class Suggestion:
    code: str
    target: str
    values: dict = field(hash=False, compare=False)
    sectors: frozenset = frozenset()
    systems: frozenset = frozenset()
    data: frozenset = frozenset()
    internet: bool = False
    nis2: bool = False
    iso: tuple = ()  # identifiants ISO/IEC 27001:2022 annexe A
    nis2_refs: tuple = ()  # identifiants NIS2, article 21.2

    @property
    def is_common(self) -> bool:
        return not (self.sectors or self.systems or self.data or self.internet or self.nis2)


@dataclass(frozen=True)
class Match:
    suggestion: Suggestion
    reasons: tuple  # libellés lisibles : « Santé », « Portail web exposé »...


COMMON = _("socle commun")
REASON_INTERNET = _("exposé à Internet")
REASON_NIS2 = _("entité soumise à NIS2")


def suggest(profile: Profile, target: str, catalogue=None) -> list[Match]:
    """
    Suggestions d'une cible pour un profil, des plus ciblées aux plus générales.
    Une suggestion s'applique si l'une de ses conditions est remplie ; une suggestion
    sans condition (socle commun) s'applique toujours.
    """
    matches = []
    for suggestion in CATALOGUE if catalogue is None else catalogue:
        if suggestion.target != target:
            continue
        if suggestion.is_common:
            matches.append(Match(suggestion, (COMMON,)))
            continue
        reasons = []
        if profile.sector in suggestion.sectors:
            reasons.append(Sector(profile.sector).label)
        reasons += [
            SystemType(c).label
            for c in SystemType.values
            if c in suggestion.systems & profile.systems
        ]
        reasons += [
            DataType(c).label for c in DataType.values if c in suggestion.data & profile.data
        ]
        if suggestion.internet and profile.internet:
            reasons.append(REASON_INTERNET)
        if suggestion.nis2 and profile.nis2:
            reasons.append(REASON_NIS2)
        if reasons:
            matches.append(Match(suggestion, tuple(reasons)))
    # Tri stable : plus de raisons d'abord, socle commun en dernier, ordre du catalogue sinon.
    return sorted(matches, key=lambda m: (m.suggestion.is_common, -len(m.reasons)))


def from_context(context, organization) -> Profile:
    """Profil du moteur à partir du contexte enregistré (ou None) et de l'organisation."""
    from apps.organizations.models import Nis2Category

    nis2 = organization.nis2_category in (Nis2Category.ESSENTIAL, Nis2Category.IMPORTANT)
    if context is None:
        return Profile(nis2=nis2)
    return Profile(
        sector=context.sector,
        systems=frozenset(context.system_types),
        data=frozenset(context.data_types),
        internet=context.internet_exposed,
        nis2=nis2,
    )


# --------------------------------------------------------------------------- #
# Le catalogue                                                                 #
# --------------------------------------------------------------------------- #

S, T, D = Sector, SystemType, DataType


def _s(code, target, values, **conditions):
    conditions = {
        k: frozenset(v) if isinstance(v, (list, tuple, set)) else v for k, v in conditions.items()
    }
    return Suggestion(code, target, values, **conditions)


CATALOGUE = (
    # --- Atelier 1 : valeurs métier ---------------------------------------------- #
    _s(
        "BV-CARE",
        BUSINESS_VALUES,
        {
            "name": _("Prise en charge des patients"),
            "nature": BusinessValueNature.PROCESS,
            "description": _("Accueil, diagnostic, soins et suivi des patients."),
        },
        sectors=[S.HEALTH],
    ),
    _s(
        "BV-PATIENT-RECORD",
        BUSINESS_VALUES,
        {
            "name": _("Dossier patient"),
            "nature": BusinessValueNature.INFORMATION,
            "description": _("Informations médicales et administratives de chaque patient."),
        },
        sectors=[S.HEALTH],
        data=[D.HEALTH],
    ),
    _s(
        "BV-PAYMENTS",
        BUSINESS_VALUES,
        {
            "name": _("Traitement des paiements"),
            "nature": BusinessValueNature.PROCESS,
            "description": _("Émission, réception et contrôle des paiements."),
        },
        sectors=[S.FINANCE],
        data=[D.PAYMENT],
    ),
    _s(
        "BV-CUSTOMER-ACCOUNTS",
        BUSINESS_VALUES,
        {
            "name": _("Comptes et contrats clients"),
            "nature": BusinessValueNature.INFORMATION,
            "description": _("Identité, contrats, soldes et historique des clients."),
        },
        sectors=[S.FINANCE],
    ),
    _s(
        "BV-PRODUCTION",
        BUSINESS_VALUES,
        {
            "name": _("Pilotage de la production"),
            "nature": BusinessValueNature.PROCESS,
            "description": _(
                "Conduite des lignes de production et respect des consignes de sécurité."
            ),
        },
        sectors=[S.INDUSTRY],
        systems=[T.INDUSTRIAL],
    ),
    _s(
        "BV-KNOW-HOW",
        BUSINESS_VALUES,
        {
            "name": _("Savoir-faire et plans de fabrication"),
            "nature": BusinessValueNature.INFORMATION,
            "description": _(
                "Procédés, formules, plans et paramètres qui font l'avantage de l'entreprise."
            ),
        },
        sectors=[S.INDUSTRY],
        data=[D.INTELLECTUAL_PROPERTY],
    ),
    _s(
        "BV-PUBLIC-SERVICE",
        BUSINESS_VALUES,
        {
            "name": _("Services rendus aux usagers"),
            "nature": BusinessValueNature.PROCESS,
            "description": _("Démarches, demandes et prestations délivrées au public."),
        },
        sectors=[S.PUBLIC],
        systems=[T.WEB_PORTAL],
    ),
    _s(
        "BV-CITIZEN-DATA",
        BUSINESS_VALUES,
        {
            "name": _("Données des usagers"),
            "nature": BusinessValueNature.INFORMATION,
            "description": _("Informations transmises par les usagers lors de leurs démarches."),
        },
        sectors=[S.PUBLIC],
    ),
    _s(
        "BV-ORDERS",
        BUSINESS_VALUES,
        {
            "name": _("Prise de commande et facturation"),
            "nature": BusinessValueNature.PROCESS,
            "description": _("De la commande du client jusqu'à l'encaissement."),
        },
        sectors=[S.SME],
    ),
    _s(
        "BV-STAFF-DATA",
        BUSINESS_VALUES,
        {
            "name": _("Données du personnel et paie"),
            "nature": BusinessValueNature.INFORMATION,
            "description": _("Dossiers des salariés, éléments de paie et coordonnées bancaires."),
        },
        data=[D.PERSONAL],
    ),
    _s(
        "BV-ACCOUNTING",
        BUSINESS_VALUES,
        {
            "name": _("Comptabilité"),
            "nature": BusinessValueNature.INFORMATION,
            "description": _("Écritures, pièces justificatives et états financiers."),
        },
    ),
    # --- Atelier 1 : biens supports ----------------------------------------------- #
    _s(
        "SA-DIRECTORY",
        SUPPORTING_ASSETS,
        {
            "name": _("Annuaire et comptes d'administration"),
            "asset_type": AssetType.SOFTWARE,
            "description": _(
                "Annuaire des comptes et droits ; sa compromission ouvre tout le réseau."
            ),
        },
        systems=[T.NETWORK],
    ),
    _s(
        "SA-MAIL",
        SUPPORTING_ASSETS,
        {
            "name": _("Messagerie"),
            "asset_type": AssetType.SOFTWARE,
            "description": _("Messagerie de l'organisation, première porte d'entrée des attaques."),
        },
        systems=[T.WORKSTATION_MAIL],
    ),
    _s(
        "SA-WORKSTATIONS",
        SUPPORTING_ASSETS,
        {
            "name": _("Postes de travail"),
            "asset_type": AssetType.HARDWARE,
            "description": _("Ordinateurs fixes et portables des utilisateurs."),
        },
        systems=[T.WORKSTATION_MAIL],
    ),
    _s(
        "SA-CLOUD-TENANT",
        SUPPORTING_ASSETS,
        {
            "name": _("Abonnement et console d'administration cloud"),
            "asset_type": AssetType.PROVIDER,
            "description": _(
                "Espace loué chez le fournisseur cloud et ses comptes d'administration."
            ),
        },
        systems=[T.CLOUD],
    ),
    _s(
        "SA-SAAS",
        SUPPORTING_ASSETS,
        {
            "name": _("Applications en ligne (SaaS)"),
            "asset_type": AssetType.PROVIDER,
            "description": _("Logiciels utilisés par abonnement, hébergés par l'éditeur."),
        },
        systems=[T.CLOUD],
    ),
    _s(
        "SA-WEB-PORTAL",
        SUPPORTING_ASSETS,
        {
            "name": _("Portail web et son hébergement"),
            "asset_type": AssetType.SOFTWARE,
            "description": _(
                "Site ou portail accessible depuis Internet, avec son serveur et sa base."
            ),
        },
        systems=[T.WEB_PORTAL],
        internet=True,
    ),
    _s(
        "SA-INDUSTRIAL-CONTROL",
        SUPPORTING_ASSETS,
        {
            "name": _("Automates et supervision industrielle"),
            "asset_type": AssetType.HARDWARE,
            "description": _("Automates, postes de supervision et réseau de terrain."),
        },
        sectors=[S.INDUSTRY],
        systems=[T.INDUSTRIAL],
    ),
    _s(
        "SA-BUSINESS-APP",
        SUPPORTING_ASSETS,
        {
            "name": _("Application métier et sa base de données"),
            "asset_type": AssetType.SOFTWARE,
            "description": _("Logiciel central de l'activité et les données qu'il gère."),
        },
        systems=[T.BUSINESS_APP],
    ),
    _s(
        "SA-NETWORK",
        SUPPORTING_ASSETS,
        {
            "name": _("Réseau interne et pare-feu"),
            "asset_type": AssetType.NETWORK,
            "description": _("Équipements réseau, accès distants et filtrage."),
        },
        systems=[T.NETWORK],
    ),
    _s(
        "SA-MEDICAL-DEVICES",
        SUPPORTING_ASSETS,
        {
            "name": _("Équipements biomédicaux connectés"),
            "asset_type": AssetType.HARDWARE,
            "description": _("Appareils de soin ou d'analyse reliés au réseau."),
        },
        sectors=[S.HEALTH],
    ),
    _s(
        "SA-IT-PROVIDER",
        SUPPORTING_ASSETS,
        {
            "name": _("Prestataire informatique"),
            "asset_type": AssetType.PROVIDER,
            "description": _("Société qui administre ou maintient tout ou partie du système."),
        },
        sectors=[S.SME],
    ),
    _s(
        "SA-BACKUPS",
        SUPPORTING_ASSETS,
        {
            "name": _("Sauvegardes"),
            "asset_type": AssetType.HARDWARE,
            "description": _(
                "Supports et services de sauvegarde ; dernier recours après une attaque."
            ),
        },
    ),
    _s(
        "SA-IT-TEAM",
        SUPPORTING_ASSETS,
        {
            "name": _("Équipe d'administration informatique"),
            "asset_type": AssetType.PERSON,
            "description": _("Personnes qui détiennent les droits les plus étendus."),
        },
    ),
    # --- Atelier 1 : événements redoutés ------------------------------------------ #
    _s(
        "FE-LONG-OUTAGE",
        FEARED_EVENTS,
        {
            "criterion": SecurityCriterion.AVAILABILITY,
            "description": _("Arrêt prolongé du système après une attaque (plusieurs jours)."),
            "impact_categories": [ImpactCategory.MISSIONS, ImpactCategory.FINANCIAL],
        },
    ),
    _s(
        "FE-HEALTH-LEAK",
        FEARED_EVENTS,
        {
            "criterion": SecurityCriterion.CONFIDENTIALITY,
            "description": _("Divulgation de données de santé à des personnes non autorisées."),
            "impact_categories": [
                ImpactCategory.HUMAN,
                ImpactCategory.LEGAL,
                ImpactCategory.REPUTATION,
            ],
        },
        data=[D.HEALTH],
    ),
    _s(
        "FE-PAYMENT-FRAUD",
        FEARED_EVENTS,
        {
            "criterion": SecurityCriterion.INTEGRITY,
            "description": _(
                "Modification d'ordres de paiement ou de coordonnées bancaires (fraude)."
            ),
            "impact_categories": [ImpactCategory.FINANCIAL, ImpactCategory.LEGAL],
        },
        sectors=[S.FINANCE],
        data=[D.PAYMENT],
    ),
    _s(
        "FE-PERSONAL-LEAK",
        FEARED_EVENTS,
        {
            "criterion": SecurityCriterion.CONFIDENTIALITY,
            "description": _("Fuite de données personnelles (clients, usagers ou salariés)."),
            "impact_categories": [ImpactCategory.LEGAL, ImpactCategory.REPUTATION],
        },
        data=[D.PERSONAL],
    ),
    _s(
        "FE-KNOW-HOW-THEFT",
        FEARED_EVENTS,
        {
            "criterion": SecurityCriterion.CONFIDENTIALITY,
            "description": _("Vol de savoir-faire ou de secrets d'affaires."),
            "impact_categories": [ImpactCategory.FINANCIAL, ImpactCategory.GOVERNANCE],
        },
        data=[D.INTELLECTUAL_PROPERTY],
    ),
    _s(
        "FE-PROCESS-TAMPERING",
        FEARED_EVENTS,
        {
            "criterion": SecurityCriterion.INTEGRITY,
            "description": _("Modification des consignes d'un procédé industriel."),
            "impact_categories": [
                ImpactCategory.HUMAN,
                ImpactCategory.MATERIAL,
                ImpactCategory.ENVIRONMENTAL,
            ],
        },
        sectors=[S.INDUSTRY],
        systems=[T.INDUSTRIAL],
    ),
    _s(
        "FE-DEFACEMENT",
        FEARED_EVENTS,
        {
            "criterion": SecurityCriterion.INTEGRITY,
            "description": _("Défiguration ou détournement du site public."),
            "impact_categories": [ImpactCategory.REPUTATION, ImpactCategory.MISSIONS],
        },
        systems=[T.WEB_PORTAL],
        internet=True,
    ),
    _s(
        "FE-NO-EVIDENCE",
        FEARED_EVENTS,
        {
            "criterion": SecurityCriterion.TRACEABILITY,
            "description": _(
                "Impossibilité de prouver qui a fait quoi sur des opérations sensibles."
            ),
            "impact_categories": [ImpactCategory.LEGAL, ImpactCategory.GOVERNANCE],
        },
        sectors=[S.FINANCE, S.PUBLIC],
    ),
    # --- Atelier 2 : sources de risque et objectifs visés ------------------------- #
    _s(
        "RO-RANSOM",
        RISK_ORIGINS,
        {
            "risk_source": _("Groupe cybercriminel"),
            "source_category": RiskSourceCategory.ORGANIZED_CRIME,
            "target_objective": _("Extorquer une rançon"),
        },
    ),
    _s(
        "RO-INSIDER",
        RISK_ORIGINS,
        {
            "risk_source": _("Salarié ou prestataire malveillant"),
            "source_category": RiskSourceCategory.INSIDER,
            "target_objective": _("Nuire à l'organisation ou se venger"),
        },
    ),
    _s(
        "RO-DATA-RESALE",
        RISK_ORIGINS,
        {
            "risk_source": _("Groupe cybercriminel"),
            "source_category": RiskSourceCategory.ORGANIZED_CRIME,
            "target_objective": _("Voler des données pour les revendre"),
        },
        data=[D.HEALTH, D.PERSONAL, D.PAYMENT],
    ),
    _s(
        "RO-FRAUD",
        RISK_ORIGINS,
        {
            "risk_source": _("Fraudeur organisé"),
            "source_category": RiskSourceCategory.ORGANIZED_CRIME,
            "target_objective": _("Détourner des paiements"),
        },
        sectors=[S.FINANCE],
        data=[D.PAYMENT],
    ),
    _s(
        "RO-ACTIVIST",
        RISK_ORIGINS,
        {
            "risk_source": _("Hacktiviste"),
            "source_category": RiskSourceCategory.ACTIVIST,
            "target_objective": _("Rendre indisponible ou défigurer le site public"),
        },
        sectors=[S.PUBLIC],
        systems=[T.WEB_PORTAL],
    ),
    _s(
        "RO-STATE",
        RISK_ORIGINS,
        {
            "risk_source": _("Service de renseignement étranger"),
            "source_category": RiskSourceCategory.STATE,
            "target_objective": _("Espionner ou préparer un sabotage"),
        },
        sectors=[S.INDUSTRY, S.PUBLIC],
        nis2=True,
    ),
    _s(
        "RO-COMPETITOR",
        RISK_ORIGINS,
        {
            "risk_source": _("Concurrent peu scrupuleux"),
            "source_category": RiskSourceCategory.COMPETITOR,
            "target_objective": _("Obtenir un avantage commercial"),
        },
        sectors=[S.INDUSTRY],
        data=[D.INTELLECTUAL_PROPERTY],
    ),
    _s(
        "RO-AMATEUR",
        RISK_ORIGINS,
        {
            "risk_source": _("Amateur"),
            "source_category": RiskSourceCategory.AMATEUR,
            "target_objective": _("Tester ses compétences ou se faire remarquer"),
        },
        internet=True,
    ),
    # --- Atelier 3 : parties prenantes -------------------------------------------- #
    _s(
        "SH-IT-PROVIDER",
        STAKEHOLDERS,
        {
            "name": _("Prestataire d'infogérance"),
            "category": StakeholderCategory.PROVIDER,
            "description": _(
                "Administre tout ou partie du système, souvent avec des droits étendus."
            ),
        },
    ),
    _s(
        "SH-CLOUD",
        STAKEHOLDERS,
        {
            "name": _("Fournisseur cloud"),
            "category": StakeholderCategory.PROVIDER,
            "description": _("Héberge des données ou des applications de l'organisation."),
        },
        systems=[T.CLOUD],
    ),
    _s(
        "SH-SOFTWARE-VENDOR",
        STAKEHOLDERS,
        {
            "name": _("Éditeur de l'application métier"),
            "category": StakeholderCategory.PROVIDER,
            "description": _("Fournit et maintient le logiciel, parfois avec un accès à distance."),
        },
        systems=[T.BUSINESS_APP],
    ),
    _s(
        "SH-INDUSTRIAL-MAINTENANCE",
        STAKEHOLDERS,
        {
            "name": _("Mainteneur des équipements industriels"),
            "category": StakeholderCategory.PROVIDER,
            "description": _("Intervient sur les automates, sur site ou à distance."),
        },
        sectors=[S.INDUSTRY],
        systems=[T.INDUSTRIAL],
    ),
    _s(
        "SH-BIOMEDICAL",
        STAKEHOLDERS,
        {
            "name": _("Fournisseur d'équipements biomédicaux"),
            "category": StakeholderCategory.PROVIDER,
            "description": _("Installe et maintient les appareils connectés."),
        },
        sectors=[S.HEALTH],
    ),
    _s(
        "SH-CARE-PARTNERS",
        STAKEHOLDERS,
        {
            "name": _("Partenaires de soins connectés"),
            "category": StakeholderCategory.PARTNER,
            "description": _(
                "Laboratoires, établissements ou praticiens qui échangent des données."
            ),
        },
        sectors=[S.HEALTH],
        data=[D.HEALTH],
    ),
    _s(
        "SH-PAYMENT-PROVIDER",
        STAKEHOLDERS,
        {
            "name": _("Prestataire de paiement"),
            "category": StakeholderCategory.PARTNER,
            "description": _("Traite les paiements pour le compte de l'organisation."),
        },
        data=[D.PAYMENT],
    ),
    _s(
        "SH-PORTAL-USERS",
        STAKEHOLDERS,
        {
            "name": _("Clients et usagers du portail"),
            "category": StakeholderCategory.CLIENT,
            "description": _(
                "Se connectent depuis Internet ; leurs comptes peuvent être détournés."
            ),
        },
        systems=[T.WEB_PORTAL],
    ),
    _s(
        "SH-AUTHORITY",
        STAKEHOLDERS,
        {
            "name": _("Autorité de tutelle ou de contrôle"),
            "category": StakeholderCategory.AUTHORITY,
            "description": _("Reçoit des déclarations ou des échanges de données réguliers."),
        },
        sectors=[S.FINANCE, S.PUBLIC],
        nis2=True,
    ),
    _s(
        "SH-ACCOUNTANT",
        STAKEHOLDERS,
        {
            "name": _("Cabinet comptable"),
            "category": StakeholderCategory.PROVIDER,
            "description": _("Accède aux données financières et parfois aux outils de paie."),
        },
        sectors=[S.SME],
    ),
    # --- Traitement : mesures de sécurité ----------------------------------------- #
    _s(
        "MS-MFA",
        MEASURES,
        {
            "title": _("Authentification multifacteur pour les accès distants et l'administration"),
            "measure_type": MeasureType.PROTECTION,
            "description": _(
                "Exiger un second facteur pour la messagerie, le VPN, le cloud et les comptes "
                "d'administration."
            ),
        },
        iso=("A.8.5",),
        nis2_refs=("21.2.j",),
    ),
    _s(
        "MS-BACKUPS",
        MEASURES,
        {
            "title": _("Sauvegardes hors ligne et tests de restauration"),
            "measure_type": MeasureType.RESILIENCE,
            "description": _(
                "Conserver une copie déconnectée et vérifier régulièrement qu'on sait restaurer."
            ),
        },
        iso=("A.8.13",),
        nis2_refs=("21.2.c",),
    ),
    _s(
        "MS-LOGGING",
        MEASURES,
        {
            "title": _("Journalisation et surveillance des événements de sécurité"),
            "measure_type": MeasureType.DEFENSE,
            "description": _(
                "Centraliser les journaux importants et les examiner pour détecter les attaques."
            ),
        },
        iso=("A.8.15", "A.8.16"),
        nis2_refs=("21.2.b",),
    ),
    _s(
        "MS-PATCHING",
        MEASURES,
        {
            "title": _("Application rapide des correctifs de sécurité"),
            "measure_type": MeasureType.PROTECTION,
            "description": _(
                "Suivre les vulnérabilités publiées et corriger d'abord ce qui est exposé."
            ),
        },
        systems=[T.WEB_PORTAL],
        internet=True,
        iso=("A.8.8",),
        nis2_refs=("21.2.e",),
    ),
    _s(
        "MS-ADMIN-ACCOUNTS",
        MEASURES,
        {
            "title": _("Comptes d'administration séparés et postes dédiés"),
            "measure_type": MeasureType.PROTECTION,
            "description": _(
                "Ne jamais administrer avec le compte de tous les jours ni depuis un poste qui "
                "navigue sur Internet."
            ),
        },
        systems=[T.NETWORK, T.CLOUD],
        iso=("A.8.2",),
        nis2_refs=("21.2.i",),
    ),
    _s(
        "MS-INCIDENTS",
        MEASURES,
        {
            "title": _("Procédure de gestion et de déclaration des incidents"),
            "measure_type": MeasureType.DEFENSE,
            "description": _(
                "Savoir qui prévenir, quoi faire et dans quels délais déclarer un incident."
            ),
        },
        nis2=True,
        iso=("A.5.24", "A.5.26"),
        nis2_refs=("21.2.b",),
    ),
    _s(
        "MS-CONTINUITY",
        MEASURES,
        {
            "title": _("Plan de continuité et de reprise d'activité"),
            "measure_type": MeasureType.RESILIENCE,
            "description": _(
                "Prévoir le fonctionnement en mode dégradé et l'ordre de redémarrage des systèmes."
            ),
        },
        sectors=[S.HEALTH, S.INDUSTRY],
        nis2=True,
        iso=("A.5.30",),
        nis2_refs=("21.2.c",),
    ),
    _s(
        "MS-SUPPLIERS",
        MEASURES,
        {
            "title": _("Clauses de sécurité et suivi des prestataires"),
            "measure_type": MeasureType.GOVERNANCE,
            "description": _(
                "Inscrire les exigences de sécurité dans les contrats et vérifier qu'elles sont "
                "tenues."
            ),
        },
        systems=[T.CLOUD],
        nis2=True,
        iso=("A.5.19", "A.5.20"),
        nis2_refs=("21.2.d",),
    ),
    _s(
        "MS-PHISHING-AWARENESS",
        MEASURES,
        {
            "title": _("Sensibilisation au hameçonnage"),
            "measure_type": MeasureType.GOVERNANCE,
            "description": _("Apprendre à reconnaître un message piégé et à le signaler."),
        },
        systems=[T.WORKSTATION_MAIL],
        iso=("A.6.3",),
        nis2_refs=("21.2.g",),
    ),
    _s(
        "MS-INDUSTRIAL-SEGMENTATION",
        MEASURES,
        {
            "title": _("Cloisonnement du réseau industriel"),
            "measure_type": MeasureType.PROTECTION,
            "description": _(
                "Séparer le réseau de production du réseau de bureau et filtrer les échanges."
            ),
        },
        systems=[T.INDUSTRIAL],
        iso=("A.8.22",),
        nis2_refs=("21.2.e",),
    ),
    _s(
        "MS-ENCRYPTION",
        MEASURES,
        {
            "title": _("Chiffrement des données sensibles"),
            "measure_type": MeasureType.PROTECTION,
            "description": _(
                "Chiffrer les données sensibles stockées et échangées, et protéger les clés."
            ),
        },
        data=[D.HEALTH, D.PAYMENT, D.PERSONAL],
        iso=("A.8.24",),
        nis2_refs=("21.2.h",),
    ),
    _s(
        "MS-WEB-PROTECTION",
        MEASURES,
        {
            "title": _("Protection du portail exposé"),
            "measure_type": MeasureType.PROTECTION,
            "description": _(
                "Filtrage applicatif, durcissement du serveur et tests d'intrusion réguliers."
            ),
        },
        systems=[T.WEB_PORTAL],
        iso=("A.8.20", "A.8.29"),
        nis2_refs=("21.2.e",),
    ),
    _s(
        "MS-ACCESS-REVIEW",
        MEASURES,
        {
            "title": _("Revue périodique des droits d'accès"),
            "measure_type": MeasureType.GOVERNANCE,
            "description": _(
                "Vérifier chaque année qui a accès à quoi et retirer les droits inutiles."
            ),
        },
        sectors=[S.FINANCE],
        data=[D.PERSONAL],
        iso=("A.5.18",),
        nis2_refs=("21.2.i",),
    ),
)
