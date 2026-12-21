import base64
from pathlib import Path

import pandas as pd
from django.conf import settings
from django.test import TestCase, override_settings

from .models import Analysis, Column, Dataset
from .testutils import TempDatasetsMixin, csv_upload, make_dataset, make_user

NO_SLICE = {"rows": "", "cols": "", "filter_col": "", "filter_op": "==", "filter_val": ""}


class CreateDatasetTests(TempDatasetsMixin, TestCase):
    def setUp(self):
        self.user = make_user("alice")
        self.client.force_login(self.user)

    def test_manual_input_creates_dataset_columns_and_history(self):
        r = self.client.post(
            "/datasets/new/", {"action": "manual", "values": "2 4 4 4 5 5 7 9", "name": "Mes notes"}
        )
        ds = Dataset.objects.get()
        self.assertRedirects(r, f"/datasets/{ds.pk}/")
        self.assertEqual((ds.owner, ds.name, ds.source, ds.n_rows, ds.n_cols), (self.user, "Mes notes", "manual", 8, 1))
        col = ds.columns.get()
        self.assertEqual((col.name, col.is_numeric, col.n_missing, col.n_unique), ("valeurs", True, 0, 5))
        self.assertEqual(
            list(Analysis.objects.values_list("tool", flat=True).order_by("id")),
            [Analysis.Tool.IMPORT, Analysis.Tool.STATS],
        )
        self.assertTrue((Path(settings.DATASETS_DIR) / f"{ds.file_key}.pkl").exists())

    def test_upload_csv_records_column_metadata(self):
        content = b"age,ville\n30,Rabat\n,Fes\n41,Rabat\n"
        self.client.post("/datasets/new/", {"action": "upload", "file": csv_upload(content, "gens.csv")})
        ds = Dataset.objects.get()
        self.assertEqual(ds.name, "gens")  # nom par défaut = nom du fichier
        self.assertEqual(ds.original_filename, "gens.csv")
        age, ville = ds.columns.order_by("position")
        self.assertEqual((age.is_numeric, age.n_missing, age.n_unique), (True, 1, 2))
        self.assertEqual((ville.is_numeric, ville.n_unique), (False, 2))

    def test_default_name_for_manual_input(self):
        self.client.post("/datasets/new/", {"action": "manual", "values": "1 2 3"})
        self.assertTrue(Dataset.objects.get().name.startswith("Saisie du "))

    def test_errors_create_nothing_and_are_shown(self):
        for data, expected in (
            ({"action": "manual", "values": "abc"}, "Valeur non numérique"),
            ({"action": "upload"}, "Choisissez un fichier"),
            ({"action": "upload", "file": csv_upload(b"x", "bad.exe")}, "non supporté"),
            ({"action": "wat"}, "Action inconnue"),
        ):
            with self.subTest(data=data):
                r = self.client.post("/datasets/new/", data, follow=True)
                self.assertContains(r, expected)
        self.assertFalse(Dataset.objects.exists())
        self.assertFalse(Analysis.objects.exists())

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get("/datasets/new/").status_code, 405)

    @override_settings(MAX_DATASETS_PER_USER=1)
    def test_quota_per_user(self):
        self.client.post("/datasets/new/", {"action": "manual", "values": "1 2"})
        r = self.client.post("/datasets/new/", {"action": "manual", "values": "3 4"}, follow=True)
        self.assertContains(r, "Limite atteinte")
        self.assertEqual(Dataset.objects.count(), 1)
        # le quota est par utilisateur : un autre compte peut importer
        self.client.force_login(make_user("bob"))
        self.client.post("/datasets/new/", {"action": "manual", "values": "5 6"})
        self.assertEqual(Dataset.objects.count(), 2)


