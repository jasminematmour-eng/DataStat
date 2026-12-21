from django.contrib.admin import AdminSite


class StatLabAdminSite(AdminSite):
    """Site d'administration avec un tableau de bord d'usage sur la page d'accueil."""

    site_header = "StatLab · Administration"
    site_title = "Administration StatLab"
    index_title = "Tableau de bord"
    index_template = "admin/statlab_index.html"

    def index(self, request, extra_context=None):
        extra_context = dict(extra_context or {})
        # Le tableau de bord n'est calculé que pour qui peut voir l'historique.
        if request.user.has_perm("analyzer.view_analysis"):
            from .dashboard import dashboard_data

            extra_context["dash"] = dashboard_data()
        return super().index(request, extra_context)
