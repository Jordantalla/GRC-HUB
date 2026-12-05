# Recette de la V3 : ce qu'elle a appris

> Guide pédagogique court. La méthode de recette est décrite dans le
> [guide 14](14-recette-v1.md). Ce guide retient trois leçons de la recette des
> livrables, du pilotage et de la traduction ([rapport](../RECETTE_V3.md)).

## 1. « (s) » n'est pas un pluriel

Les livrables écrivaient « 2 dont 2 ouverte(s) ». En français, c'est un raccourci
toléré ; traduit, il devient « 1 costed measure(s) », qui sonne faux. Deux solutions
propres :

```python
# 1. Un vrai pluriel quand la phrase dépend d'UN nombre
ngettext(
    "%(amount)s (%(count)s mesure chiffrée)",
    "%(amount)s (%(count)s mesures chiffrées)",
    len(costs),
) % {"amount": total, "count": len(costs)}

# 2. Une forme « libellé : valeur » quand il y a PLUSIEURS nombres
_("applicables : %(applicable)s ; exclues : %(excluded)s")
```

Avec plusieurs nombres dans une même phrase, `ngettext` ne suffit plus : il ne choisit
la forme qu'à partir d'**un** nombre. La forme « libellé : valeur » évite le problème.

## 2. Une phrase coupée ne se traduit pas

L'historique des revues affichait « 4 risques (Critique : 1 ; …), 1 au-dessus du
seuil… ». Le gabarit coupait cette phrase en deux entrées du catalogue, autour de la
boucle sur les niveaux :

```
msgid "%(risques)s risque ("
msgid "), %(au_dessus_du_seuil)s au-dessus du seuil…"
```

Le traducteur reçoit des morceaux sans sens et ne peut pas changer l'ordre des mots. La
correction transforme la phrase en **liste**, une ligne complète par entrée :

```django
<li>{% blocktranslate with risques=review.snapshot.risques trimmed %}Risques : {{ risques }}{% endblocktranslate %}</li>
```

Le deux-points est **dans** l'entrée : le français écrit « Risques : 4 » (espace avant),
l'anglais « Risks: 4 ». Hors de l'entrée, l'espace française se serait imposée à
l'anglais.

## 3. Une phrase, une seule langue

Le journal d'audit est conservé en français, par décision (une preuve ne change pas de
langue). Mais sa page assemblait la description ainsi :

```python
f"Rôle : {ROLE_LABELS[...]}"  # « Rôle : » est fixe, le libellé du rôle est traduit
```

En anglais, cela donnait « Rôle : Auditor ». La correction rend toute la description dans
la langue de référence :

```python
def describe_changes(event):
    with reference_language():
        return str(_describe(event.changes or {}))
```

Leçon : quand une partie d'une phrase est volontairement non traduite, **toute** la
phrase doit l'être aussi.

## Exercices

1. Cherchez dans le catalogue (`locale/en/LC_MESSAGES/django.po`) les `msgid` qui
   commencent ou finissent par une parenthèse ou une virgule. Que révèlent-ils ?
2. Pourquoi le test `test_historique_des_six_derniers_releves` crée-t-il **sept**
   relevés, et pas six ?
3. Réécrivez « %(n)s risque(s) traité(s) » avec `ngettext`.

## Questions d'entretien

- **Pourquoi éviter « (s) » dans une application traduite ?** Chaque langue a ses
  propres règles de pluriel ; il faut donner au traducteur les formes complètes
  (`ngettext`), ou une formulation sans accord (« libellé : valeur »).
- **Qu'est-ce qu'une recette ?** La vérification, critère par critère, que le logiciel
  répond aux exigences, avec une preuve (test, contrôle, observation) pour chacun.
