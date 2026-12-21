from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone

User = get_user_model()


class OwnedQuerySet(models.QuerySet):
    """QuerySet avec filtre par propriétaire : toutes les vues utilisateur
    passent par `for_user()` pour ne jamais voir les données d'un autre."""

    def for_user(self, user):
        return self.filter(owner=user) if hasattr(self.model, "owner") else self.filter(user=user)


class Dataset(models.Model):
    class Source(models.TextChoices):
        UPLOAD = "upload", "Fichier importé"
        MANUAL = "manual", "Saisie manuelle"
        SIMULATION = "simulation", "Simulation"

    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="datasets", verbose_name="propriétaire")
    name = models.CharField("nom", max_length=120)
    source = models.CharField("origine", max_length=10, choices=Source.choices)
    original_filename = models.CharField("fichier d'origine", max_length=255, blank=True)
    # Identifiant du fichier de données sur le disque (uuid hex, écrit par le serveur).
    file_key = models.CharField(max_length=32, unique=True, editable=False)
    n_rows = models.PositiveIntegerField("lignes", default=0)
    n_cols = models.PositiveIntegerField("colonnes", default=0)
    created_at = models.DateTimeField("créé le", default=timezone.now, db_index=True)

    objects = OwnedQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "jeu de données"
        verbose_name_plural = "jeux de données"

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("analyzer:dataset", args=[self.pk])

    def load_df(self):
        """DataFrame pandas du jeu de données, ou None si le fichier a disparu."""
        from . import services

        return services.load_dataset(self.file_key, settings.DATASETS_DIR)

    @classmethod
    def create_from_df(cls, owner, df, name, source, original_filename=""):
        """Enregistre le fichier de données, le jeu et ses colonnes (atomique)."""
        import pandas as pd

        from . import services

        file_key = services.save_dataset(df, settings.DATASETS_DIR)
        try:
            with transaction.atomic():
                dataset = cls.objects.create(
                    owner=owner,
                    name=name,
                    source=source,
                    original_filename=original_filename[:255],
                    file_key=file_key,
                    n_rows=len(df),
                    n_cols=df.shape[1],
                )
                Column.objects.bulk_create(
                    Column(
                        dataset=dataset,
                        position=i,
                        name=str(col)[:255],
                        dtype=str(df[col].dtype)[:50],
                        is_numeric=bool(pd.api.types.is_numeric_dtype(df[col])),
                        n_missing=int(df[col].isna().sum()),
                        n_unique=int(df[col].nunique(dropna=True)),
                    )
                    for i, col in enumerate(df.columns)
                )
        except Exception:
            services.delete_dataset(file_key, settings.DATASETS_DIR)
            raise
        return dataset


@receiver(post_delete, sender=Dataset)
def _delete_dataset_file(sender, instance, **kwargs):
    """Supprime le fichier de données quand le jeu est supprimé (site ou admin)."""
    from . import services

    services.delete_dataset(instance.file_key, settings.DATASETS_DIR)


class Column(models.Model):
    """Description d'une colonne d'un jeu de données (affichée en inline dans l'admin)."""

    dataset = models.ForeignKey(Dataset, on_delete=models.CASCADE, related_name="columns")
    position = models.PositiveIntegerField("position")
    name = models.CharField("nom", max_length=255)
    dtype = models.CharField("type", max_length=50)
    is_numeric = models.BooleanField("numérique", default=False)
    n_missing = models.PositiveIntegerField("valeurs manquantes", default=0)
    n_unique = models.PositiveIntegerField("valeurs distinctes", default=0)

    class Meta:
        ordering = ["dataset", "position"]
        verbose_name = "colonne"
        verbose_name_plural = "colonnes"

    def __str__(self):
        return f"{self.name} ({self.dtype})"


class Analysis(models.Model):
    """Une ligne d'historique : un outil utilisé par un utilisateur."""

    class Tool(models.TextChoices):
        IMPORT = "import", "Import de données"
        STATS = "stats", "Statistiques descriptives"
        SLICE = "slice", "Slicing / filtre"
        EXPORT = "export", "Export CSV"
        LAW = "law", "Loi de probabilité"
        SIMULATION = "simulation", "Simulation d'une loi"
        PLOT_HIST = "plot_hist", "Histogramme"
        PLOT_LINE = "plot_line", "Courbe (lineplot)"
        PLOT_SCATTER = "plot_scatter", "Nuage de points"
        PLOT_BOX = "plot_box", "Boîte à moustaches"
        PLOT_BAR = "plot_bar", "Diagramme en barres"
        PLOT_COUNT = "plot_count", "Effectifs par catégorie"
        PLOT_HEATMAP = "plot_heatmap", "Heatmap de corrélation"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="analyses", verbose_name="utilisateur")
    dataset = models.ForeignKey(
        Dataset, on_delete=models.SET_NULL, null=True, blank=True, related_name="analyses", verbose_name="jeu de données"
    )
    # Copie du nom : l'historique reste lisible après suppression du jeu.
    dataset_name = models.CharField("nom du jeu", max_length=120, blank=True)
    tool = models.CharField("outil", max_length=20, choices=Tool.choices, db_index=True)
    params = models.JSONField("paramètres", default=dict, blank=True)
    created_at = models.DateTimeField("date", default=timezone.now, db_index=True)

    objects = OwnedQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "analyse"
        verbose_name_plural = "analyses (historique)"

    def __str__(self):
        return f"{self.get_tool_display()} · {self.dataset_name or '—'}"

    @classmethod
    def log(cls, user, dataset, tool, **params):
        clean = {k: str(v)[:200] for k, v in params.items() if v not in (None, "")}
        return cls.objects.create(
            user=user,
            dataset=dataset,
            dataset_name=dataset.name if dataset else "",
            tool=tool,
            params=clean,
        )

    @property
    def summary(self):
        return " · ".join(f"{k}={v}" for k, v in self.params.items())
