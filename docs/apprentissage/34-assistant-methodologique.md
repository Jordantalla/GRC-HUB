# Assistant méthodologique : des contrôles qui conseillent sans bloquer

> Guide pédagogique de l'étape 19a. Objectif : comprendre comment GRC-HUB relit une
> étude EBIOS RM pour signaler les oublis et incohérences fréquents, sans intelligence
> artificielle, sans requête cachée et sans jamais décider à la place de l'analyste.

## 1. Ce que voit l'utilisateur

1. Menu du compte (en haut à droite) → **Assistant : contrôles — désactivés**. Un clic
   les active ; un second clic les désactive. Le choix est **personnel** : il ne change
   rien pour les collègues.
2. Sur les ateliers 1 et 2 d'une étude EBIOS RM, un panneau « Assistant » apparaît
   sous la barre de complétude :
   - **À corriger** : une erreur de méthode (exemple : gravité G4 sans impacts décrits) ;
   - **À vérifier** : probablement un oubli (exemple : bien support relié à aucune
     valeur métier) ;
   - **Conseil** : une piste de réflexion (exemple : aucune menace interne envisagée).
3. **Pourquoi ?** déplie l'explication méthodologique. **Modifier** ouvre directement
   le formulaire de l'élément concerné (seulement si votre rôle peut modifier l'étude).

L'assistant ne bloque rien : on peut ignorer un conseil et valider l'étude (règle RM-16).

## 2. Une règle = une fonction pure

Fichier `apps/assistant/checks.py`. Chaque règle reçoit le contenu de l'atelier (un
dictionnaire) et renvoie une liste de constats :

```python
def orphan_supporting_assets(content: dict) -> list[Finding]:
    return [
        Finding(Level.REVIEW, "EB1-ASSET-ORPHAN", message, explication, ...)
        for asset in content["supporting_assets"]
        if not asset.business_values.all()
    ]
```

« Pure » veut dire : pas d'écriture, pas d'accès réseau, pas de requête nouvelle. Même
entrée, même sortie. Avantages :

- **tests rapides** : `tests/test_checks.py` fabrique de faux objets (`SimpleNamespace`)
  sans base de données ;
- **ajout facile** : écrire la fonction, l'ajouter à `RULES[numéro_atelier]`, la tester.
  Aucune page à modifier.

`Finding` est une `dataclass(frozen=True)` : un petit objet immuable (niveau, code,
message, explication, élément à corriger).

## 3. Zéro requête supplémentaire

La page de l'atelier a déjà chargé ses éléments (avec `prefetch_related` pour les
relations). L'assistant relit ce contexte au lieu d'interroger la base. Un test le
vérifie : la page fait **exactement** le même nombre de requêtes avec ou sans
assistant (`test_aucune_requete_supplementaire`).

Conséquence de sécurité : l'assistant ne peut voir que ce que la page voit déjà. Il
n'ouvre aucune porte vers une autre organisation (test `test_cloisonnement`).

## 4. La bascule : un petit formulaire bien protégé

`SetAssistantView` (`apps/accounts/views.py`) n'accepte que :

- une requête **POST** (un GET renvoie 405 : un simple lien ne peut rien changer) ;
- avec le **jeton CSRF** (sinon 403 : un autre site ne peut pas agir à votre place) ;
- une valeur `0` ou `1` (sinon 400 : on refuse ce qu'on ne connaît pas) ;
- un retour `next` **interne** (`safe_next`) : impossible d'être renvoyé vers un site
  piégé (redirection ouverte).

## 5. Pourquoi pas de panneau sur les ateliers 3 à 5 (étape 19a) ?

À l'étape 19a, ils n'avaient pas encore de règles. Afficher « aucune incohérence
détectée » aurait laissé croire qu'ils avaient été contrôlés : une fausse assurance est
pire que rien. Depuis l'étape 19b, les cinq ateliers ont leurs règles et leur panneau.

## 6. Mise à jour de la base

Le réglage est une nouvelle colonne (migration `accounts/0004`). Le lanceur
`Demarrer-GRC-HUB.bat` exécute désormais `manage.py migrate` avant de démarrer.
Une migration ajoute des colonnes sans effacer de données, mais **sauvegardez la base
avant toute mise à jour** (copie du fichier `.sqlite3`, serveur arrêté).

## 7. Étape 19b : toute l'étude

- **Ateliers 3 à 5** : partie prenante en zone de danger sans mesure, cotation résiduelle
  plus défavorable, chemin d'attaque ou justification de vraisemblance trop brefs, bien
  support jamais visé, registre pas à jour, risque au-dessus du seuil sans stratégie,
  « réduire » sans mesure, risque résiduel plus fort que l'initial.
- **MEHARI** : mesures efficaces décrites en quelques mots, impact maximal sans aucune
  mesure qui limite les dégâts.
- **Traitement et SoA** : mesure en retard, responsable qui a quitté l'organisation,
  exigence exclue de la déclaration d'applicabilité alors qu'une mesure du plan s'y rattache.
- **Page « Contrôle de l'étude »** (bouton sur la fiche de l'étude) : tous les constats, du
  plus grave au moins grave, avec un lien vers l'atelier concerné.
