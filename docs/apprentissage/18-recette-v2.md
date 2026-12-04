# Recette de la V2 : ce qu'elle a appris

> Guide pédagogique court. La méthode de recette est décrite dans le
> [guide 14](14-recette-v1.md). Ce guide retient trois leçons de la recette du module
> d'audit.

## 1. Un code correct sans test est un risque

La recette a trouvé deux règles **bien codées mais jamais testées** : l'attribution du
rôle Auditeur par le RSSI, et la trace au journal de 8 actions sur 10. Aucun bug
aujourd'hui, mais rien ne détecterait une régression demain, par exemple si quelqu'un
supprimait par erreur un appel à `_audit(...)`.

La question à se poser n'est donc pas seulement « est-ce que ça marche ? », mais aussi
« **qu'est-ce qui m'avertirait si ça cassait ?** ».

Le test ajouté vérifie toute la séquence d'un coup :

```python
assert actions == [
    AuditAction.CAMPAIGN_CREATED,
    AuditAction.CAMPAIGN_UPDATED,
    # ...
    AuditAction.CAMPAIGN_CLOSED,
]
```

## 2. Un texte écrit pour un seul cas vieillit mal

Le message « Votre rôle de RSSI exige la double authentification » était juste à
l'étape 1, quand seul le RSSI était concerné. L'ajout de l'auditeur l'a rendu faux, sans
qu'aucun test n'échoue.

Correction : construire le message à partir de la donnée elle-même.

```python
f"Votre rôle ({membership.get_role_display()}) exige la double authentification."
```

Quand une règle s'appuie sur une liste (`ROLES_REQUIRING_MFA`), le texte qui l'explique
doit s'appuyer sur la même donnée.

## 3. Vérifier par programme plutôt qu'à la main

Pour prouver que l'auditeur ne peut rien modifier hors de l'audit, relire chaque vue à la
main serait long et peu fiable. Un court script parcourt **toutes** les routes de
l'application et signale toute vue protégée par une simple permission de consultation qui
accepterait une écriture (`POST`) :

```python
for route, view in toutes_les_routes():
    if view.required_permission in {Perm.ORG_VIEW, Perm.STUDY_VIEW}:
        assert "post" not in méthodes_acceptées(view)
```

Résultat : aucune. Ce type de vérification exhaustive est plus sûr qu'un échantillon.

## Exercice

Le rapport ([`RECETTE_V2.md`](../RECETTE_V2.md)) laisse une décision ouverte (R3) :
l'auditeur doit-il pouvoir consulter le journal d'audit ? Quels arguments pour et contre ?
Quelle ligne de `permissions.py` faudrait-il changer, et quel test échouerait alors ?
