"""
Contenu du jeu de démonstration (EF-60). ENTIÈREMENT FICTIF (CA3) : aucune organisation,
personne ou donnée réelle. Les noms de personnes portent le nom « Démo », les adresses
utilisent le domaine réservé « .test » (RFC 2606), qui n'existe pas sur Internet.

Ce module ne contient que des DONNÉES ; la construction passe par les services de
l'application (builder.py), exactement comme une saisie dans l'interface.

Les éléments se référencent par une clé courte (« dpi », « rancon »...) que le
constructeur remplace par l'objet créé.
"""

from apps.organizations.models import Nis2Category, Role

ORGANIZATION = {
    "name": "Clinique des Tilleuls (fictive, démonstration)",
    "sector": "Santé (fictif)",
    # Une clinique privée est une entité « importante » au sens de NIS2 (annexe I, santé).
    "nis2_category": Nis2Category.IMPORTANT,
}

EMAIL_DOMAIN = "demo-grc.test"

# Un compte par rôle (CA2). Ordre : le RSSI d'abord (il crée l'organisation).
ACCOUNTS = (
    (Role.RSSI, "rssi", "Camille Démo"),
    (Role.RISK_MANAGER, "risques", "Dominique Démo"),
    (Role.CONTRIBUTOR, "contributeur", "Sacha Démo"),
    (Role.AUDITOR, "auditeur", "Alex Démo"),
    (Role.READER, "lecteur", "Lou Démo"),
)

# --------------------------------------------------------------------------- #
# Étude EBIOS RM                                                              #
# --------------------------------------------------------------------------- #

STUDY = {
    "name": "Système d'information clinique (démonstration)",
    "scope": (
        "Dossier patient informatisé, portail de rendez-vous et échanges avec le "
        "laboratoire partenaire. Données fictives."
    ),
}

# --------------------------------------------------------------------------- #
# Étude MEHARI (en cours) : la même clinique, vue par ses scénarios de risque   #
# --------------------------------------------------------------------------- #

MEHARI_STUDY = {
    "name": "Services généraux et postes de travail (MEHARI, démonstration)",
    "scope": "Postes de travail, messagerie, locaux techniques. Données fictives.",
    "method": "MEHARI",
}

# Cotations : exposition naturelle et impact intrinsèque (1 à 4), puis efficacité des
# mesures en place (None : aucune). Rédigé pour la démonstration (aucun contenu CLUSIF).
_NO_MEASURE = dict.fromkeys(("dissuasion", "prevention", "confinement", "palliation", "recovery"))
MEHARI_SCENARIOS = (
    {
        **_NO_MEASURE,
        "name": "Vol d'un ordinateur portable de consultation",
        "asset": "Portables des médecins",
        "criterion": "CONFIDENTIALITY",
        "description": "Portable oublié ou volé lors d'une consultation extérieure.",
        "natural_exposure": 4,
        "intrinsic_impact": 3,
        "prevention": 4,
        "recovery": 3,
        "existing_measures": "Disques chiffrés, verrouillage automatique, sauvegarde "
        "quotidienne des documents.",
    },
    {
        **_NO_MEASURE,
        "name": "Hameçonnage d'un compte de messagerie",
        "asset": "Messagerie",
        "criterion": "CONFIDENTIALITY",
        "description": "Identifiants saisis sur une fausse page de connexion.",
        "natural_exposure": 4,
        "intrinsic_impact": 3,
        "dissuasion": 2,
        "prevention": 2,
        "existing_measures": "Sensibilisation annuelle ; double authentification non "
        "encore généralisée.",
    },
    {
        **_NO_MEASURE,
        "name": "Panne de climatisation de la salle serveurs",
        "asset": "Local technique",
        "criterion": "AVAILABILITY",
        "description": "",
        "natural_exposure": 2,
        "intrinsic_impact": 4,
        "confinement": 3,
        "palliation": 3,
        "existing_measures": "Sonde de température avec alerte, climatiseur de secours.",
    },
    {
        **_NO_MEASURE,
        "name": "Erreur de saisie dans le planning des blocs",
        "asset": "Planning opératoire",
        "criterion": "INTEGRITY",
        "description": "",
        "natural_exposure": 3,
        "intrinsic_impact": 2,
        "existing_measures": "",
    },
)