class IsolationTests(TempDatasetsMixin, TestCase):
    """Un utilisateur ne voit, n'ouvre et ne supprime JAMAIS les données d'un autre."""

    def setUp(self):
        self.alice = make_user("alice")
        self.bob = make_user("bob")
        self.ds_alice = make_dataset(self.alice, "Secret d'Alice")
        Analysis.log(self.alice, self.ds_alice, Analysis.Tool.PLOT_HIST, x="a")
        self.client.force_login(self.bob)

    def test_list_shows_only_own(self):
        make_dataset(self.bob, "Jeu de Bob")
        r = self.client.get("/")
        self.assertContains(r, "Jeu de Bob")
        self.assertNotContains(r, "Secret d&#x27;Alice")
        self.assertNotContains(r, "Secret d'Alice")

    def test_other_users_dataset_is_404_for_every_action(self):
        url = f"/datasets/{self.ds_alice.pk}/"
        self.assertEqual(self.client.get(url).status_code, 404)
        for action in ("slice", "plot", "download", "clear_slice"):
            with self.subTest(action=action):
                r = self.client.post(url, {"action": action, **NO_SLICE, "kind": "hist", "x": "a"})
                self.assertEqual(r.status_code, 404)
        self.assertEqual(self.client.post(url + "delete/").status_code, 404)
        self.assertTrue(Dataset.objects.filter(pk=self.ds_alice.pk).exists())
        # aucune trace d'activité de Bob sur le jeu d'Alice
        self.assertFalse(Analysis.objects.filter(user=self.bob).exists())

    def test_history_shows_only_own(self):
        r = self.client.get("/history/")
        self.assertNotContains(r, "Secret d")
        self.assertEqual(r.context["page"].paginator.count, 0)
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get("/history/").context["page"].paginator.count, 1)

    def test_for_user_queryset(self):
        self.assertEqual(Dataset.objects.for_user(self.bob).count(), 0)
        self.assertEqual(Dataset.objects.for_user(self.alice).count(), 1)
        self.assertEqual(Analysis.objects.for_user(self.bob).count(), 0)


class DeleteTests(TempDatasetsMixin, TestCase):
    def setUp(self):
        self.user = make_user("alice")
        self.client.force_login(self.user)

    def test_delete_removes_dataset_columns_and_file_but_keeps_history(self):
        ds = make_dataset(self.user, "À supprimer")
        Analysis.log(self.user, ds, Analysis.Tool.STATS)
        path = Path(settings.DATASETS_DIR) / f"{ds.file_key}.pkl"
        self.assertTrue(path.exists())

        r = self.client.post(f"/datasets/{ds.pk}/delete/", follow=True)
        self.assertContains(r, "a été supprimé")
        self.assertFalse(Dataset.objects.exists())
        self.assertFalse(Column.objects.exists())
        self.assertFalse(path.exists())
        entry = Analysis.objects.get()
        self.assertIsNone(entry.dataset)
        self.assertEqual(entry.dataset_name, "À supprimer")
        self.assertContains(self.client.get("/history/"), "(supprimé)")

    def test_delete_needs_post(self):
        ds = make_dataset(self.user)
        self.assertEqual(self.client.get(f"/datasets/{ds.pk}/delete/").status_code, 405)
        self.assertTrue(Dataset.objects.filter(pk=ds.pk).exists())

    def test_missing_data_file_is_handled(self):
        ds = make_dataset(self.user)
        (Path(settings.DATASETS_DIR) / f"{ds.file_key}.pkl").unlink()
        r = self.client.get(f"/datasets/{ds.pk}/", follow=True)
        self.assertContains(r, "introuvables")
        self.assertRedirects(r, "/")


