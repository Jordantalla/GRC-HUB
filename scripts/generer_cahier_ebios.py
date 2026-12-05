r"""
Génère le cahier d'exercices EBIOS RM / GRC-HUB (PDF) avec fpdf2.

Usage, depuis la racine du projet :
    .venv\Scripts\python.exe scripts\generer_cahier_ebios.py
Le PDF est écrit dans docs/apprentissage/ (ou au chemin passé en argument).
Polices : Arial de Windows (C:/Windows/Fonts).
"""

# Fichier de contenu rédactionnel : les longues phrases restent sur une ligne (lisibilité).
# ruff: noqa: E501

import sys
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import XPos, YPos

DEFAULT_OUT = (
    Path(__file__).resolve().parent.parent
    / "docs"
    / "apprentissage"
    / "cahier-exercices-ebios-grc-hub.pdf"
)
OUT = sys.argv[1] if len(sys.argv) > 1 else str(DEFAULT_OUT)
FONTS = "C:/Windows/Fonts/"

INK = (30, 41, 59)
MUTED = (90, 100, 115)
ACCENT = (15, 98, 110)
BOXES = {
    "faire": ((15, 98, 110), (232, 244, 245), "À FAIRE"),
    "observer": ((46, 125, 50), (236, 246, 237), "À OBSERVER"),
    "methode": ((176, 106, 0), (253, 244, 228), "COMPRENDRE LA MÉTHODE"),
    "attention": ((178, 40, 40), (251, 236, 236), "ATTENTION"),
}


class Doc(FPDF):
    def header(self):
        if self.page_no() == 1:
            return
        self.set_font("A", "", 8)
        self.set_text_color(*MUTED)
        self.cell(
            0, 6, "GRC-HUB · Cahier d'exercices EBIOS Risk Manager · scénario fictif Intel QIA"
        )
        self.ln(9)

    def footer(self):
        if self.page_no() == 1:
            return
        self.set_y(-12)
        self.set_font("A", "", 8)
        self.set_text_color(*MUTED)
        self.cell(0, 6, f"Page {self.page_no()}", align="C")


pdf = Doc(format="A4")
pdf.set_margins(18, 16, 18)
pdf.set_auto_page_break(True, 18)
pdf.add_font("A", "", FONTS + "arial.ttf")
pdf.add_font("A", "B", FONTS + "arialbd.ttf")
pdf.add_font("A", "I", FONTS + "ariali.ttf")
pdf.add_font("A", "BI", FONTS + "arialbi.ttf")
W = pdf.w - pdf.l_margin - pdf.r_margin


def ensure(height):
    if pdf.get_y() + height > pdf.h - pdf.b_margin:
        pdf.add_page()


