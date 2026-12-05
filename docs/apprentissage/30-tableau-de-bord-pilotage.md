# Un tableau de bord qui dit quoi faire

> Guide pédagogique de l'étape 18b. Objectif : comprendre comment le tableau de bord
> passe d'une page de **chiffres** à une page d'**actions**, sans créer de nouvelle
> règle métier ni de nouveau droit.

## 1. Trois questions, trois zones

Une personne qui ouvre le tableau de bord se pose trois questions, dans cet ordre :

| Question | Zone | Source des données |
|----------|------|--------------------|
| « Comment allons-nous ? » | Chiffres clés + courbe | Module Indicateurs (étape 16) |
| « Que dois-je faire maintenant ? » | À traiter | Plan, audits, revues, acceptations, conformité |
| « Qu'est-ce qui arrive bientôt ? » | Prochaines échéances (90 jours) | Mêmes sources, dates à venir |

Le détail (matrices, tableaux par statut, taux par évaluation) reste en dessous, pour
qui veut creuser.

## 2. Ne jamais calculer deux fois la même chose

Les chiffres clés **ne sont pas recalculés** par le tableau de bord : il appelle
`apps.indicators.collect.compute`, la fonction qui alimente déjà la page
« Indicateurs ». Même formule, même sens d'évolution (une baisse des retards est
« favorable »), même comparaison avec le dernier relevé mensuel.

Pourquoi ? Si deux pages calculaient « Mesures en retard » chacune à sa façon, un
jour elles afficheraient deux chiffres différents, et plus personne ne ferait
confiance à aucune des deux. C'est le principe **DRY** (*Don't Repeat Yourself*).

Le prix : quelques requêtes de plus (29 au lieu de 20). Le test
`test_requetes_en_nombre_fixe` vérifie ce qui compte vraiment : ce nombre **ne
grandit pas** avec le volume de données (aucune requête par ligne).

## 3. Des fonctions pures, faciles à tester

Le code est découpé en trois couches :

```
selectors.py   → lit la base (toujours filtré par organisation)
kpis.py        → met en forme les chiffres clés      (aucun accès à la base)
attention.py   → construit « À traiter » et l'échéancier (aucun accès à la base)
```

Une fonction **pure** reçoit des données et renvoie un résultat, sans rien lire ni
écrire ailleurs. On la teste avec de faux objets (`SimpleNamespace`), en quelques
millisecondes :

```python
result = attention.attention(ORG, today=TODAY, overdue_measures=[measure(2, ...)], ...)
assert result.items[0].status == "En retard de 21 jours"
```

## 4. Dessiner une courbe sans JavaScript

La petite courbe de tendance (*sparkline*) est un SVG dont les coordonnées sont
calculées en Python (`kpis.sparkline`). Trois pièges évités :

1. **L'axe vertical du SVG descend** : y = 0 est en haut. La valeur la plus haute doit
   donc avoir le plus petit y.
2. **La localisation des nombres** : passé tel quel au gabarit, `92.5` s'écrirait
   `92,5` en français, et le navigateur ne comprendrait plus la coordonnée. Les
   coordonnées sont donc transmises sous forme de **texte déjà formaté**.
3. **Les styles en ligne sont interdits** par la CSP : la largeur d'une barre ou la
   couleur d'une courbe passent par des attributs SVG ou des classes CSS, jamais par
   `style="…"`.

La courbe est **décorative** (`aria-hidden="true"`) : les mêmes valeurs sont écrites
en texte, masqué à l'écran mais lu par les lecteurs d'écran (« Relevés : 11/2026 : 0 ;
Aujourd'hui : 1 »).

## 5. « À traiter » : trier par urgence

Chaque élément porte un **ton** : en retard (rouge), à surveiller (orange), à
poursuivre (bleu). La liste est triée par ton, puis par date. Le ton n'est jamais
seul : il est doublé d'un texte (« En retard de 21 jours », « Ouverte »), pour les
personnes qui ne distinguent pas les couleurs (WCAG 1.4.1).

On n'affiche que 8 éléments, mais le **nombre réel** est donné (« 12 points demandent
l'attention ») : une liste tronquée ne doit pas faire croire qu'il n'y a rien d'autre.

Toute la ligne est cliquable, mais il n'y a qu'**un seul lien** par ligne : le titre,
étendu à toute la ligne par un pseudo-élément CSS (`::after`). Un lecteur d'écran
entend donc un lien clair, pas trois liens qui mènent au même endroit.

## 6. Afficher n'est pas autoriser

Le fil « Activité récente » est un extrait du journal d'audit. Il n'apparaît que
pour les rôles qui peuvent consulter ce journal (RSSI, auditeur) : la vue vérifie la
permission `audit.view` **côté serveur**, et les autres rôles ne reçoivent même pas
les données. Les connexions (`auth.*`, `mfa.*`) en sont exclues : ce sont des
informations de sécurité, pas des actions métier.

Les liens de « À traiter » mènent aux pages des objets ; ce sont **ces pages** qui
vérifient les droits et proposent les actions permises. Le tableau de bord ne donne
aucun droit nouveau.

## À retenir

1. Une page d'accueil répond à « que dois-je faire ? », pas seulement à « combien ? ».
2. Un chiffre affiché à deux endroits doit venir d'une seule fonction.
3. Les fonctions pures se testent sans base de données.
4. Un graphique décoratif a toujours son équivalent en texte.
5. Ce que la page n'affiche pas, le serveur ne l'envoie pas.