MISSIONS = {
    "soigner": {"name": "Soigner les patients hospitalisés", "description": ""},
    "consulter": {"name": "Assurer les consultations externes", "description": ""},
}

BUSINESS_VALUES = {
    "dossier": {
        "name": "Dossier patient informatisé",
        "nature": "INFORMATION",
        "owner": "Direction des soins",
        "mission": "soigner",
        "description": "Antécédents, prescriptions et comptes rendus.",
    },
    "rdv": {
        "name": "Prise de rendez-vous",
        "nature": "PROCESS",
        "owner": "Accueil",
        "mission": "consulter",
        "description": "",
    },
    "analyses": {
        "name": "Résultats d'analyses",
        "nature": "INFORMATION",
        "owner": "Laboratoire",
        "mission": "soigner",
        "description": "",
    },
}

SUPPORTING_ASSETS = {
    "serveur": {
        "name": "Serveur du dossier patient",
        "asset_type": "HARDWARE",
        "owner": "DSI",
        "business_values": ["dossier", "analyses"],
        "description": "",
    },
    "logiciel": {
        "name": "Logiciel de dossier patient",
        "asset_type": "SOFTWARE",
        "owner": "DSI",
        "business_values": ["dossier"],
        "description": "",
    },
    "portail": {
        "name": "Portail de rendez-vous en ligne",
        "asset_type": "SOFTWARE",
        "owner": "DSI",
        "business_values": ["rdv"],
        "description": "",
    },
    "reseau": {
        "name": "Réseau interne",
        "asset_type": "NETWORK",
        "owner": "DSI",
        "business_values": ["dossier", "rdv", "analyses"],
        "description": "",
    },
    "infogerance": {
        "name": "Prestataire d'infogérance",
        "asset_type": "PROVIDER",
        "owner": "DSI",
        "business_values": ["dossier"],
        "description": "Administration à distance des serveurs.",
    },
}

FEARED_EVENTS = {
    "dpi_indispo": {
        "business_value": "dossier",
        "criterion": "AVAILABILITY",
        "description": "Dossier patient indisponible plus de 4 heures",
        "impact_categories": ["HUMAN", "MISSIONS"],
        "impacts": "Retards de prise en charge, retour au papier.",
        "gravity": 4,
    },
    "dpi_fuite": {
        "business_value": "dossier",
        "criterion": "CONFIDENTIALITY",
        "description": "Divulgation de dossiers patients",
        "impact_categories": ["LEGAL", "REPUTATION"],
        "impacts": "Notification à l'autorité de contrôle, perte de confiance.",
        "gravity": 3,
    },
    "rdv_indispo": {
        "business_value": "rdv",
        "criterion": "AVAILABILITY",
        "description": "Portail de rendez-vous indisponible plus de 2 jours",
        "impact_categories": ["MISSIONS", "FINANCIAL"],
        "impacts": "Report de consultations.",
        "gravity": 2,
    },
    "analyses_alterees": {
        "business_value": "analyses",
        "criterion": "INTEGRITY",
        "description": "Résultats d'analyses altérés",
        "impact_categories": ["HUMAN"],
        "impacts": "Erreur de diagnostic ou de traitement.",
        "gravity": 4,
    },
}

BASELINE = (
    {
        "name": "ISO/IEC 27001:2022",
        "baseline_type": "STANDARD",
        "application_status": "PARTIAL",
        "gaps": "Continuité d'activité et sauvegardes à renforcer.",
    },
    {
        "name": "Directive NIS2 (article 21)",
        "baseline_type": "REGULATION",
        "application_status": "PARTIAL",
        "gaps": "Gestion des incidents et continuité à formaliser.",
    },
    {
        "name": "Règlement général sur la protection des données (RGPD)",
        "baseline_type": "REGULATION",
        "application_status": "PARTIAL",
        "gaps": "Registre des traitements incomplet.",
    },
    {
        "name": "Politique interne de mots de passe",
        "baseline_type": "INTERNAL",
        "application_status": "APPLIED",
        "gaps": "",
    },
)

# Socle relié au module Conformité (EF-20 CA3) : nom du référentiel -> évaluation.
BASELINE_LINKS = {
    "ISO/IEC 27001:2022": "iso",
    "Directive NIS2 (article 21)": "nis2",
}

