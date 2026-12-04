"""
Verrouillage de lignes compatible avec tous les moteurs (SQLite, PostgreSQL, Oracle).

Oracle refuse « SELECT … FOR UPDATE » combiné à une limite de lignes
(« FETCH FIRST 1 ROWS ONLY »), ce que produit `.first()`. Les services ne verrouillent
jamais qu'UNE ligne désignée par sa clé : `.get()` suffit et ne pose pas de limite
sous Oracle.
"""

from django.db.models import QuerySet


def lock_one(queryset: QuerySet):
    """Verrouille et renvoie l'unique ligne du `queryset`, ou None s'il n'y en a pas.

    Le `queryset` doit désigner au plus une ligne (filtre sur la clé primaire).
    """
    try:
        return queryset.select_for_update().get()
    except queryset.model.DoesNotExist:
        return None
