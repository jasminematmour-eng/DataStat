import io
import zipfile
from datetime import datetime, time, timedelta
from pathlib import Path

import pandas as pd
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .dashboard import dashboard_data
from .models import Analysis, Dataset
from .testutils import PASSWORD, TempDatasetsMixin, make_dataset, make_user

User = get_user_model()


def at_noon(days_ago):
    day = timezone.localdate() - timedelta(days=days_ago)
    return timezone.make_aware(datetime.combine(day, time(12, 0)))


def log_at(user, dataset, tool, days_ago):
    entry = Analysis.log(user, dataset, tool)
    Analysis.objects.filter(pk=entry.pk).update(created_at=at_noon(days_ago))
    return entry


class AdminBase(TempDatasetsMixin, TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("root", "root@example.com", PASSWORD)
        self.alice = make_user("alice")
        self.bob = make_user("bob")
        self.ds_a = make_dataset(self.alice, "Jeu d'Alice")
        self.ds_b = make_dataset(self.bob, "Jeu de Bob", pd.DataFrame({"mesure_zeta": [1.5, 2.5]}), Dataset.Source.MANUAL)
        self.client.force_login(self.admin)


class AccessTests(AdminBase):
    def test_regular_user_cannot_enter_admin(self):
        self.client.force_login(self.alice)
        r = self.client.get("/admin/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/admin/login/", r["Location"])
        self.assertEqual(self.client.get("/admin/analyzer/dataset/").status_code, 302)

    def test_admin_link_only_for_staff(self):
        self.assertContains(self.client.get("/"), reverse("admin:index"))
        self.client.force_login(self.alice)
        self.assertNotContains(self.client.get("/"), reverse("admin:index"))

    def test_all_changelists_load(self):
        for name in ("analyzer_dataset", "analyzer_analysis", "auth_user", "auth_group"):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(f"admin:{name}_changelist")).status_code, 200)