RISK_ORIGIN_PAIRS = {
    "cybercrime": {
        "risk_source": "Groupe cybercriminel",
        "source_category": "ORGANIZED_CRIME",
        "target_objective": "Extorquer une rançon",
        "motivation": 4,
        "resources": 3,
        "activity": 4,
        "retained": True,
        "justification": "Le secteur de la santé est très ciblé par les rançongiciels.",
    },
    "vengeur": {
        "risk_source": "Employé mécontent",
        "source_category": "AVENGER",
        "target_objective": "Divulguer des données pour nuire",
        "motivation": 2,
        "resources": 2,
        "activity": 2,
        "retained": True,
        "justification": "Accès étendus aux dossiers patients.",
    },
    "hacktiviste": {
        "risk_source": "Hacktiviste",
        "source_category": "ACTIVIST",
        "target_objective": "Défigurer le portail",
        "motivation": 1,
        "resources": 2,
        "activity": 1,
        "retained": False,
        "justification": "",
    },
}

STAKEHOLDERS = {
    "infogereur": {
        "name": "Prestataire d'infogérance",
        "category": "PROVIDER",
        "description": "Administre les serveurs à distance.",
        "dependency": 4,
        "penetration": 4,
        "cyber_maturity": 2,
        "trust": 2,
        "measures": "Accès par bastion, authentification multifacteur, revue trimestrielle.",
        "residual_dependency": 4,
        "residual_penetration": 2,
        "residual_cyber_maturity": 3,
        "residual_trust": 3,
    },
    "laboratoire": {
        "name": "Laboratoire partenaire",
        "category": "PARTNER",
        "description": "Transmet les résultats d'analyses.",
        "dependency": 3,
        "penetration": 2,
        "cyber_maturity": 2,
        "trust": 3,
        "measures": "",
        "residual_dependency": None,
        "residual_penetration": None,
        "residual_cyber_maturity": None,
        "residual_trust": None,
    },
}

# Chaque scénario stratégique donne un risque du registre (EF-24).
STRATEGIC_SCENARIOS = {
    "rancon": {
        "name": "Rançongiciel via l'infogéreur",
        "risk_origin_pair": "cybercrime",
        "feared_event": "dpi_indispo",
        "attack_path": "Compromission du prestataire puis chiffrement du dossier patient.",
        "stakeholders": ["infogereur"],
    },
    "fuite": {
        "name": "Fuite de dossiers par un employé",
        "risk_origin_pair": "vengeur",
        "feared_event": "dpi_fuite",
        "attack_path": "Export massif de dossiers puis publication.",
        "stakeholders": [],
    },
    "laboratoire": {
        "name": "Altération des résultats via le laboratoire",
        "risk_origin_pair": "cybercrime",
        "feared_event": "analyses_alterees",
        "attack_path": "Compromission de l'interface d'échange avec le laboratoire.",
        "stakeholders": ["laboratoire"],
    },
    "portail": {
        "name": "Blocage du portail de rendez-vous",
        "risk_origin_pair": "cybercrime",
        "feared_event": "rdv_indispo",
        "attack_path": "Saturation du portail pour exiger une rançon.",
        "stakeholders": [],
    },
}

OPERATIONAL_SCENARIOS = (
    {
        "name": "Hameçonnage d'un technicien de l'infogéreur",
        "strategic_scenario": "rancon",
        "operating_mode": "Courriel piégé, vol d'identifiants, rebond par le bastion.",
        "supporting_assets": ["infogerance", "serveur"],
        "likelihood": 3,
        "likelihood_justification": "Technique très répandue, prestataire peu mature.",
    },
    {
        "name": "Exploitation d'une faille du VPN",
        "strategic_scenario": "rancon",
        "operating_mode": "Vulnérabilité publiée non corrigée sur le VPN.",
        "supporting_assets": ["reseau"],
        "likelihood": 2,
        "likelihood_justification": "Correctifs appliqués sous un mois.",
    },
    {
        "name": "Export massif depuis le dossier patient",
        "strategic_scenario": "fuite",
        "operating_mode": "Requêtes d'export répétées avec un compte légitime.",
        "supporting_assets": ["logiciel"],
        "likelihood": 3,
        "likelihood_justification": "Exports non journalisés, comptes parfois partagés.",
    },
    {
        "name": "Compromission de l'interface laboratoire",
        "strategic_scenario": "laboratoire",
        "operating_mode": "Injection de résultats falsifiés dans le flux d'échange.",
        "supporting_assets": ["serveur", "reseau"],
        "likelihood": 2,
        "likelihood_justification": "Flux chiffré mais sans contrôle d'intégrité.",
    },
    {
        "name": "Saturation du portail (déni de service)",
        "strategic_scenario": "portail",
        "operating_mode": "Attaque par déni de service distribué.",
        "supporting_assets": ["portail"],
        "likelihood": 3,
        "likelihood_justification": "Attaques fréquentes et peu coûteuses.",
    },
)