class WorkspaceTests(TempDatasetsMixin, TestCase):
    def setUp(self):
        self.user = make_user("alice")
        self.client.force_login(self.user)
        df = pd.DataFrame(
            {"age": [20, 30, 40, 50, 60, 70], "salaire": [1, 2, 3, 4, 5, 6.5], "ville": list("aabbcc")}
        )
        self.ds = make_dataset(self.user, "Gens", df)
        self.url = f"/datasets/{self.ds.pk}/"

    def tools(self):
        return list(Analysis.objects.order_by("id").values_list("tool", flat=True))

    def test_page_shows_stats_and_preview(self):
        r = self.client.get(self.url)
        self.assertContains(r, "Gens")
        self.assertContains(r, "Statistiques descriptives")
        self.assertEqual(r.context["stats"][0]["colonne"], "age")
        self.assertEqual(r.context["stats"][0]["moyenne"], 45.0)
        self.assertEqual(self.tools(), [])  # consulter ne journalise pas

    def test_slice_applies_logs_and_persists(self):
        r = self.client.post(
            self.url, {"action": "slice", **NO_SLICE, "rows": "0:3", "cols": "age, ville"}
        )
        self.assertContains(r, "Sélection appliquée : 3 ligne(s), 2 colonne(s)")
        self.assertEqual(self.tools(), [Analysis.Tool.SLICE, Analysis.Tool.STATS])
        entry = Analysis.objects.get(tool=Analysis.Tool.SLICE)
        self.assertEqual(entry.params["lignes"], "0:3")
        self.assertEqual(entry.dataset, self.ds)
        # la sélection survit à un rechargement
        again = self.client.get(self.url)
        self.assertEqual((again.context["sel_rows"], again.context["sel_cols"]), (3, 2))
        # ... et se réinitialise
        r = self.client.post(self.url, {"action": "clear_slice"})
        self.assertRedirects(r, self.url)
        self.assertEqual(self.client.get(self.url).context["sel_rows"], 6)

    def test_filter_selection(self):
        r = self.client.post(
            self.url, {"action": "slice", **NO_SLICE, "filter_col": "age", "filter_op": ">=", "filter_val": "50"}
        )
        self.assertEqual(r.context["sel_rows"], 3)
        self.assertEqual(Analysis.objects.get(tool=Analysis.Tool.SLICE).params["filtre"], "age >= 50")

    def test_invalid_slice_shows_error_and_logs_nothing(self):
        r = self.client.post(self.url, {"action": "slice", **NO_SLICE, "rows": "abc"})
        self.assertContains(r, "Slice invalide")
        self.assertContains(r, 'value="abc"')  # le formulaire garde la saisie
        self.assertEqual(r.context["sel_rows"], 6)  # la sélection active reste valide
        self.assertEqual(self.tools(), [])

    def test_plot_returns_png_and_logs(self):
        r = self.client.post(
            self.url, {"action": "plot", **NO_SLICE, "kind": "hist", "x": "age", "y": "", "hue": "", "bins": "4"}
        )
        self.assertContains(r, "data:image/png;base64,")
        png = base64.b64decode(r.context["plot_png"])
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        entry = Analysis.objects.get()
        self.assertEqual(entry.tool, Analysis.Tool.PLOT_HIST)
        self.assertEqual(entry.params, {"x": "age", "classes": "4"})

    def test_plot_error_logs_nothing(self):
        r = self.client.post(self.url, {"action": "plot", **NO_SLICE, "kind": "hist", "x": "", "bins": "4"})
        self.assertContains(r, "Choisissez une colonne")
        self.assertEqual(self.tools(), [])
        r = self.client.post(self.url, {"action": "plot", **NO_SLICE, "kind": "hist", "x": "age", "bins": "xx"})
        self.assertContains(r, "entier")
        self.assertEqual(self.tools(), [])

    def test_every_plot_kind_maps_to_a_tool(self):
        from .services import PLOT_KINDS

        for kind in PLOT_KINDS:
            self.assertIn(f"plot_{kind}", Analysis.Tool.values)

    def test_plot_uses_active_selection(self):
        r = self.client.post(
            self.url,
            {"action": "plot", **NO_SLICE, "rows": "0:2", "kind": "box", "x": "", "y": "age", "bins": "20"},
        )
        self.assertContains(r, "data:image/png")
        self.assertEqual(r.context["sel_rows"], 2)

    def test_download_selection_logs_export(self):
        r = self.client.post(self.url, {"action": "download", **NO_SLICE, "rows": "0:2", "cols": "age"})
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("selection_gens.csv", r["Content-Disposition"])
        self.assertEqual(r.content.decode().split(), ["age", "20", "30"])
        self.assertEqual(self.tools(), [Analysis.Tool.EXPORT])

    def test_selections_are_independent_per_dataset(self):
        other = make_dataset(self.user, "Autre")
        self.client.post(self.url, {"action": "slice", **NO_SLICE, "rows": "0:2"})
        self.assertEqual(self.client.get(f"/datasets/{other.pk}/").context["sel_rows"], 4)


class HistoryTests(TempDatasetsMixin, TestCase):
    def setUp(self):
        self.user = make_user("alice")
        self.client.force_login(self.user)
        self.ds = make_dataset(self.user)
        for i in range(30):
            Analysis.log(self.user, self.ds, Analysis.Tool.PLOT_HIST if i % 3 else Analysis.Tool.SLICE, n=i)

    def test_pagination(self):
        r = self.client.get("/history/")
        self.assertEqual(len(r.context["page"].object_list), 25)
        self.assertEqual(r.context["page"].paginator.num_pages, 2)
        self.assertEqual(len(self.client.get("/history/?page=2").context["page"].object_list), 5)

    def test_tool_filter(self):
        r = self.client.get("/history/?tool=slice")
        self.assertEqual(r.context["page"].paginator.count, 10)
        self.assertEqual(r.context["tool"], "slice")

    def test_unknown_filter_is_ignored(self):
        r = self.client.get("/history/?tool=<script>")
        self.assertEqual(r.context["page"].paginator.count, 30)
        self.assertEqual(r.context["tool"], "")

    def test_newest_first(self):
        first = self.client.get("/history/").context["page"].object_list[0]
        self.assertEqual(first.params["n"], "29")
