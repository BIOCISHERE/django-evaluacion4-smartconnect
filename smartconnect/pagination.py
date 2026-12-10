from rest_framework.filters import OrderingFilter
from rest_framework.pagination import PageNumberPagination


class SmartConnectPagination(PageNumberPagination):
    """Paginación común: ?page=N y ?page_size=M (10 por defecto, máximo 100)."""

    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100


class StableOrderingFilter(OrderingFilter):
    """Ordenamiento con ?ordering=campo o ?ordering=-campo.

    Agrega siempre un desempate estable (por defecto el ID) para que la
    paginación no repita ni omita registros.
    """

    def get_ordering(self, request, queryset, view):
        ordering = list(super().get_ordering(request, queryset, view) or [])
        tiebreak = getattr(view, "ordering_tiebreak", ("id",))
        used = {field.lstrip("-") for field in ordering}
        for field in tiebreak:
            if field.lstrip("-") not in used:
                ordering.append(field)
        return ordering