# Décisions de l'analyste sur chaque risque (atelier 5). « fuite » n'a volontairement
# pas d'évaluation résiduelle : le tableau de bord le signale par un astérisque.
RISK_DECISIONS = {
    "rancon": {
        "owner": "Directeur des systèmes d'information",
        "treatment_strategy": "REDUCE",
        "treatment_justification": "Risque critique pour la continuité des soins.",
        "residual_gravity": 4,
        "residual_likelihood": 1,
        "residual_justification": "Authentification multifacteur et sauvegardes hors ligne.",
    },
    "fuite": {
        "owner": "Déléguée à la protection des données",
        "treatment_strategy": "REDUCE",
        "treatment_justification": "Obligation de confidentialité des données de santé.",
    },
    "laboratoire": {
        "owner": "Responsable du laboratoire",
        "treatment_strategy": "REDUCE",
        "treatment_justification": "Conséquences directes sur les patients.",
        "residual_gravity": 4,
        "residual_likelihood": 1,
        "residual_justification": "Contrôle d'intégrité des résultats reçus.",
    },
    "portail": {
        "owner": "Responsable de l'accueil",
        "treatment_strategy": "ACCEPT",
        "treatment_justification": "Prise de rendez-vous par téléphone en secours.",
    },
}

# Acceptation formelle par le RSSI (RM-5), revue dans un an.
ACCEPTANCE = {
    "risk": "portail",
    "review_in_days": 365,
    "comment": "Mode dégradé par téléphone éprouvé ; risque revu dans un an.",
}

# --------------------------------------------------------------------------- #
# Plan de traitement                                                          #
# --------------------------------------------------------------------------- #
# « due_in_days » est relatif au jour du chargement : un nombre négatif donne une
# échéance passée (mesure en retard si elle est encore ouverte).

MEASURES = {
    "mfa": {
        "title": "Authentification multifacteur pour les accès de l'infogéreur",
        "measure_type": "PROTECTION",
        "owner": Role.RSSI,
        "due_in_days": -60,
        "estimated_cost": 8000,
        "status": "DONE",
        "progress": 100,
        "risks": ["rancon"],
    },
    "sauvegardes": {
        "title": "Sauvegardes hors ligne du dossier patient",
        "measure_type": "RESILIENCE",
        "owner": Role.RISK_MANAGER,
        "due_in_days": -20,
        "estimated_cost": 15000,
        "status": "IN_PROGRESS",
        "progress": 60,
        "risks": ["rancon"],
    },
    "journaux": {
        "title": "Journalisation des exports du dossier patient",
        "measure_type": "DEFENSE",
        "owner": Role.CONTRIBUTOR,
        "due_in_days": 45,
        "estimated_cost": None,
        "status": "IN_PROGRESS",
        "progress": 20,
        "risks": ["fuite"],
    },
    "integrite": {
        "title": "Contrôle d'intégrité des résultats d'analyses",
        "measure_type": "PROTECTION",
        "owner": Role.CONTRIBUTOR,
        "due_in_days": -10,
        "estimated_cost": 5000,
        "status": "TODO",
        "progress": 0,
        "risks": ["laboratoire"],
    },
    "sensibilisation": {
        "title": "Sensibilisation du personnel à l'hameçonnage",
        "measure_type": "GOVERNANCE",
        "owner": Role.RISK_MANAGER,
        "due_in_days": 120,
        "estimated_cost": 3000,
        "status": "TODO",
        "progress": 0,
        "risks": ["rancon", "fuite"],
    },
    "continuite": {
        "title": "Plan de continuité informatique",
        "measure_type": "RESILIENCE",
        "owner": Role.RISK_MANAGER,
        "due_in_days": 200,
        "estimated_cost": None,
        "status": "TODO",
        "progress": 0,
        "risks": ["rancon", "laboratoire"],
    },
    "revue_annuelle": {
        "title": "Revue annuelle manuelle des habilitations",
        "measure_type": "GOVERNANCE",
        "owner": Role.RSSI,
        "due_in_days": -90,
        "estimated_cost": None,
        "status": "ABANDONED",
        "progress": 0,
        "progress_note": "Remplacée par une revue trimestrielle outillée.",
        "risks": ["fuite"],
    },
}