class DatasetAdminTests(AdminBase):
    url = "/admin/analyzer/dataset/"

    def test_list_display_columns(self):
        r = self.client.get(self.url)
        self.assertContains(r, "Jeu d&#x27;Alice")
        self.assertContains(r, "Jeu de Bob")
        self.assertContains(r, "alice")
        self.assertContains(r, "Saisie manuelle")

    def test_search_by_name_owner_and_column(self):
        self.assertEqual(self.client.get(self.url, {"q": "Alice"}).context["cl"].result_count, 1)
        self.assertEqual(self.client.get(self.url, {"q": "bob"}).context["cl"].result_count, 1)
        # recherche dans les noms de colonnes : "zeta" n'existe que chez Bob
        r = self.client.get(self.url, {"q": "zeta"})
        self.assertEqual([d.name for d in r.context["cl"].result_list], ["Jeu de Bob"])

    def test_search_on_columns_does_not_inflate_analysis_count(self):
        for _ in range(2):
            Analysis.log(self.alice, self.ds_a, Analysis.Tool.STATS)
        # "a", "b", "t" : 3 colonnes ; une recherche "a" les joint ; le compte doit rester 2
        r = self.client.get(self.url, {"q": "a"})
        alice_row = next(d for d in r.context["cl"].result_list if d.pk == self.ds_a.pk)
        self.assertEqual(alice_row._n_analyses, 2)

    def test_filters(self):
        r = self.client.get(self.url, {"source__exact": "manual"})
        self.assertEqual([d.name for d in r.context["cl"].result_list], ["Jeu de Bob"])
        r = self.client.get(self.url, {"owner__id__exact": self.alice.pk})
        self.assertEqual([d.name for d in r.context["cl"].result_list], ["Jeu d'Alice"])

    def test_change_page_has_columns_inline_and_readonly_preview(self):
        r = self.client.get(f"{self.url}{self.ds_a.pk}/change/")
        self.assertEqual(r.status_code, 200)
        for text in ("Colonnes du jeu de données", "float64", "10 premières lignes", "<td>w</td>"):
            self.assertContains(r, text)
        # lecture seule : pas de champ modifiable pour les données
        self.assertNotContains(r, 'name="n_rows"')
        self.assertNotContains(r, 'name="columns-0-name"')
        self.assertNotContains(r, "Ajouter une autre")

    def test_inline_lists_every_column_with_stats(self):
        r = self.client.get(f"{self.url}{self.ds_a.pk}/change/")
        rows = {c.name: c for c in self.ds_a.columns.all()}
        self.assertEqual(set(rows), {"a", "b", "t"})
        self.assertEqual(rows["b"].n_missing, 1)
        self.assertContains(r, "Valeurs distinctes")

    def test_preview_escapes_html(self):
        evil = pd.DataFrame({"<b>col</b>": ["<script>alert(1)</script>"]})
        ds = make_dataset(self.alice, "Evil", evil)
        r = self.client.get(f"{self.url}{ds.pk}/change/")
        self.assertNotContains(r, "<script>alert(1)</script>")
        self.assertContains(r, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(r, "<b>col</b>")

    def test_preview_when_file_missing(self):
        (Path(settings.DATASETS_DIR) / f"{self.ds_a.file_key}.pkl").unlink()
        r = self.client.get(f"{self.url}{self.ds_a.pk}/change/")
        self.assertContains(r, "introuvable")

    def test_name_is_editable_but_owner_is_not(self):
        url = f"{self.url}{self.ds_a.pk}/change/"
        # ce que le navigateur envoie : le nom + le formulaire (caché) des colonnes en lecture seule
        data = {
            "name": "Renommé",
            "owner": self.bob.pk,  # tentative de changer le propriétaire : doit être ignorée
            "_save": "1",
            "columns-TOTAL_FORMS": "3",
            "columns-INITIAL_FORMS": "3",
            "columns-MIN_NUM_FORMS": "0",
            "columns-MAX_NUM_FORMS": "0",
        }
        for i, col in enumerate(self.ds_a.columns.order_by("position")):
            data[f"columns-{i}-id"] = col.pk
            data[f"columns-{i}-dataset"] = self.ds_a.pk
            data[f"columns-{i}-name"] = "piraté"  # idem : les colonnes sont en lecture seule
        r = self.client.post(url, data)
        self.assertEqual(r.status_code, 302)
        self.ds_a.refresh_from_db()
        self.assertEqual(self.ds_a.name, "Renommé")
        self.assertEqual(self.ds_a.owner, self.alice)
        self.assertEqual(set(self.ds_a.columns.values_list("name", flat=True)), {"a", "b", "t"})

    def test_cannot_add_dataset_from_admin(self):
        self.assertEqual(self.client.get(self.url + "add/").status_code, 403)

    def test_delete_selected_removes_files(self):
        path = Path(settings.DATASETS_DIR) / f"{self.ds_a.file_key}.pkl"
        self.assertTrue(path.exists())
        r = self.client.post(
            self.url, {"action": "delete_selected", "_selected_action": [self.ds_a.pk], "post": "yes"}
        )
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Dataset.objects.filter(pk=self.ds_a.pk).exists())
        self.assertFalse(path.exists())
        self.assertTrue(Dataset.objects.filter(pk=self.ds_b.pk).exists())


