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

## 5. Pourquoi pas de panneau sur les ateliers 3 à 5 ?

Ils n'ont pas encore de règles (étape 19b). Afficher « aucune incohérence détectée »
laisserait croire qu'ils ont été contrôlés : une fausse assurance est pire que rien.

## 6. Mise à jour de la base

Le réglage est une nouvelle colonne (migration `accounts/0004`). Le lanceur
`Demarrer-GRC-HUB.bat` exécute désormais `manage.py migrate` avant de démarrer.
Une migration ajoute des colonnes sans effacer de données, mais **sauvegardez la base
avant toute mise à jour** (copie du fichier `.sqlite3`, serveur arrêté).

## 7. À retenir

- Un assistant utile **explique** (« Pourquoi ? ») et laisse **décider**.
- Des règles en fonctions pures sont simples à tester et à enrichir.
- Une fonctionnalité optionnelle doit être **invisible** quand elle est désactivée.
- Même un réglage anodin passe par POST + CSRF + validation stricte.