def chapter(title, subtitle=None):
    pdf.add_page()
    pdf.set_font("A", "B", 19)
    pdf.set_text_color(*ACCENT)
    pdf.multi_cell(W, 9, title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    if subtitle:
        pdf.set_font("A", "I", 10.5)
        pdf.set_text_color(*MUTED)
        pdf.multi_cell(W, 5.5, subtitle, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_draw_color(*ACCENT)
    pdf.set_line_width(0.6)
    y = pdf.get_y() + 2
    pdf.line(pdf.l_margin, y, pdf.l_margin + 30, y)
    pdf.ln(6)


def h2(text):
    ensure(22)
    pdf.ln(2)
    pdf.set_font("A", "B", 13)
    pdf.set_text_color(*INK)
    pdf.multi_cell(W, 7, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(1)


def h3(text):
    ensure(16)
    pdf.ln(1)
    pdf.set_font("A", "B", 11)
    pdf.set_text_color(*ACCENT)
    pdf.multi_cell(W, 6, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def p(text, size=10, style=""):
    pdf.set_font("A", style, size)
    pdf.set_text_color(*INK)
    pdf.multi_cell(W, 5.2, text, markdown=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(1.5)


def bullets(items, numbered=False, indent=4):
    pdf.set_font("A", "", 10)
    pdf.set_text_color(*INK)
    for i, item in enumerate(items, 1):
        mark = f"{i}." if numbered else "•"
        ensure(6)
        x = pdf.l_margin + indent
        pdf.set_x(x)
        pdf.cell(6, 5.2, mark)
        pdf.multi_cell(
            W - indent - 6, 5.2, item, markdown=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT
        )
        pdf.ln(0.6)
    pdf.ln(1.5)


def box(kind, lines, title=None):
    edge, fill, label = BOXES[kind]
    label = title or label
    inner = W - 8
    pdf.set_font("A", "", 9.6)
    height = 8
    for line in lines:
        text = ("• " + line) if len(lines) > 1 else line
        height += pdf.multi_cell(inner, 5, text, markdown=True, dry_run=True, output="HEIGHT") + 0.8
    height += 2
    ensure(height)
    x, y = pdf.l_margin, pdf.get_y()
    pdf.set_fill_color(*fill)
    pdf.rect(x, y, W, height, style="F")
    pdf.set_fill_color(*edge)
    pdf.rect(x, y, 1.4, height, style="F")
    pdf.set_xy(x + 5, y + 2)
    pdf.set_font("A", "B", 8.5)
    pdf.set_text_color(*edge)
    pdf.cell(inner, 4.5, label)
    pdf.set_xy(x + 5, y + 7.5)
    pdf.set_font("A", "", 9.6)
    pdf.set_text_color(*INK)
    for line in lines:
        text = ("• " + line) if len(lines) > 1 else line
        pdf.set_x(x + 5)
        pdf.multi_cell(inner, 5, text, markdown=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(0.8)
    pdf.set_y(y + height + 3)


def table(headers, rows, widths=None, size=8.8):
    pdf.set_font("A", "", size)
    pdf.set_text_color(*INK)
    pdf.set_draw_color(200, 206, 214)
    pdf.set_line_width(0.2)
    ensure(18)
    pdf.set_fill_color(255, 255, 255)
    with pdf.table(
        cell_fill_mode="ROWS",
        cell_fill_color=(244, 247, 249),
        col_widths=widths,
        width=W,
        text_align="LEFT",
        line_height=4.6,
        padding=1.6,
        headings_style=_head_style(),
        repeat_headings=1,
    ) as t:
        r = t.row()
        for h in headers:
            r.cell(h)
        for row in rows:
            r = t.row()
            for c in row:
                r.cell(str(c))
    pdf.ln(3)


def _head_style():
    from fpdf.fonts import FontFace

    return FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=ACCENT)


# =========================================================================== #
# Couverture                                                                  #
# =========================================================================== #
pdf.add_page()
pdf.set_fill_color(*ACCENT)
pdf.rect(0, 0, pdf.w, 95, style="F")
pdf.set_xy(18, 30)
pdf.set_font("A", "B", 11)
pdf.set_text_color(200, 230, 233)
pdf.cell(0, 6, "GRC-HUB · CAHIER D'EXERCICES")
pdf.set_xy(18, 40)
pdf.set_font("A", "B", 25)
pdf.set_text_color(255, 255, 255)
pdf.multi_cell(W, 11, "Prendre en main GRC-HUB\net apprendre EBIOS Risk Manager")
pdf.set_xy(18, 70)
pdf.set_font("A", "", 12)
pdf.set_text_color(225, 240, 242)
pdf.multi_cell(
    W,
    6,
    "Exercices pratiques complets, du cadrage à l'audit,\nsur un cas fictif : Intel QIA (santé, services essentiels)",
)
pdf.set_xy(18, 112)
pdf.set_text_color(*INK)
pdf.set_font("A", "B", 12)
pdf.cell(0, 7, "Ce que vous saurez faire à la fin", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
pdf.ln(2)
bullets(
    [
        "Expliquer les **cinq ateliers d'EBIOS Risk Manager** et leur enchaînement.",
        "Conduire une **étude de risques complète** dans GRC-HUB, des missions jusqu'au registre.",
        "Construire un **plan de traitement**, suivre les actions, **accepter** un risque résiduel.",
        "Évaluer la **conformité ISO/IEC 27001** et produire la déclaration d'applicabilité.",
        "Mener un **audit interne**, gérer une **non-conformité** jusqu'à sa clôture.",
        "**Piloter** : indicateurs, tableau de bord, journal d'audit, cloisonnement.",
    ]
)
pdf.ln(4)
box(
    "attention",
    [
        "Toutes les données de ce cahier sont **fictives** : organisation, personnes, prestataires, "
        "chiffres. Toute ressemblance serait fortuite.",
        "Les références ISO/IEC 27001 sont citées par leur **identifiant** avec un intitulé "
        "reformulé ; le texte des normes n'est pas reproduit.",
        "Durée indicative : **4 à 6 heures**, en plusieurs séances. Cochez les exercices au fur et à mesure.",
    ],
    "AVANT DE COMMENCER",
)
pdf.set_y(-30)
pdf.set_font("A", "", 9)
pdf.set_text_color(*MUTED)
pdf.cell(0, 5, "Version 1 · décembre 2026 · usage pédagogique interne")

# =========================================================================== #
# Sommaire                                                                    #
# =========================================================================== #
chapter("Sommaire")
toc = [
    ("1", "Mode d'emploi du cahier"),
    ("2", "EBIOS Risk Manager en 10 minutes"),
    ("3", "Exercice 0 — Préparer l'équipe et les comptes"),
    ("4", "Exercice 1 — Créer et cadrer l'étude"),
    ("5", "Exercice 2 — Atelier 1 : socle de sécurité"),
    ("6", "Exercice 3 — Atelier 2 : sources de risque"),
    ("7", "Exercice 4 — Atelier 3 : scénarios stratégiques"),
    ("8", "Exercice 5 — Atelier 4 : scénarios opérationnels"),
    ("9", "Exercice 6 — Atelier 5 : registre et traitement des risques"),
    ("10", "Exercice 7 — Plan de traitement et suivi des actions"),
    ("11", "Exercice 8 — Acceptation des risques et validation de l'étude"),
    ("12", "Exercice 9 — Conformité ISO/IEC 27001 et déclaration d'applicabilité"),
    ("13", "Exercice 10 — Audit interne et non-conformités"),
    ("14", "Exercice 11 — Piloter : indicateurs, tableau de bord, traçabilité"),
    ("15", "Exercice 12 — Vérifier le cloisonnement"),
    ("16", "Auto-évaluation (questions et corrigé)"),
    ("17", "Glossaire et aide-mémoire"),
]
pdf.set_font("A", "", 11)
for num, title in toc:
    pdf.set_text_color(*ACCENT)
    pdf.cell(12, 8, num)
    pdf.set_text_color(*INK)
    pdf.cell(0, 8, title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

# =========================================================================== #
# 1. Mode d'emploi                                                            #
# =========================================================================== #
chapter("1. Mode d'emploi du cahier", "Comment lire les exercices et dans quel ordre les faire.")
p(
    "Ce cahier suit **une seule histoire** du début à la fin : Intel QIA, un établissement de "
    "santé fictif, veut connaître ses risques numériques, les traiter, prouver sa conformité et "
    "vérifier par un audit que tout fonctionne. Chaque exercice s'appuie sur le précédent : "
    "**faites-les dans l'ordre**."
)
h2("Les quatre types d'encadrés")
box(
    "methode",
    [
        "La théorie d'EBIOS RM ou de la GRC, juste ce qu'il faut pour comprendre ce que vous allez saisir."
    ],
)
box(
    "faire",
    ["Les manipulations dans GRC-HUB : qui se connecte, quel menu, quelles valeurs saisir."],
)
box("observer", ["Ce que l'application doit afficher ou calculer : c'est votre point de contrôle."])
box("attention", ["Une action définitive, ou un piège fréquent."])
h2("Conseils pratiques")
bullets(
    [
        "Démarrez l'application par le raccourci **GRC-HUB** du Bureau.",
        "Utilisez **une fenêtre de navigation privée par personne** pour changer d'utilisateur sans "
        "vous déconnecter (ou plusieurs navigateurs).",
        "Les **libellés à saisir** sont proposés en exemple : vous pouvez les adapter, mais gardez "
        "les **cotations** (chiffres) pour retrouver les mêmes résultats que le cahier.",
        "Si un libellé d'écran diffère légèrement du cahier, **fiez-vous à l'écran**.",
        "Faites une **sauvegarde** (guide 32) avant de commencer : vous pourrez revenir en arrière.",
    ]
)

# =========================================================================== #
# 2. EBIOS RM en 10 minutes                                                   #
# =========================================================================== #
chapter("2. EBIOS Risk Manager en 10 minutes", "La méthode de l'ANSSI, résumée et reformulée.")
p(
    "**EBIOS Risk Manager** (EBIOS RM) est la méthode française d'appréciation et de traitement "
    "des risques numériques, publiée par l'ANSSI. Elle part de **ce qui compte pour "
    "l'organisation** (ses missions) et se demande **qui** pourrait lui nuire, **par quel chemin** "
    "et **comment concrètement**. Elle est compatible avec l'ISO/IEC 27005 et alimente un système "
    "de management ISO/IEC 27001."
)
h2("Les cinq ateliers")
table(
    ["Atelier", "Question posée", "Ce qu'on produit dans GRC-HUB"],
    [
        [
            "1 — Cadrage et socle",
            "Que protège-t-on, et quelles règles applique-t-on déjà ?",
            "Missions, valeurs métier, biens supports, événements redoutés (gravité), socle de sécurité",
        ],
        [
            "2 — Sources de risque",
            "Qui pourrait nous attaquer, et pour obtenir quoi ?",
            "Couples source de risque / objectif visé, cotés et retenus ou non",
        ],
        [
            "3 — Scénarios stratégiques",
            "Par quel chemin, via quels partenaires ?",
            "Parties prenantes (niveau de menace), scénarios stratégiques",
        ],
        [
            "4 — Scénarios opérationnels",
            "Comment, techniquement ? Est-ce vraisemblable ?",
            "Modes opératoires, biens supports visés, vraisemblance V1 à V4",
        ],
        [
            "5 — Traitement du risque",
            "Que décide-t-on ?",
            "Registre des risques, stratégie, risque résiduel, plan de traitement",
        ],
    ],
    widths=(30, 50, 70),
)
h2("Le vocabulaire indispensable")
table(
    ["Terme", "Définition simple", "Exemple Intel QIA"],
    [
        ["Mission", "La raison d'être de l'organisation", "Soigner les patients"],
        ["Valeur métier", "Processus ou information indispensable à la mission", "Dossier patient"],
        [
            "Bien support",
            "Ce sur quoi repose une valeur métier (et que l'attaquant vise)",
            "Serveur du dossier patient",
        ],
        [
            "Événement redouté",
            "L'atteinte à une valeur métier qu'on veut éviter",
            "Dossier patient indisponible plus de 4 h",
        ],
        ["Gravité (G1–G4)", "Importance des conséquences", "G4 : conséquences critiques"],
        ["Source de risque", "Qui attaque", "Groupe cybercriminel"],
        ["Objectif visé", "Ce que la source veut obtenir", "Obtenir une rançon"],
        [
            "Partie prenante",
            "Acteur de l'écosystème par lequel on peut passer",
            "Éditeur du logiciel patient",
        ],
        [
            "Vraisemblance (V1–V4)",
            "Probabilité que le scénario se réalise",
            "V3 : très vraisemblable",
        ],
        [
            "Risque",
            "Un scénario, avec sa gravité et sa vraisemblance",
            "Rançongiciel via la télémaintenance",
        ],
        [
            "Risque résiduel",
            "Le risque qui reste après les mesures",
            "G4 / V1 après sauvegardes et bastion",
        ],
    ],
    widths=(32, 62, 56),
)
h2("La chaîne logique, à retenir")
box(
    "methode",
    [
        "**Mission** → **valeurs métier** → **biens supports** : ce qu'on protège, du plus abstrait au plus concret.",
        "**Événement redouté** sur une valeur métier → donne la **gravité** du futur risque.",
        "**Source de risque + objectif visé** (retenu) + **événement redouté** + **parties prenantes** → **scénario stratégique**.",
        "**Scénarios opérationnels** d'un scénario stratégique → donnent la **vraisemblance** (la plus forte l'emporte).",
        "Gravité × vraisemblance, lues dans la **matrice** → **niveau de risque** (faible, modéré, élevé, critique).",
    ],
    "LE FIL CONDUCTEUR",
)

# =========================================================================== #
# 3. Exercice 0                                                               #
# =========================================================================== #
chapter(
    "3. Exercice 0 — Préparer l'équipe et les comptes",
    "Durée : 20 min · Qui : vous, administrateur de la plateforme",
)
box(
    "methode",
    [
        "La GRC repose sur la **séparation des rôles** : celui qui analyse n'est pas celui qui accepte "
        "le risque, et celui qui audite est indépendant de celui qui réalise.",
        "GRC-HUB applique le **moindre privilège** : chaque rôle n'a que les droits nécessaires. "
        "La double authentification est **obligatoire** pour le RSSI et l'auditeur.",
    ],
)
h2("L'équipe fictive d'Intel QIA")
table(
    ["Personne", "E-mail (fictif)", "Rôle", "Peut notamment"],
    [
        [
            "Claire Mendès",
            "claire.mendes@intelqia.test",
            "RSSI",
            "Tout : valider l'étude, accepter les risques, gérer les membres, valider la SoA",
        ],
        [
            "Julien Ferrand",
            "julien.ferrand@intelqia.test",
            "Gestionnaire de risques",
            "Mener l'étude, créer les mesures, évaluer la conformité",
        ],
        [
            "Sofia Benali",
            "sofia.benali@intelqia.test",
            "Contributeur",
            "Mettre à jour les mesures qui lui sont confiées",
        ],
        [
            "Marc Delorme",
            "marc.delorme@intelqia.test",
            "Auditeur",
            "Conduire les audits, consulter le reste, lire le journal d'audit",
        ],
        ["Emma Roussel", "emma.roussel@intelqia.test", "Lecteur", "Consulter (direction, comité)"],
    ],
    widths=(28, 46, 28, 48),
)
box(
    "faire",
    [
        "Créez les 5 comptes : /admin-plateforme/ → **Utilisateurs → Ajouter** (ou scripts\\creer-compte.bat, réponse **N** à « administrateur »).",
        "Un mot de passe **différent** par compte, rangé dans un gestionnaire de mots de passe.",
        "/admin-plateforme/ → **Organisations → Intel QIA** → tableau **Adhésions** : rattachez **Claire** avec le rôle **RSSI**.",
        "Connectez-vous en **Claire** : activez la double authentification (application d'authentification du téléphone). **Gardez les codes de récupération.**",
        "En Claire : **Administration → Membres** → ajoutez Julien, Sofia, Marc et Emma avec leur rôle.",
    ],
)
box(
    "observer",
    [
        "Chaque personne voit un **menu différent** : Emma n'a ni « Membres » ni « Journal d'audit » ; Sofia a « Mes actions ».",
        "Marc doit, lui aussi, activer la double authentification à sa première connexion.",
    ],
)

# =========================================================================== #
# 4. Exercice 1 — Créer l'étude                                               #
# =========================================================================== #
chapter(
    "4. Exercice 1 — Créer et cadrer l'étude",
    "Durée : 20 min · Qui : Julien (gestionnaire de risques)",
)
box(
    "methode",
    [
        "Une étude commence par son **périmètre** : ce qui est couvert, et ce qui ne l'est pas. "
        "Un périmètre précis vaut mieux qu'un « tout le système d'information » inexploitable.",
        "Les **échelles** (gravité G1–G4, vraisemblance V1–V4), la **matrice** et le **seuil "
        "d'acceptation** sont fixés **avant** l'analyse : on ne change pas les règles en cours de partie.",
    ],
)
box(
    "faire",
    [
        "Menu **Études de risques** → **Nouvelle étude**.",
        "Nom : **Système d'information patient 2026**.",
        "Méthode : **EBIOS Risk Manager** (elle ne pourra plus être changée).",
        "Périmètre : recopiez le texte ci-dessous.",
    ],
)
p("**Périmètre à saisir :**", 10)
pdf.set_font("A", "", 9.3)
pdf.set_fill_color(245, 247, 250)
pdf.multi_cell(
    W,
    4.8,
    "Activités couvertes : prise en charge des patients (consultations, hospitalisation de jour) "
    "et gestion des rendez-vous.\n"
    "Systèmes couverts : dossier patient informatisé et son serveur (salle informatique du siège) ; "
    "portail web de prise de rendez-vous (hébergé chez un prestataire certifié HDS) ; postes des "
    "soignants et de l'accueil ; sauvegardes du dossier patient.\n"
    "Sites : siège d'Intel QIA.\n"
    "Exclusions : comptabilité, paie, ressources humaines (étude séparée) ; équipements biomédicaux.\n"
    "Hypothèses : environ 150 utilisateurs ; données de santé soumises au RGPD et à l'hébergement HDS.",
    fill=True,
    border=0,
    new_x=XPos.LMARGIN,
    new_y=YPos.NEXT,
)
pdf.ln(3)
h2("Les échelles proposées par défaut")
table(
    ["Niveau", "Gravité", "Vraisemblance"],
    [
        ["1", "Mineure — conséquences limitées", "Peu vraisemblable"],
        ["2", "Significative — dégradation notable", "Vraisemblable"],
        ["3", "Grave — forte dégradation", "Très vraisemblable"],
        ["4", "Critique — très lourdes, voire irréversibles", "Quasi certain"],
    ],
    widths=(18, 72, 60),
)
p("**Matrice de risque par défaut** (ligne = gravité, colonne = vraisemblance) :")
table(
    ["", "V1", "V2", "V3", "V4"],
    [
        ["G4", "Modéré", "Élevé", "Critique", "Critique"],
        ["G3", "Modéré", "Modéré", "Élevé", "Critique"],
        ["G2", "Faible", "Modéré", "Modéré", "Élevé"],
        ["G1", "Faible", "Faible", "Faible", "Modéré"],
    ],
    widths=(20, 32, 32, 33, 33),
)
box(
    "faire",
    [
        "Ouvrez l'étude → **Échelles** : lisez les définitions, gardez les valeurs par défaut et le seuil d'acceptation **Modéré**.",
        "Cliquez sur **Démarrer l'étude** : le statut passe de **Brouillon** à **En cours**.",
    ],
)
box(
    "observer",
    [
        "Le seuil **Modéré** signifie : un risque **Élevé** ou **Critique** ne pourra être accepté "
        "qu'avec une justification écrite obligatoire (exercice 8).",
    ],
)

# =========================================================================== #
# 5. Atelier 1                                                                #
# =========================================================================== #
chapter("5. Exercice 2 — Atelier 1 : cadrage et socle de sécurité", "Durée : 45 min · Qui : Julien")
box(
    "methode",
    [
        "On part du **haut** (les missions) pour descendre vers le **concret** (les biens supports). "
        "Ainsi, chaque serveur protégé se rattache à une raison métier.",
        "Un **événement redouté** se formule toujours comme une atteinte à une **valeur métier**, "
        "sur un **critère** (disponibilité, intégrité, confidentialité, traçabilité), avec ses **impacts** et sa **gravité**.",
    ],
)
h3("2.1 Missions — onglet « Missions »")
table(
    ["Intitulé", "Description"],
    [
        [
            "Soigner les patients",
            "Assurer les consultations et l'hospitalisation de jour, avec continuité et qualité des soins.",
        ],
        [
            "Garantir l'accès aux soins",
            "Permettre aux patients d'obtenir un rendez-vous et d'être orientés rapidement.",
        ],
    ],
    widths=(45, 105),
)
h3("2.2 Valeurs métier")
table(
    ["Intitulé", "Nature", "Responsable", "Mission"],
    [
        [
            "Prise en charge médicale des patients",
            "Processus",
            "Direction des soins",
            "Soigner les patients",
        ],
        ["Dossier patient", "Information", "Direction des soins", "Soigner les patients"],
        ["Gestion des rendez-vous", "Processus", "Service accueil", "Garantir l'accès aux soins"],
    ],
    widths=(55, 25, 35, 35),
)
box(
    "attention",
    [
        "Pour le **responsable**, indiquez un **service**, pas le nom d'une personne : c'est un choix de minimisation des données personnelles."
    ],
)
h3("2.3 Biens supports")
table(
    ["Intitulé", "Type", "Responsable", "Valeurs métier soutenues"],
    [
        [
            "Serveur du dossier patient",
            "Matériel",
            "DSI",
            "Dossier patient ; Prise en charge médicale",
        ],
        [
            "Logiciel de dossier patient (MedSoft)",
            "Logiciel",
            "DSI",
            "Dossier patient ; Prise en charge médicale",
        ],
        [
            "Portail web de rendez-vous",
            "Prestataire ou service externe",
            "Service accueil",
            "Gestion des rendez-vous",
        ],
        ["Postes des soignants", "Matériel", "DSI", "Prise en charge médicale"],
        ["Sauvegardes du dossier patient", "Matériel", "DSI", "Dossier patient"],
    ],
    widths=(45, 35, 25, 45),
)
h3("2.4 Événements redoutés")
table(
    ["Valeur métier", "Critère", "Événement redouté", "Impacts", "Gravité"],
    [
        [
            "Dossier patient",
            "Disponibilité",
            "Dossier patient indisponible plus de 4 heures",
            "Missions et services ; Humains",
            "G4",
        ],
        [
            "Dossier patient",
            "Confidentialité",
            "Divulgation de données de santé de patients",
            "Juridiques ; Image et confiance ; Financiers",
            "G3",
        ],
        [
            "Gestion des rendez-vous",
            "Disponibilité",
            "Prise de rendez-vous en ligne impossible plus de 2 jours",
            "Missions et services ; Image et confiance",
            "G2",
        ],
    ],
    widths=(28, 23, 45, 40, 14),
)
p(
    "Description des impacts à saisir pour le premier : « Reports de soins, erreurs de prise en charge faute d'historique, risque pour la santé des patients, retour au papier. »",
    9.5,
    "I",
)
h3("2.5 Socle de sécurité")
table(
    ["Référentiel", "Type", "État d'application", "Écarts constatés"],
    [
        [
            "ISO/IEC 27001:2022",
            "Norme ou référentiel",
            "Partiellement appliqué",
            "Restauration des sauvegardes non testée ; authentification forte absente sur le portail",
        ],
        ["RGPD", "Réglementation", "Partiellement appliqué", "Registre des traitements incomplet"],
        ["Hébergement de données de santé (HDS)", "Réglementation", "Appliqué", "—"],
        ["Charte informatique interne", "Règle interne ou politique", "Appliqué", "—"],
    ],
    widths=(38, 32, 30, 50),
)
box(
    "observer",
    [
        "Le référentiel ISO/IEC 27001 peut être **rattaché à une évaluation de conformité** : vous le ferez à l'exercice 9, "
        "et le taux de conformité s'affichera alors dans l'atelier 1.",
        "Le **niveau de gravité** de chaque événement redouté réapparaîtra automatiquement dans les risques (atelier 5).",
    ],
)

# =========================================================================== #
# 6. Atelier 2                                                                #
# =========================================================================== #
chapter("6. Exercice 3 — Atelier 2 : sources de risque", "Durée : 30 min · Qui : Julien")
box(
    "methode",
    [
        "On se met **à la place de l'attaquant** : qui (source de risque) veut quoi (objectif visé) ?",
        "Chaque couple est coté sur trois critères de 1 à 4 : **motivation**, **ressources**, **activité** "
        "(fréquence de ce type d'attaque dans le secteur).",
        "On ne **retient** que les couples les plus pertinents, **avec une justification** : "
        "l'application refuse un couple retenu sans justification.",
    ],
)
table(
    ["Source de risque", "Catégorie", "Objectif visé", "Motiv.", "Ress.", "Activ.", "Retenu"],
    [
        [
            "Groupe cybercriminel spécialisé en rançongiciel",
            "Crime organisé",
            "Obtenir une rançon en paralysant les soins",
            "4",
            "3",
            "4",
            "Oui",
        ],
        [
            "Revendeur de données de santé",
            "Crime organisé",
            "Voler et revendre des dossiers patients",
            "3",
            "2",
            "3",
            "Oui",
        ],
        [
            "Ancien prestataire mécontent",
            "Vengeur",
            "Nuire à l'image de l'établissement",
            "2",
            "1",
            "1",
            "Non",
        ],
        [
            "Militant opposé à la numérisation",
            "Activiste idéologique",
            "Dénoncer publiquement la collecte de données",
            "1",
            "2",
            "1",
            "Non",
        ],
    ],
    widths=(40, 24, 40, 12, 11, 11, 12),
)
p("**Justifications à saisir :**")
bullets(
    [
        "Rançongiciel : « Secteur santé très ciblé ; forte capacité à payer présumée ; arrêt des soins = pression maximale. »",
        "Revendeur : « Les données de santé se revendent cher ; portail exposé sur Internet. »",
        "Ancien prestataire : « Accès révoqués à la fin du contrat ; motivation et moyens faibles. »",
        "Militant : « Aucun antécédent ; objectif atteignable sans attaque informatique. »",
    ]
)
box(
    "observer",
    [
        "Les couples retenus apparaissent **en tête de liste**.",
        "Essayez de cocher « retenu » **sans** justification : l'application refuse et explique pourquoi.",
    ],
)

# =========================================================================== #
# 7. Atelier 3                                                                #
# =========================================================================== #
chapter("7. Exercice 4 — Atelier 3 : scénarios stratégiques", "Durée : 45 min · Qui : Julien")
box(
    "methode",
    [
        "Les attaquants passent souvent **par un partenaire** moins protégé (prestataire, éditeur, hébergeur).",
        "Le **niveau de menace** d'une partie prenante = (**dépendance** × **pénétration**) ÷ (**maturité cyber** × **confiance**).",
        "Zones par défaut : **Danger** si ≥ 2,5 ; **Contrôle** si ≥ 1 ; **Veille** en dessous. Les seuils se règlent dans « Seuils ».",
    ],
)
h3("4.1 Parties prenantes")
table(
    ["Partie prenante", "Catégorie", "Dép.", "Pén.", "Mat.", "Conf.", "Calcul", "Zone attendue"],
    [
        [
            "MedSoft (éditeur du dossier patient, télémaintenance)",
            "Prestataire ou fournisseur",
            "4",
            "3",
            "2",
            "2",
            "12 ÷ 4 = 3,00",
            "Danger",
        ],
        [
            "InfoGest (infogérance des serveurs)",
            "Prestataire ou fournisseur",
            "3",
            "3",
            "2",
            "3",
            "9 ÷ 6 = 1,50",
            "Contrôle",
        ],
        [
            "CloudSanté (hébergeur HDS du portail)",
            "Prestataire ou fournisseur",
            "3",
            "2",
            "3",
            "3",
            "6 ÷ 9 = 0,67",
            "Veille",
        ],
        [
            "Laboratoire d'analyses partenaire",
            "Partenaire",
            "2",
            "1",
            "2",
            "3",
            "2 ÷ 6 = 0,33",
            "Veille",
        ],
    ],
    widths=(40, 26, 10, 10, 10, 10, 26, 18),
)
box(
    "faire",
    [
        "Pour **MedSoft**, renseignez aussi les **mesures sur l'écosystème** : « Télémaintenance uniquement via un bastion avec double "
        "authentification ; journalisation des sessions ; clause d'audit dans le contrat. »",
        "Cotation **résiduelle** de MedSoft : dépendance 4, pénétration 2, maturité 3, confiance 3 (les quatre ou aucune).",
    ],
)
box(
    "observer",
    [
        "La **cartographie de menace** place MedSoft en zone **Danger** (3,00), puis en **Veille** en résiduel (8 ÷ 9 = 0,89).",
        "C'est l'intérêt de l'atelier 3 : montrer qu'une mesure **contractuelle et technique** sur un prestataire réduit la menace.",
    ],
)
h3("4.2 Scénarios stratégiques")
table(
    ["Intitulé", "Couple SR / OV", "Événement redouté", "Parties prenantes"],
    [
        [
            "Rançongiciel via la télémaintenance de l'éditeur",
            "Groupe cybercriminel → rançon",
            "Dossier patient indisponible > 4 h (G4)",
            "MedSoft",
        ],
        [
            "Vol de dossiers via le portail de rendez-vous",
            "Revendeur → voler des dossiers",
            "Divulgation de données de santé (G3)",
            "CloudSanté",
        ],
        [
            "Paralysie de la prise de rendez-vous",
            "Groupe cybercriminel → rançon",
            "Rendez-vous en ligne impossible > 2 jours (G2)",
            "CloudSanté",
        ],
    ],
    widths=(45, 35, 45, 25),
)
p(
    "**Chemin d'attaque** du premier scénario : « Le groupe compromet l'éditeur MedSoft, utilise son accès de télémaintenance pour atteindre le serveur du dossier patient, détruit les sauvegardes accessibles puis chiffre les données. »",
    9.5,
)
box(
    "observer",
    [
        "La **gravité** de chaque scénario est celle de son événement redouté : vous ne la saisissez pas, elle est reprise."
    ],
)

# =========================================================================== #
# 8. Atelier 4                                                                #
# =========================================================================== #
chapter("8. Exercice 5 — Atelier 4 : scénarios opérationnels", "Durée : 30 min · Qui : Julien")
box(
    "methode",
    [
        "On descend au niveau **technique** : les étapes concrètes de l'attaque (mode opératoire) et les **biens supports** touchés.",
        "Chaque scénario opérationnel reçoit une **vraisemblance** (V1 à V4), **toujours justifiée**.",
        "Le risque prendra la **plus forte** vraisemblance de ses scénarios opérationnels.",
    ],
)
table(
    ["Scénario opérationnel", "Scénario stratégique", "Biens supports visés", "V", "Justification"],
    [
        [
            "Hameçonnage d'un technicien MedSoft puis chiffrement",
            "Rançongiciel via la télémaintenance",
            "Serveur du dossier patient ; Sauvegardes",
            "V3",
            "Télémaintenance sans double authentification ; attaques fréquentes dans le secteur",
        ],
        [
            "Exploitation d'une faille du VPN de télémaintenance",
            "Rançongiciel via la télémaintenance",
            "Serveur du dossier patient",
            "V2",
            "VPN à jour mais exposé ; exploitation demandant des compétences",
        ],
        [
            "Réutilisation de mots de passe volés sur le portail",
            "Vol de dossiers via le portail",
            "Portail web de rendez-vous",
            "V3",
            "Pas d'authentification forte ; mots de passe souvent réutilisés",
        ],
        [
            "Chiffrement de l'infrastructure de l'hébergeur",
            "Paralysie de la prise de rendez-vous",
            "Portail web de rendez-vous",
            "V2",
            "Hébergeur certifié HDS, plan de continuité contractuel",
        ],
    ],
    widths=(38, 32, 32, 9, 39),
)
p(
    "**Mode opératoire** du premier : « 1. Courriel piégé à un technicien MedSoft. 2. Vol de ses identifiants de télémaintenance. 3. Connexion au serveur du dossier patient. 4. Suppression des sauvegardes en ligne. 5. Chiffrement et demande de rançon. »",
    9.5,
)

# =========================================================================== #
# 9. Atelier 5                                                                #
# =========================================================================== #
chapter(
    "9. Exercice 6 — Atelier 5 : registre et traitement des risques",
    "Durée : 45 min · Qui : Julien",
)
box(
    "methode",
    [
        "Avec EBIOS RM, on **ne saisit pas** les risques à la main : chaque **scénario stratégique** devient un **risque** du registre.",
        "Pour chaque risque, on décide une **stratégie** : **Réduire** (mesures), **Transférer** (assurance, contrat), "
        "**Éviter** (renoncer à l'activité) ou **Accepter** (en connaissance de cause).",
        "On estime ensuite le **risque résiduel** : gravité et vraisemblance attendues une fois les mesures en place.",
    ],
)
box(
    "faire",
    [
        "Atelier 5 → **Mettre à jour le registre**. Un message indique « 3 risque(s) créé(s) ».",
        "Ouvrez le **registre** de l'étude.",
    ],
)
box(
    "observer",
    [
        "Les risques sont numérotés **R1, R2, R3** ; l'ordre peut différer du cahier : **repérez-les par leur intitulé**.",
        "Résultats attendus : gravité reprise de l'événement redouté, vraisemblance = la plus forte de ses scénarios opérationnels.",
    ],
)
table(
    ["Risque", "Gravité", "Vraisemblance", "Niveau (matrice)"],
    [
        [
            "Rançongiciel via la télémaintenance de l'éditeur",
            "G4",
            "V3 (max de V3 et V2)",
            "Critique",
        ],
        ["Vol de dossiers via le portail de rendez-vous", "G3", "V3", "Élevé"],
        ["Paralysie de la prise de rendez-vous", "G2", "V2", "Modéré"],
    ],
    widths=(70, 20, 35, 25),
)
h3("Décisions à saisir pour chaque risque")
table(
    ["Risque", "Propriétaire", "Stratégie", "Résiduel", "Justification du résiduel"],
    [
        [
            "Rançongiciel",
            "Direction des soins",
            "Réduire",
            "G4 / V1 → Modéré",
            "Sauvegardes hors ligne testées, bastion avec double authentification, détection sur les serveurs",
        ],
        [
            "Vol de dossiers",
            "Direction des systèmes d'information",
            "Réduire",
            "G3 / V1 → Modéré",
            "Double authentification sur le portail patient, détection des connexions anormales",
        ],
        ["Paralysie des rendez-vous", "Service accueil", "Accepter", "— (non évalué)", "—"],
    ],
    widths=(28, 32, 20, 28, 42),
)
p(
    "Justification de la stratégie « Accepter » (obligatoire) : « Niveau égal au seuil d'acceptation ; prise de rendez-vous par téléphone possible en mode dégradé ; hébergeur certifié avec plan de continuité. »",
    9.5,
    "I",
)
box(
    "methode",
    [
        "Pourquoi la **gravité résiduelle** du rançongiciel reste G4 ? Les mesures rendent l'attaque **moins vraisemblable**, "
        "mais si elle réussit, les conséquences restent critiques. Réduire la gravité demanderait par exemple un mode dégradé papier éprouvé.",
    ],
)

# =========================================================================== #
# 10. Plan de traitement                                                      #
# =========================================================================== #
chapter(
    "10. Exercice 7 — Plan de traitement et suivi des actions",
    "Durée : 30 min · Qui : Julien, puis Sofia",
)
box(
    "methode",
    [
        "Une mesure de sécurité a toujours un **responsable**, une **échéance** et les **risques** qu'elle couvre : c'est ce qui la rend pilotable.",
        "Quatre types : **Gouvernance** (organisation, contrats), **Protection** (empêcher), **Défense** (détecter et réagir), **Résilience** (tenir et repartir).",
    ],
)
box(
    "faire",
    [
        "En **Julien** : menu **Plan de traitement** → **Nouvelle mesure**, pour chacune des mesures ci-dessous, responsable **Sofia Benali**."
    ],
)
table(
    ["Mesure", "Type", "Échéance", "Coût estimé", "Risques couverts"],
    [
        [
            "Sauvegardes hors ligne quotidiennes et test de restauration",
            "Résilience",
            "dans 1 mois",
            "4 000 €",
            "Rançongiciel",
        ],
        [
            "Télémaintenance via un bastion avec double authentification",
            "Protection",
            "dans 2 mois",
            "6 000 €",
            "Rançongiciel",
        ],
        [
            "Double authentification sur le portail patient",
            "Protection",
            "dans 2 mois",
            "3 000 €",
            "Vol de dossiers",
        ],
        [
            "Clause de sécurité et droit d'audit dans les contrats prestataires",
            "Gouvernance",
            "date déjà passée",
            "0 €",
            "Rançongiciel",
        ],
        [
            "Détection des comportements suspects sur les serveurs",
            "Défense",
            "dans 3 mois",
            "8 000 €",
            "Rançongiciel ; Vol de dossiers",
        ],
    ],
    widths=(62, 22, 24, 18, 24),
)
box(
    "faire",
    [
        "Connectez-vous en **Sofia** → **Mes actions** : elle ne voit **que** ses mesures.",
        "Sauvegardes : statut **Terminée**, avancement 100 %, commentaire « Restauration testée avec succès le … ».",
        "Bastion : statut **En cours**, avancement 40 %.",
    ],
)
box(
    "observer",
    [
        "La mesure « Clause de sécurité » apparaît **en retard** dans le plan (filtre « En retard uniquement »).",
        "Sofia ne peut pas modifier l'intitulé ni le responsable : seulement **l'avancement** (moindre privilège).",
    ],
)

# =========================================================================== #
# 11. Acceptation + validation                                                #
# =========================================================================== #
chapter(
    "11. Exercice 8 — Acceptation des risques et validation de l'étude",
    "Durée : 20 min · Qui : Claire (RSSI)",
)
box(
    "methode",
    [
        "Accepter un risque est une **décision de direction**, tracée et datée. Elle est **définitive** et doit être **revue** périodiquement (au plus 3 ans).",
        "GRC-HUB accepte l'évaluation **résiduelle** si elle existe, sinon l'évaluation **initiale**.",
        "Au-dessus du seuil d'acceptation, un **commentaire** expliquant pourquoi est **obligatoire**.",
    ],
)
box(
    "attention",
    [
        "Une acceptation **ne peut pas être annulée** : faites seulement l'acceptation demandée ci-dessous.",
    ],
)
box(
    "faire",
    [
        "En **Claire** : menu **Acceptation des risques**. Filtrez « Au-dessus du seuil uniquement » pour voir ce qui demande votre attention.",
        "Acceptez **« Paralysie de la prise de rendez-vous »** (Modéré, égal au seuil) : date de revue dans 1 an, commentaire facultatif, cochez la confirmation.",
        "Test sans risque : ouvrez le formulaire d'un risque **au-dessus du seuil**, laissez le commentaire **vide**, cochez, validez → "
        "l'application refuse avec un message. **Abandonnez** ensuite le formulaire.",
    ],
)
box(
    "faire",
    [
        "Ouvrez l'étude → **Valider**. Le statut passe à **Validée** (Claire seule peut le faire).",
    ],
    "À FAIRE — VALIDATION (APRÈS L'EXERCICE 9)",
)
box(
    "observer",
    [
        "Une étude validée est **figée** : toute évolution passe par une **nouvelle version** (v2), la v1 reste comme preuve.",
        "Conseil : faites d'abord l'exercice 9, qui rattache l'évaluation de conformité au socle de l'atelier 1, **puis** validez.",
    ],
)

# =========================================================================== #
# 12. Conformité                                                              #
# =========================================================================== #
chapter(
    "12. Exercice 9 — Conformité ISO/IEC 27001 et déclaration d'applicabilité",
    "Durée : 45 min · Qui : Julien, puis Claire",
)
box(
    "methode",
    [
        "L'analyse de risques dit **quoi** protéger ; la conformité vérifie qu'on respecte un **référentiel** (ISO/IEC 27001, NIS2…).",
        "La **déclaration d'applicabilité** (SoA) liste, pour chaque mesure de l'annexe A, si elle s'applique, **pourquoi**, et son état. "
        "C'est un document exigé par la certification ISO/IEC 27001.",
        "GRC-HUB propose deux référentiels : **ISO/IEC 27001:2022** (clauses 4 à 10 et annexe A, 134 exigences) et **NIS2** (article 21, paragraphe 2).",
    ],
)
box(
    "faire",
    [
        "En **Julien** : menu **Conformité** → **Nouvelle évaluation**, référentiel ISO/IEC 27001:2022, nom **ISO 27001 — état initial 2026**, périmètre identique à l'étude.",
        "Évaluez au moins les exigences ci-dessous (utilisez le filtre par thème ou Ctrl K pour les retrouver).",
    ],
)
table(
    ["Identifiant", "Thème (reformulé)", "Statut", "Mesures associées / justification"],
    [
        [
            "A.5.1",
            "Politiques de sécurité",
            "Conforme",
            "Politique validée par la direction en 2026",
        ],
        [
            "A.5.20",
            "Sécurité dans les accords avec les fournisseurs",
            "Non conforme",
            "Clause de sécurité dans les contrats prestataires",
        ],
        [
            "A.8.5",
            "Authentification sécurisée",
            "Non conforme",
            "Bastion avec double authentification ; double authentification portail",
        ],
        [
            "A.8.13",
            "Sauvegarde de l'information",
            "Partiellement conforme",
            "Sauvegardes hors ligne et test de restauration",
        ],
        [
            "A.8.16",
            "Activités de surveillance",
            "Non conforme",
            "Détection des comportements suspects",
        ],
        [
            "A.8.28",
            "Codage sécurisé",
            "Non applicable",
            "SoA : « Intel QIA ne développe pas de logiciel ; développements confiés à des éditeurs. »",
        ],
    ],
    widths=(20, 45, 30, 55),
)
box(
    "faire",
    [
        "Retour à l'étude, **atelier 1 → Socle** : modifiez « ISO/IEC 27001:2022 » et rattachez l'évaluation **ISO 27001 — état initial 2026**.",
        "En **Claire** : évaluation → **Déclaration d'applicabilité** → **Valider la SoA** avec un commentaire.",
        "Puis revenez à l'exercice 8 pour **valider l'étude**.",
    ],
)
box(
    "observer",
    [
        "Le **taux de conformité** progresse à chaque exigence évaluée ; il apparaît dans l'atelier 1 et dans les indicateurs.",
        "Une exigence « Non applicable » **exige une justification** : c'est le cœur de la SoA.",
        "Bonus « services essentiels » : créez une évaluation **NIS2** et comparez les deux référentiels.",
    ],
)

# =========================================================================== #
# 13. Audit                                                                   #
# =========================================================================== #
chapter(
    "13. Exercice 10 — Audit interne et non-conformités",
    "Durée : 45 min · Qui : Marc (auditeur), puis Claire",
)
box(
    "methode",
    [
        "L'audit vérifie, **preuves à l'appui**, que ce qui est déclaré est réellement appliqué.",
        "Types de constats : **non-conformité majeure** ou **mineure**, **observation**, **piste d'amélioration**.",
        "Une non-conformité suit un cycle : **Ouverte** → **Action corrective définie** (cause + actions) → **Close** (après vérification de l'efficacité).",
    ],
)
box(
    "faire",
    [
        "En **Marc** : menu **Audits** → **Nouvelle campagne** : nom « Audit interne sauvegardes et accès 2026 », type **Audit interne**, "
        "évaluation auditée **ISO 27001 — état initial 2026**, auditeur responsable Marc, dates sur deux semaines.",
        "Objectifs : « Vérifier l'efficacité des sauvegardes et la gestion des accès des prestataires. »",
        "**Démarrez** la campagne.",
    ],
)
table(
    ["Type", "Intitulé", "Exigence"],
    [
        [
            "Non-conformité mineure",
            "Aucun test de restauration documenté avant novembre 2026",
            "A.8.13",
        ],
        [
            "Non-conformité majeure",
            "Comptes de télémaintenance partagés et sans double authentification",
            "A.8.5",
        ],
        [
            "Observation",
            "Procédure de gestion des comptes à formaliser",
            "A.5.15 (contrôle d'accès)",
        ],
        [
            "Piste d'amélioration",
            "Centraliser les journaux des serveurs",
            "A.8.15 (journalisation)",
        ],
    ],
    widths=(40, 80, 30),
)
box(
    "faire",
    [
        "Déposez une **preuve** fictive (un PDF ou un fichier texte que vous créez, par exemple « rapport-sauvegarde.txt ») rattachée au premier constat.",
        "En **Claire** : menu **Non-conformités** → la NC majeure → **action corrective** : cause « Accès de télémaintenance hérités d'un ancien contrat », "
        "actions « Mise en place du bastion ; comptes nominatifs ; revue trimestrielle ».",
        "Plus tard, quand la mesure du bastion est terminée : **clore** la NC en décrivant la vérification d'efficacité.",
        "En **Marc** : **clôturer** la campagne avec une conclusion.",
    ],
)
box(
    "attention",
    [
        "Une campagne clôturée est **figée**, ses constats aussi. Ne déposez que des preuves **nécessaires** et **fictives** ici (RGPD).",
    ],
)

# =========================================================================== #
# 14. Pilotage                                                                #
# =========================================================================== #
chapter(
    "14. Exercice 11 — Piloter : indicateurs, tableau de bord, traçabilité",
    "Durée : 20 min · Qui : Claire, puis Emma",
)
box(
    "methode",
    [
        "Piloter, c'est suivre **dans le temps** : chaque mois, on fige un **relevé** des indicateurs ; les courbes du tableau de bord en découlent.",
        "La **traçabilité** (journal d'audit) prouve qui a fait quoi et quand ; elle est protégée contre la modification.",
    ],
)
box(
    "faire",
    [
        "En **Claire** : menu **Indicateurs** → capturer le relevé du mois.",
        "**Tableau de bord** : repérez les indicateurs clés, la liste « À traiter », les prochaines échéances, l'activité récente.",
        "**Ctrl K** : tapez M4, R1, « sauvegarde », « conformité ».",
        "**Journal d'audit** : retrouvez la validation de l'étude et l'acceptation du risque.",
        "Page de l'étude → **Revues** : enregistrez une revue périodique (participants, évolutions du contexte, conclusion, prochaine revue).",
        "En **Emma** : vérifiez qu'elle consulte tout **sans pouvoir modifier**.",
    ],
)
box(
    "observer",
    [
        "« À traiter » signale la mesure **en retard** et la **non-conformité ouverte**.",
        "Ctrl K ne propose à Emma **que** les pages qu'elle a le droit d'ouvrir.",
    ],
)

# =========================================================================== #
# 15. Cloisonnement                                                           #
# =========================================================================== #
chapter(
    "15. Exercice 12 — Vérifier le cloisonnement",
    "Durée : 10 min · Qui : vous (administrateur), puis un second RSSI",
)
box(
    "methode",
    [
        "Chaque organisation est un **espace étanche** : c'est indispensable si vous menez des missions pour plusieurs clients.",
    ],
)
box(
    "faire",
    [
        "/admin-plateforme/ → créez l'organisation fictive **Clinique Test** et un compte RSSI dédié.",
        "Connectez-vous avec ce compte → Ctrl K → « sauvegarde ».",
    ],
)
box(
    "observer",
    [
        "**Aucun** élément d'Intel QIA n'apparaît. Même une adresse d'Intel QIA copiée-collée renvoie une page introuvable."
    ],
)

# =========================================================================== #
# 16. Auto-évaluation                                                         #
# =========================================================================== #
chapter("16. Auto-évaluation", "Répondez sans regarder, puis comparez au corrigé.")
qs = [
    (
        "Quelle différence entre une mission et une valeur métier ?",
        "La mission est la raison d'être (soigner les patients) ; la valeur métier est un processus ou une information indispensable pour l'accomplir (le dossier patient).",
    ),
    (
        "D'où vient la gravité d'un risque dans EBIOS RM ?",
        "De l'événement redouté visé par le scénario stratégique (atelier 1).",
    ),
    (
        "D'où vient sa vraisemblance ?",
        "Du scénario opérationnel le plus vraisemblable de ce scénario stratégique (atelier 4).",
    ),
    (
        "Pourquoi MedSoft est-il en zone Danger ?",
        "Forte dépendance et forte pénétration (accès administrateur), faible maturité et confiance : (4×3)/(2×2) = 3,00 ≥ 2,5.",
    ),
    (
        "Un risque Élevé peut-il être accepté ?",
        "Oui, mais par le RSSI et avec un commentaire obligatoire, car il dépasse le seuil Modéré.",
    ),
    (
        "Pourquoi la gravité résiduelle du rançongiciel reste-t-elle G4 ?",
        "Les mesures réduisent la probabilité, pas les conséquences d'une attaque réussie.",
    ),
    (
        "Que contient une déclaration d'applicabilité ?",
        "Pour chaque mesure de l'annexe A : applicable ou non, justification, état de mise en œuvre.",
    ),
    ("Qui peut lire le journal d'audit ?", "Le RSSI et l'auditeur."),
    (
        "Que se passe-t-il quand on modifie une étude validée ?",
        "On ne la modifie pas : on crée une nouvelle version ; l'ancienne reste comme preuve.",
    ),
    (
        "Quelles sont les quatre stratégies de traitement ?",
        "Réduire, transférer, éviter, accepter.",
    ),
]
for i, (q, _a) in enumerate(qs, 1):
    p(f"**{i}.** {q}")
    pdf.ln(5)
h2("Corrigé")
for i, (_q, a) in enumerate(qs, 1):
    p(f"**{i}.** {a}", 9.5)

# =========================================================================== #
# 17. Glossaire / aide-mémoire                                                #
# =========================================================================== #
chapter("17. Glossaire et aide-mémoire")
table(
    ["Qui fait quoi", "RSSI", "Gest. risques", "Contrib.", "Auditeur", "Lecteur"],
    [
        ["Consulter études, plan, conformité, audits", "Oui", "Oui", "Oui", "Oui", "Oui"],
        ["Mener une étude (ateliers, registre)", "Oui", "Oui", "", "", ""],
        ["Valider une étude", "Oui", "", "", "", ""],
        ["Créer et modifier les mesures", "Oui", "Oui", "", "", ""],
        ["Mettre à jour ses actions", "Oui", "Oui", "Oui", "", ""],
        ["Accepter un risque", "Oui", "", "", "", ""],
        ["Évaluer la conformité", "Oui", "Oui", "", "", ""],
        ["Valider la SoA", "Oui", "", "", "", ""],
        ["Gérer les audits (campagnes, constats, preuves)", "Oui", "", "", "Oui", ""],
        ["Lire le journal d'audit", "Oui", "", "", "Oui", ""],
        ["Gérer les membres", "Oui", "", "", "", ""],
        ["Double authentification obligatoire", "Oui", "", "", "Oui", ""],
    ],
    widths=(60, 18, 20, 18, 18, 16),
)
h2("Glossaire")
table(
    ["Terme", "Définition"],
    [
        [
            "ANSSI",
            "Agence nationale de la sécurité des systèmes d'information, autrice d'EBIOS RM.",
        ],
        ["GRC", "Gouvernance, gestion des risques et conformité."],
        ["RSSI", "Responsable de la sécurité des systèmes d'information."],
        [
            "SoA",
            "Statement of Applicability : déclaration d'applicabilité des mesures de l'annexe A.",
        ],
        [
            "HDS",
            "Hébergement de données de santé : certification exigée en France pour héberger ces données.",
        ],
        [
            "NIS2",
            "Directive européenne sur la cybersécurité des entités essentielles et importantes.",
        ],
        [
            "Bastion",
            "Point d'entrée unique et contrôlé pour les accès d'administration à distance.",
        ],
        ["Rançongiciel", "Logiciel malveillant qui chiffre les données et exige une rançon."],
        [
            "Seuil d'acceptation",
            "Niveau de risque maximal acceptable sans justification renforcée.",
        ],
        ["Non-conformité", "Écart constaté par rapport à une exigence du référentiel."],
    ],
    widths=(32, 118),
)
h2("Pour aller plus loin")
bullets(
    [
        "Guides du projet : docs/apprentissage/32 (mise en service) et 33 (première expérience).",
        "Le guide EBIOS Risk Manager publié par l'ANSSI (gratuit, sur cyber.gouv.fr).",
        "Refaites le cahier avec **votre** organisation réelle : mêmes étapes, vos propres données.",
    ]
)

pdf.set_title("Prendre en main GRC-HUB et apprendre EBIOS Risk Manager")
pdf.set_author("GRC-HUB")
pdf.output(OUT)
print("OK", pdf.page_no(), "pages")