class ExportActionTests(AdminBase):
    def post(self, action, objs, model="dataset"):
        return self.client.post(
            f"/admin/analyzer/{model}/",
            {"action": action, "_selected_action": [o.pk for o in objs]},
        )

    def test_export_list_csv(self):
        r = self.post("export_list_csv", [self.ds_a, self.ds_b])
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("jeux_de_donnees.csv", r["Content-Disposition"])
        text = r.content.decode("utf-8")
        self.assertTrue(text.startswith("\ufeff"))  # BOM pour Excel
        lines = text.lstrip("\ufeff").splitlines()
        self.assertEqual(lines[0].split(";")[:3], ["id", "nom", "propriétaire"])
        self.assertEqual(len(lines), 3)
        self.assertIn("Jeu d'Alice;alice", text)

    def test_export_only_the_selection(self):
        text = self.post("export_list_csv", [self.ds_b]).content.decode()
        self.assertIn("Jeu de Bob", text)
        self.assertNotIn("Alice", text)

    def test_csv_formula_injection_is_neutralised(self):
        make_dataset(self.alice, "=HYPERLINK(\"http://evil\")")
        ds = Dataset.objects.get(name__startswith="=")
        text = self.post("export_list_csv", [ds]).content.decode()
        self.assertIn("'=HYPERLINK", text)
        self.assertNotIn(";=HYPERLINK", text)

    def test_export_single_dataset_data_is_excel_friendly(self):
        r = self.post("export_data_csv", [self.ds_b])
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        self.assertEqual(r.content.decode("utf-8"), "\ufeffmesure_zeta\n1,5\n2,5\n")

    def test_export_data_neutralises_formulas_in_text_cells(self):
        df = pd.DataFrame({"t": ["=1+1", "ok", "-cmd"], "n": [-1.0, 2.0, 3.0]})
        ds = make_dataset(self.alice, "Formules", df)
        text = self.post("export_data_csv", [ds]).content.decode()
        self.assertIn("'=1+1;-1", text)  # texte protégé, nombre négatif intact
        self.assertIn("'-cmd", text)

    def test_export_several_datasets_gives_zip(self):
        r = self.post("export_data_csv", [self.ds_a, self.ds_b])
        self.assertEqual(r["Content-Type"], "application/zip")
        names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
        self.assertEqual(len(names), 2)
        self.assertTrue(all(n.endswith(".csv") for n in names))

    def test_export_data_skips_missing_files_with_warning(self):
        (Path(settings.DATASETS_DIR) / f"{self.ds_a.file_key}.pkl").unlink()
        r = self.client.post(
            "/admin/analyzer/dataset/",
            {"action": "export_data_csv", "_selected_action": [self.ds_a.pk, self.ds_b.pk]},
        )
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")  # il reste Bob
        r = self.client.post(
            "/admin/analyzer/dataset/",
            {"action": "export_data_csv", "_selected_action": [self.ds_a.pk]},
            follow=True,
        )
        self.assertContains(r, "Aucune donnée à exporter")

    def test_export_analyses(self):
        Analysis.log(self.alice, self.ds_a, Analysis.Tool.PLOT_HIST, x="a")
        entry = Analysis.objects.get()
        r = self.post("export_csv", [entry], model="analysis")
        text = r.content.decode()
        self.assertIn("Histogramme", text)
        self.assertIn("x=a", text)
        self.assertIn("alice", text)


class AnalysisAdminTests(AdminBase):
    def setUp(self):
        super().setUp()
        self.entry = Analysis.log(self.alice, self.ds_a, Analysis.Tool.STATS)

    def test_journal_is_read_only(self):
        self.assertEqual(self.client.get("/admin/analyzer/analysis/add/").status_code, 403)
        url = f"/admin/analyzer/analysis/{self.entry.pk}/change/"
        self.assertEqual(self.client.get(url).status_code, 200)  # consultation
        self.client.post(url, {"tool": "export", "dataset_name": "piraté"})
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.tool, Analysis.Tool.STATS)

    def test_filter_and_search(self):
        Analysis.log(self.bob, self.ds_b, Analysis.Tool.PLOT_BOX)
        url = "/admin/analyzer/analysis/"
        self.assertEqual(self.client.get(url, {"tool__exact": "plot_box"}).context["cl"].result_count, 1)
        self.assertEqual(self.client.get(url, {"q": "alice"}).context["cl"].result_count, 1)
        self.assertEqual(self.client.get(url).context["cl"].result_count, 2)


class UserAdminTests(AdminBase):
    def test_counters(self):
        Analysis.log(self.alice, self.ds_a, Analysis.Tool.STATS)
        Analysis.log(self.alice, self.ds_a, Analysis.Tool.SLICE)
        make_dataset(self.alice, "Second")
        r = self.client.get("/admin/auth/user/")
        alice = next(u for u in r.context["cl"].result_list if u.username == "alice")
        self.assertEqual((alice._n_datasets, alice._n_analyses), (2, 2))  # pas de produit 2×2=4