# Le contributeur met lui-même à jour une mesure dont il est responsable (EF-30 CA3).
CONTRIBUTOR_UPDATE = {
    "measure": "journaux",
    "data": {"progress": 40, "progress_note": "Journalisation active sur deux services."},
}

# --------------------------------------------------------------------------- #
# Conformité                                                                  #
# --------------------------------------------------------------------------- #

ISO_ASSESSMENT = {
    "framework": "ISO27001",
    "name": "Évaluation ISO 27001 (démonstration)",
    "scope": "Système d'information clinique. Constats fictifs.",
}

# Par défaut, une mesure de l'annexe A est « conforme » avec cette justification ;
# les exceptions ci-dessous en font un échantillon varié (et réaliste) d'écarts.
ISO_DEFAULT = {
    "status": "COMPLIANT",
    "justification": "Bonne pratique retenue pour protéger les données de santé.",
}
ISO_EXCEPTIONS = {
    "A.5.24": {
        "status": "NON_COMPLIANT",
        "comment": "Aucune procédure écrite de gestion des incidents.",
        "justification": "Obligation de notification (NIS2, RGPD).",
    },
    "A.5.30": {
        "status": "NON_COMPLIANT",
        "comment": "Pas de plan de continuité informatique testé.",
        "justification": "Risque « rançongiciel via l'infogéreur ».",
        "measures": ["continuite"],
    },
    "A.8.13": {
        "status": "NON_COMPLIANT",
        "comment": "Sauvegardes accessibles depuis le réseau de production.",
        "justification": "Risque « rançongiciel via l'infogéreur ».",
        "measures": ["sauvegardes"],
    },
    "A.5.19": {
        "status": "PARTIAL",
        "comment": "Clauses de sécurité absentes de deux contrats.",
        "justification": "Dépendance forte au prestataire d'infogérance.",
    },
    "A.6.3": {
        "status": "PARTIAL",
        "comment": "Sensibilisation limitée aux nouveaux arrivants.",
        "justification": "L'hameçonnage est le premier vecteur d'attaque.",
        "measures": ["sensibilisation"],
    },
    "A.8.5": {
        "status": "COMPLIANT",
        "comment": "Authentification multifacteur pour les accès à distance.",
        "justification": "Risque « rançongiciel via l'infogéreur ».",
        "measures": ["mfa"],
    },
    "A.8.15": {
        "status": "PARTIAL",
        "comment": "Exports du dossier patient non journalisés.",
        "justification": "Risque « fuite de dossiers par un employé ».",
        "measures": ["journaux"],
    },
    "A.8.25": {
        "status": "NOT_APPLICABLE",
        "justification": "Aucun développement logiciel en interne : logiciels acquis.",
    },
    "A.8.28": {
        "status": "NOT_APPLICABLE",
        "justification": "Aucun développement logiciel en interne : logiciels acquis.",
    },
    "A.8.29": {
        "status": "NOT_APPLICABLE",
        "justification": "Aucun développement logiciel en interne : logiciels acquis.",
    },
}

# Clauses 4 à 10 (obligatoires, hors SoA) : « conformes » par défaut, sauf ces écarts
# typiques d'un système de management encore jeune.
ISO_CLAUSE_DEFAULT = {"status": "COMPLIANT"}
ISO_CLAUSE_EXCEPTIONS = {
    "6.2": {
        "status": "PARTIAL",
        "comment": "Objectifs de sécurité définis, mais sans indicateur chiffré.",
    },
    "9.2.2": {
        "status": "PARTIAL",
        "comment": "Programme d'audit interne limité à l'année en cours.",
    },
    "9.3.1": {
        "status": "NON_COMPLIANT",
        "comment": "Aucune revue de direction tenue depuis la mise en place du SMSI.",
    },
}