- **Avant de valider**, le RSSI voit combien de points sont « à corriger ». Il peut valider
  quand même : l'assistant informe, il ne décide pas.

### Un module par domaine

```text
apps/assistant/
├── findings.py         le constat (niveau, message, explication, élément visé)
├── rules_ebios.py      règles des ateliers 1 à 5 (fonctions pures)
├── rules_mehari.py     règles MEHARI
├── rules_treatment.py  règles des mesures et de la SoA
└── checks.py           le moteur : lit la base, applique les règles, ajoute les liens
```

Seul `checks.py` lit la base. Les règles restent testables sans base de données.

### Le lien « Modifier » dépend des droits

`edit_url` ne construit le lien que si la personne peut modifier l'élément : étude
modifiable pour un élément d'EBIOS RM, droit de modifier le traitement pour une mesure,
droit de modifier la conformité pour une exigence. Sinon, pas de lien. C'est un confort :
la page de modification revérifie toujours les droits côté serveur.

### Une règle qui ne se déclenche jamais n'aide personne

Certaines idées de départ étaient déjà impossibles : un chemin d'attaque est obligatoire,
une mesure MEHARI efficace sans description est refusée. Plutôt qu'écrire une règle
inutile, l'assistant signale ce que la base laisse passer : un texte de quelques mots.

## 8. Étape 19c : le contexte de l'étude et le catalogue

Le niveau 2 de l'assistant **propose** des éléments adaptés à l'étude. Pour choisir,
il lui faut un **profil** : secteur, types de système, données sensibles, exposition à
Internet. Le statut NIS2, lui, est déjà connu : il est lu sur l'organisation.

### Un second interrupteur

« Assistant : suggestions » s'active depuis le menu du compte, indépendamment des
contrôles. La même vue gère les deux : elle accepte **un seul** paramètre connu
(`checks` ou `suggestions`) et refuse tout le reste (400).

### Des listes de codes en JSON, mais contrôlées

Les types de système et les données sont des **choix multiples**. Plutôt qu'une table
de plus, on stocke une liste de codes (`["CLOUD", "WEB_PORTAL"]`) dans un `JSONField`.
Le risque : y trouver n'importe quoi. Le service `clean()` ne garde que les codes
connus, retire les doublons et les range dans l'ordre des choix : deux saisies
équivalentes donnent la même liste, et l'audit ne signale que de vrais changements.

### Le catalogue est du code… donc il se teste

```python
_s("SA-WEB-PORTAL", SUPPORTING_ASSETS,
   {"name": _("Portail web et son hébergement"), ...},
   systems=[SystemType.WEB_PORTAL], internet=True)
```

Chaque suggestion dit **pour qui** elle vaut (secteurs, types de SI, données,
Internet, NIS2). `suggest()` garde celles dont **une** condition correspond et retient
les raisons (« Santé », « exposé à Internet ») : l'utilisateur saura pourquoi elle est
proposée. Les tests vérifient que chaque champ existe dans le modèle visé, que chaque
choix est valide et que chaque référence ISO/IEC 27001 ou NIS2 existe vraiment.

## 9. À retenir

- Un assistant utile **explique** (« Pourquoi ? ») et laisse **décider**.
- Des règles en fonctions pures sont simples à tester et à enrichir.
- Une fonctionnalité optionnelle doit être **invisible** quand elle est désactivée.
- Même un réglage anodin passe par POST + CSRF + validation stricte.
- Des données écrites dans le code (un catalogue) méritent des tests d'intégrité.
