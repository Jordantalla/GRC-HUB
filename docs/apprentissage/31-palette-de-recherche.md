# Palette de recherche (Ctrl K) : chercher sans rien révéler

> Guide pédagogique de l'étape 18c. Objectif : comprendre comment une recherche
> globale, très pratique, reste **sûre** (cloisonnement, droits, entrées hostiles) et
> **accessible** (clavier, lecteur d'écran, sans JavaScript).

## 1. Ce que fait la palette

`Ctrl K` (ou `⌘ K` sur Mac, ou le bouton « Rechercher… » du menu) ouvre une fenêtre :

- sans rien taper : la liste des pages permises (« Aller à ») ;
- en tapant : pages, études, risques (`R3`), mesures (`M8`), évaluations, campagnes et
  constats d'audit (`C1`) correspondants ;
- `↑` `↓` pour choisir, `Entrée` pour ouvrir, `Échap` pour fermer.

## 2. Pourquoi chercher côté serveur

On aurait pu envoyer à la page la liste de tous les objets et filtrer en JavaScript.
C'est rapide, mais :

- la page contiendrait **toutes** les données, même celles qu'on n'affiche pas ;
- les droits devraient être recalculés dans le navigateur, où l'utilisateur peut tout
  modifier.

Ici, chaque frappe (après 200 ms de pause) envoie une requête au serveur, qui renvoie
**seulement** les résultats autorisés. Le navigateur ne sait rien de plus que ce qu'il
affiche.

## 3. Trois verrous de sécurité

```python
# 1. L'organisation vient de l'URL, et l'appartenance est vérifiée
#    (OrganizationAccessMixin) : sinon 404.
# 2. Chaque source déclare la permission nécessaire pour OUVRIR ses résultats :
SOURCES = (
    (_("Risques"), Perm.STUDY_VIEW, _risks),
    ...
)
# 3. Chaque lecture filtre par organisation :
Risk.objects.filter(condition, organization=organization, ...)
```

Le texte tapé ne touche jamais le SQL directement : `name__icontains=query` est une
requête **paramétrée** (l'ORM envoie la valeur à part). Les tests envoient
`' OR 1=1 --`, `%`, `_`, `<script>` : aucun effet, et le texte réaffiché est
**échappé** par le gabarit (`&lt;script&gt;`).

Garde-fous de volume : texte limité à 100 caractères, 5 résultats par catégorie,
recherche dans les objets seulement à partir de 2 caractères.

## 4. Une adresse, deux réponses

La même vue (`apps/search/views.py`) répond :

- à **htmx** (en-tête `HX-Request: true`) : seulement la liste, insérée dans la palette ;
- à une **requête normale** : une page complète avec formulaire.

C'est l'amélioration progressive : sans JavaScript, le formulaire du menu latéral
mène à la page complète. Avec JavaScript, ce formulaire est remplacé par le bouton qui
ouvre la palette.

L'en-tête `Vary: HX-Request` dit aux caches que la réponse dépend de cet en-tête, et
`Cache-Control: no-cache, no-store` empêche de garder des résultats (données GRC) sur
le disque.

## 5. Accessibilité : le motif « combobox »

Le `<dialog>` natif, ouvert avec `showModal()`, fait déjà beaucoup : il piège le focus
dans la fenêtre, rend le reste de la page inerte et se ferme avec `Échap`.

Pour la liste, on suit le motif ARIA *combobox* :

| Élément | Rôle | Pourquoi |
|---------|------|----------|
| Champ de saisie | `role="combobox"`, `aria-controls` | Le lecteur d'écran sait qu'une liste en dépend. |
| Liste | `role="listbox"`, groupes `role="group"` | Les catégories sont annoncées. |
| Résultat | `role="option"`, `aria-selected` | L'option active est annoncée. |
| Champ | `aria-activedescendant` | Le focus **reste dans le champ** : on peut continuer à taper. |
| Zone cachée | `aria-live="polite"` | « 3 résultats » est annoncé après chaque recherche. |

## 6. Ctrl K et le navigateur

Dans la plupart des navigateurs, `Ctrl K` place le curseur dans la barre de recherche.
`event.preventDefault()` l'en empêche, mais **seulement** sur nos pages. C'est une
convention répandue (outils de développement, messageries, gestionnaires de projets).

## À retenir

1. Chercher côté serveur : le navigateur ne reçoit que ce qu'il a le droit de voir.
2. Chaque résultat suit la même règle que la page qu'il ouvre.
3. L'ORM paramètre les requêtes ; le gabarit échappe l'affichage.
4. Une même adresse peut servir htmx et les navigateurs sans JavaScript.
5. `<dialog>` + combobox ARIA = palette utilisable au clavier et au lecteur d'écran.