SOA_COMMENT = "Version initiale (démonstration, données fictives)."

# NIS2 : évaluation EN COURS (exigences restantes « non évaluées »).
NIS2_ASSESSMENT = {
    "framework": "NIS2",
    "name": "Évaluation NIS2 (démonstration)",
    "scope": "Mesures de l'article 21. Évaluation en cours.",
}
NIS2_ITEMS = {
    "21.2.a": {"status": "PARTIAL", "comment": "Analyse de risques en cours de validation."},
    "21.2.b": {"status": "NON_COMPLIANT", "comment": "Procédure d'incident à rédiger."},
    "21.2.c": {
        "status": "NON_COMPLIANT",
        "comment": "Continuité non formalisée.",
        "measures": ["sauvegardes", "continuite"],
    },
    "21.2.d": {"status": "PARTIAL", "comment": "Clauses fournisseurs incomplètes."},
    "21.2.j": {
        "status": "COMPLIANT",
        "comment": "Authentification multifacteur pour les accès sensibles.",
        "measures": ["mfa"],
    },
}

# --------------------------------------------------------------------------- #
# Audits (V2, EF-71 et EF-72)                                                 #
# --------------------------------------------------------------------------- #
# Dates relatives au jour du chargement, comme pour les mesures.

AUDIT_CAMPAIGNS = (
    {
        "name": "Audit interne ISO 27001 (démonstration)",
        "audit_type": "INTERNAL",
        "scope": "Système d'information clinique : dossier patient, sauvegardes, accès.",
        "objectives": "Vérifier la mise en œuvre des mesures de l'annexe A déclarées conformes.",
        "assessment": "iso",
        "start_in_days": -30,
        "end_in_days": -20,
        "findings": (
            {
                "finding_type": "MAJOR_NC",
                "title": "Sauvegardes accessibles depuis la production",
                "description": "Les sauvegardes du dossier patient sont montées en permanence "
                "sur le serveur de production : un rançongiciel les chiffrerait aussi.",
                "requirement": "A.8.13",
                # Suivi (EF-74) : action définie, mesure encore à réaliser.
                "follow_up": {
                    "root_cause": "Aucune politique de sauvegarde ne prévoit de copie isolée ; "
                    "le montage permanent date de la migration du serveur.",
                    "done": False,
                },
            },
            {
                "finding_type": "MINOR_NC",
                "title": "Revue des droits d'accès non tracée",
                "description": "La revue annuelle a eu lieu mais aucun compte rendu n'existe.",
                "requirement": "A.5.18",
                # Suivi (EF-74) : action réalisée, efficacité vérifiée, non-conformité close.
                "follow_up": {
                    "root_cause": "Le modèle de compte rendu n'était pas prévu par la procédure.",
                    "done": True,
                    "verification": "Compte rendu de la revue de mars consulté : complet et "
                    "signé par le RSSI.",
                },
            },
            {
                "finding_type": "OBSERVATION",
                "title": "Sensibilisation inégale selon les services",
                "description": "Les équipes de nuit n'ont pas suivi la session de 2026.",
                "requirement": "A.6.3",
            },
            {
                "finding_type": "IMPROVEMENT",
                "title": "Automatiser l'analyse des journaux d'export",
                "description": "Alerter sur les exports massifs réduirait le délai de détection.",
                "criterion": "Bonne pratique (pas d'exigence formelle).",
            },
            {
                "finding_type": "CONFORMITY",
                "title": "Authentification multifacteur effective",
                "description": "Vérifiée sur 5 comptes d'administration de l'infogéreur.",
                "requirement": "A.8.5",
            },
        ),
        "conclusion": "Le système de management est en place mais une non-conformité majeure "
        "(sauvegardes) compromet la résilience face aux rançongiciels. Action corrective "
        "attendue sous 3 mois.",
    },
    {
        "name": "Audit du prestataire d'infogérance (démonstration)",
        "audit_type": "EXTERNAL",
        "scope": "Prestations d'administration à distance : bastion, comptes, journalisation.",
        "objectives": "Vérifier le respect des clauses de sécurité du contrat.",
        "assessment": None,
        "start_in_days": 45,
        "end_in_days": 50,
        "findings": (),
        "conclusion": "",
    },
)