class DashboardTests(AdminBase):
    def test_empty_dashboard(self):
        Dataset.objects.all().delete()
        data = dashboard_data()
        self.assertEqual(data["analyses"]["total"], 0)
        self.assertEqual(data["top_tools"], [])
        self.assertEqual([p["n"] for p in data["per_day"]], [0] * 14)
        self.assertEqual(data["datasets"]["avg_rows"], 0)
        self.assertContains(self.client.get("/admin/"), "Aucune analyse enregistrée")

    def test_aggregations(self):
        log_at(self.alice, self.ds_a, Analysis.Tool.PLOT_HIST, 0)
        log_at(self.alice, self.ds_a, Analysis.Tool.PLOT_HIST, 0)
        log_at(self.alice, self.ds_a, Analysis.Tool.STATS, 1)
        log_at(self.bob, self.ds_b, Analysis.Tool.PLOT_HIST, 3)
        log_at(self.bob, self.ds_b, Analysis.Tool.SLICE, 13)
        log_at(self.bob, self.ds_b, Analysis.Tool.STATS, 20)  # hors fenêtre de 14 jours, mais compté au total

        d = dashboard_data()

        # --- analyses par jour : 14 jours consécutifs, aujourd'hui en dernier
        per_day = d["per_day"]
        self.assertEqual(len(per_day), 14)
        self.assertEqual(per_day[-1]["day"], timezone.localdate())
        self.assertEqual(per_day[0]["day"], timezone.localdate() - timedelta(days=13))
        counts = [p["n"] for p in per_day]
        self.assertEqual(counts[-1], 2)  # aujourd'hui
        self.assertEqual(counts[-2], 1)  # hier
        self.assertEqual(counts[-4], 1)  # il y a 3 jours
        self.assertEqual(counts[0], 1)  # il y a 13 jours
        self.assertEqual(sum(counts), 5)
        self.assertEqual(max(p["pct"] for p in per_day), 100)

        # --- outils les plus utilisés, triés décroissant
        tools = [(t["label"], t["n"]) for t in d["top_tools"]]
        self.assertEqual(
            tools, [("Histogramme", 3), ("Statistiques descriptives", 2), ("Slicing / filtre", 1)]
        )
        self.assertEqual(d["top_tools"][0]["pct"], 100)
        self.assertEqual(d["top_tools"][0]["share"], 50)  # 3 / 6

        # --- chiffres clés
        self.assertEqual(d["analyses"]["total"], 6)
        self.assertEqual(d["analyses"]["last_7d"], 4)
        self.assertEqual(d["analyses"]["active_users_7d"], 2)
        self.assertEqual(d["users"]["total"], 3)
        self.assertEqual(d["datasets"]["total"], 2)
        self.assertEqual(d["datasets"]["rows"], 6)  # 4 + 2
        self.assertEqual(d["datasets"]["avg_rows"], 3)

        # --- utilisateurs actifs
        self.assertEqual([(u["username"], u["n"]) for u in d["top_users"]], [("alice", 3), ("bob", 3)])

        # --- origine des jeux
        self.assertEqual(sorted((s["label"], s["n"]) for s in d["by_source"]), [("Fichier importé", 1), ("Saisie manuelle", 1)])

    def test_dashboard_renders_on_admin_index(self):
        log_at(self.alice, self.ds_a, Analysis.Tool.PLOT_HIST, 0)
        r = self.client.get("/admin/")
        for text in ("Statistiques d'usage", "Analyses par jour", "Outils les plus utilisés", "Utilisateurs les plus actifs", "Histogramme"):
            self.assertContains(r, text)
        # l'index standard des applications est toujours là
        self.assertContains(r, "Jeux de données")

    def test_dashboard_hidden_without_permission(self):
        staff = make_user("staff", is_staff=True)
        self.client.force_login(staff)
        r = self.client.get("/admin/")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Analyses par jour")

    def test_query_count_is_constant(self):
        """Les agrégations sont faites en SQL : le nombre de requêtes ne dépend pas du volume."""
        with self.assertNumQueries(7):
            dashboard_data()
        for i in range(30):
            log_at(self.alice, self.ds_a, Analysis.Tool.STATS, i % 14)
        with self.assertNumQueries(7):
            dashboard_data()
