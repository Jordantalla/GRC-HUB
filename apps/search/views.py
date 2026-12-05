"""
Recherche globale (étape 18c) : une seule vue, deux réponses.

- Requête htmx (palette Ctrl K) : seulement la liste des résultats.
- Requête classique (JavaScript désactivé, ou touche Entrée sans sélection) :
  une page complète avec le formulaire et les résultats.
Consultation par tous les membres ; chaque source filtre selon le rôle (search.py).
"""

from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.vary import vary_on_headers
from django.views.generic import TemplateView

from apps.organizations.access import OrganizationAccessMixin
from apps.organizations.permissions import Perm

from . import search


@method_decorator([never_cache, vary_on_headers("HX-Request")], name="dispatch")
class SearchView(OrganizationAccessMixin, TemplateView):
    required_permission = Perm.ORG_VIEW

    def get_template_names(self):
        if self.request.headers.get("HX-Request") == "true":
            return ["search/_results.html"]
        return ["search/search.html"]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        query = search.normalize(self.request.GET.get("q"))
        groups = search.search(self.membership, query)
        context.update(
            query=query,
            groups=groups,
            count=sum(len(group.results) for group in groups),
            too_short=0 < len(query) < search.MIN_LENGTH,
            per_source=search.PER_SOURCE,
        )
        return context
