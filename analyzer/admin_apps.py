from django.contrib.admin.apps import AdminConfig


class StatLabAdminConfig(AdminConfig):
    """Remplace django.contrib.admin pour utiliser notre AdminSite
    (avec tableau de bord d'administration)."""

    default_site = "analyzer.admin_site.StatLabAdminSite"
