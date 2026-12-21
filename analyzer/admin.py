import io
import zipfile

from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.contrib.auth import admin as auth_admin  # noqa: F401 - enregistre User avant qu'on le remplace
from django.db.models import Count
from django.http import HttpResponse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.text import slugify

from .exports import csv_response, df_to_csv_text
from .models import Analysis, Column, Dataset

User = get_user_model()
MAX_DATA_EXPORT = 25  # nombre maximal de jeux exportés d'un coup (ZIP)


def _local(dt):
    return timezone.localtime(dt).strftime("%d/%m/%Y %H:%M")


# --------------------------------------------------------------------------
# Jeux de données (+ colonnes en inline)
# --------------------------------------------------------------------------
class ColumnInline(admin.TabularInline):
    """Les colonnes du jeu de données, en lecture seule, dans sa fiche."""

    model = Column
    extra = 0
    can_delete = False
    fields = ("position", "name", "dtype", "is_numeric", "n_missing", "n_unique")
    readonly_fields = fields
    verbose_name_plural = "Colonnes du jeu de données"

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm("analyzer.view_dataset")


@admin.register(Dataset)
class DatasetAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "source", "n_rows", "n_cols", "n_analyses", "created_at")
    list_select_related = ("owner",)
    list_filter = ("source", "created_at", ("owner", admin.RelatedOnlyFieldListFilter))
    search_fields = ("name", "original_filename", "owner__username", "owner__email", "columns__name")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    inlines = [ColumnInline]
    actions = ["export_list_csv", "export_data_csv"]
    readonly_fields = ("owner", "source", "original_filename", "n_rows", "n_cols", "created_at", "preview")
    fieldsets = (
        (None, {"fields": ("name", "owner", "source", "original_filename")}),
        ("Contenu", {"fields": ("n_rows", "n_cols", "created_at")}),
        ("Aperçu (lecture seule)", {"fields": ("preview",)}),
    )

    def has_add_permission(self, request):
        return False  # un jeu naît d'un import, pas d'un formulaire d'admin

    def get_queryset(self, request):
        # distinct=True : la recherche sur les colonnes ajoute une jointure
        # qui sinon multiplierait le décompte.
        return super().get_queryset(request).annotate(_n_analyses=Count("analyses", distinct=True))

    @admin.display(description="analyses", ordering="_n_analyses")
    def n_analyses(self, obj):
        return obj._n_analyses

    @admin.display(description="10 premières lignes")
    def preview(self, obj):
        if obj is None or not obj.pk:
            return "—"
        df = obj.load_df()
        if df is None:
            return "Fichier de données introuvable sur le serveur."
        # to_html échappe par défaut (escape=True) les valeurs ET les en-têtes :
        # un fichier malveillant ne peut pas injecter de HTML/JS dans l'admin.
        table = df.head(10).to_html(border=0, na_rep="", max_cols=20, show_dimensions=False)
        return format_html(
            '<div style="overflow:auto;max-width:100%">{}</div>'
            '<p class="help">{} ligne(s) affichée(s) sur {}. Lecture seule.</p>',
            mark_safe(table),
            min(10, len(df)),
            len(df),
        )

    @admin.action(description="Exporter la sélection en CSV (liste des jeux)")
    def export_list_csv(self, request, queryset):
        header = ["id", "nom", "propriétaire", "origine", "fichier d'origine", "lignes", "colonnes", "créé le"]
        rows = (
            (d.pk, d.name, d.owner.username, d.get_source_display(), d.original_filename, d.n_rows, d.n_cols, _local(d.created_at))
            for d in queryset.select_related("owner")
        )
        return csv_response("jeux_de_donnees.csv", header, rows)

    @admin.action(description="Exporter les données des jeux sélectionnés (CSV, ou ZIP si plusieurs)")
    def export_data_csv(self, request, queryset):
        datasets = list(queryset.select_related("owner")[: MAX_DATA_EXPORT + 1])
        if len(datasets) > MAX_DATA_EXPORT:
            self.message_user(
                request,
                f"Sélectionnez au maximum {MAX_DATA_EXPORT} jeux de données à la fois.",
                level=messages.ERROR,
            )
            return None

        files = []
        for dataset in datasets:
            df = dataset.load_df()
            if df is None:
                self.message_user(
                    request, f"Données introuvables pour « {dataset.name} » : ignoré.", level=messages.WARNING
                )
                continue
            files.append((f"{dataset.pk}_{slugify(dataset.name) or 'jeu'}.csv", df_to_csv_text(df)))

        if not files:
            self.message_user(request, "Aucune donnée à exporter.", level=messages.ERROR)
            return None

        if len(files) == 1:
            name, text = files[0]
            response = HttpResponse(text, content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = f'attachment; filename="{name}"'
            return response

        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, text in files:
                archive.writestr(name, text.encode("utf-8"))
        response = HttpResponse(buffer.getvalue(), content_type="application/zip")
        response["Content-Disposition"] = 'attachment; filename="jeux_de_donnees.zip"'
        return response


# --------------------------------------------------------------------------
# Historique des analyses (journal en lecture seule)
# --------------------------------------------------------------------------
@admin.register(Analysis)
class AnalysisAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "dataset_name", "tool", "details")
    list_select_related = ("user",)
    list_filter = ("tool", "created_at", ("user", admin.RelatedOnlyFieldListFilter))
    search_fields = ("dataset_name", "user__username", "user__email")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    actions = ["export_csv"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False  # journal : consultable, jamais modifiable

    @admin.display(description="détails")
    def details(self, obj):
        return obj.summary

    @admin.action(description="Exporter la sélection en CSV")
    def export_csv(self, request, queryset):
        header = ["date", "utilisateur", "jeu de données", "outil", "détails"]
        rows = (
            (_local(a.created_at), a.user.username, a.dataset_name, a.get_tool_display(), a.summary)
            for a in queryset.select_related("user")
        )
        return csv_response("historique.csv", header, rows)


# --------------------------------------------------------------------------
# Utilisateurs : l'admin standard + compteurs d'activité
# --------------------------------------------------------------------------
admin.site.unregister(User)


@admin.register(User)
class StatLabUserAdmin(auth_admin.UserAdmin):
    list_display = auth_admin.UserAdmin.list_display + ("date_joined", "n_datasets", "n_analyses")
    list_filter = auth_admin.UserAdmin.list_filter + ("date_joined",)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            _n_datasets=Count("datasets", distinct=True),
            _n_analyses=Count("analyses", distinct=True),
        )

    @admin.display(description="jeux", ordering="_n_datasets")
    def n_datasets(self, obj):
        return obj._n_datasets

    @admin.display(description="analyses", ordering="_n_analyses")
    def n_analyses(self, obj):
        return obj._n_analyses
