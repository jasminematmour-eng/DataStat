import base64
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from . import services
from .services import DataError


class ManualInputTests(SimpleTestCase):
    def test_mixed_separators(self):
        df = services.parse_manual("12, 15.5 18; 20\n20")
        self.assertEqual(df["valeurs"].tolist(), [12, 15.5, 18, 20, 20])

    def test_french_decimal_one_per_line(self):
        df = services.parse_manual("12,5\n13,2\n14")
        self.assertEqual(df["valeurs"].tolist(), [12.5, 13.2, 14])

    def test_invalid_token(self):
        with self.assertRaises(DataError):
            services.parse_manual("1 2 abc")

    def test_empty(self):
        with self.assertRaises(DataError):
            services.parse_manual("   ")


class FileImportTests(SimpleTestCase):
    def test_csv_semicolon(self):
        f = SimpleUploadedFile("d.csv", "a;b\n1;2\n3;4\n".encode())
        df = services.load_file(f)
        self.assertEqual(list(df.columns), ["a", "b"])
        self.assertEqual(len(df), 2)

    def test_csv_latin1(self):
        f = SimpleUploadedFile("d.csv", "nom,âge\nÉlodie,30\n".encode("latin-1"))
        df = services.load_file(f)
        self.assertEqual(df.iloc[0, 0], "Élodie")

    def test_excel(self):
        import io

        buf = io.BytesIO()
        pd.DataFrame({"x": [1, 2, 3]}).to_excel(buf, index=False)
        f = SimpleUploadedFile("d.xlsx", buf.getvalue())
        self.assertEqual(services.load_file(f)["x"].tolist(), [1, 2, 3])

    def test_json(self):
        f = SimpleUploadedFile("d.json", b'[{"x":1},{"x":2}]')
        self.assertEqual(services.load_file(f)["x"].tolist(), [1, 2])

    def test_unsupported_extension(self):
        with self.assertRaises(DataError):
            services.load_file(SimpleUploadedFile("d.exe", b"x"))


class StatsTests(SimpleTestCase):
    def test_values_match_numpy(self):
        data = [2, 4, 4, 4, 5, 5, 7, 9]
        s = services.compute_stats(pd.DataFrame({"v": data}))[0]
        self.assertEqual(s["moyenne"], 5.0)
        self.assertEqual(s["mediane"], 4.5)
        self.assertEqual(s["mode"], [4.0])
        self.assertAlmostEqual(s["ecart_type_pop"], np.std(data), places=4)
        self.assertAlmostEqual(s["ecart_type"], np.std(data, ddof=1), places=4)

    def test_no_mode_when_all_distinct(self):
        s = services.compute_stats(pd.DataFrame({"v": [1, 2, 3]}))[0]
        self.assertIsNone(s["mode"])

    def test_multimodal(self):
        s = services.compute_stats(pd.DataFrame({"v": [1, 1, 2, 2, 3]}))[0]
        self.assertEqual(s["mode"], [1.0, 2.0])

    def test_non_numeric_ignored_and_nan_counted(self):
        df = pd.DataFrame({"t": ["a", "b", "c"], "v": [1.0, np.nan, 3.0]})
        stats = services.compute_stats(df)
        self.assertEqual(len(stats), 1)
        self.assertEqual(stats[0]["manquantes"], 1)
        self.assertEqual(stats[0]["n"], 2)

    def test_single_value_std_is_none(self):
        s = services.compute_stats(pd.DataFrame({"v": [5]}))[0]
        self.assertIsNone(s["ecart_type"])


class SlicingTests(SimpleTestCase):
    def setUp(self):
        self.df = pd.DataFrame(
            {"a": range(10), "b": list("abcdefghij"), "c": np.arange(10) * 2.5}
        )

    def test_row_slice(self):
        self.assertEqual(services.apply_selection(self.df, rows="2:5")["a"].tolist(), [2, 3, 4])

    def test_negative_and_step(self):
        self.assertEqual(services.apply_selection(self.df, rows="-3:")["a"].tolist(), [7, 8, 9])
        self.assertEqual(services.apply_selection(self.df, rows="::4")["a"].tolist(), [0, 4, 8])

    def test_columns_by_name_and_slice(self):
        self.assertEqual(list(services.apply_selection(self.df, cols="a, c").columns), ["a", "c"])
        self.assertEqual(list(services.apply_selection(self.df, cols="0:2").columns), ["a", "b"])

    def test_numeric_filter(self):
        out = services.apply_selection(self.df, filter_col="a", filter_op=">=", filter_val="7")
        self.assertEqual(out["a"].tolist(), [7, 8, 9])

    def test_text_filter_contains(self):
        out = services.apply_selection(self.df, filter_col="b", filter_op="contient", filter_val="C")
        self.assertEqual(out["b"].tolist(), ["c"])

    def test_filter_then_slice(self):
        out = services.apply_selection(
            self.df, rows="0:2", filter_col="a", filter_op=">", filter_val="4"
        )
        self.assertEqual(out["a"].tolist(), [5, 6])

    def test_errors(self):
        for kwargs in (
            {"rows": "abc"},
            {"rows": "::0"},
            {"cols": "zzz"},
            {"filter_col": "zzz", "filter_op": "==", "filter_val": "1"},
            {"filter_col": "a", "filter_op": "==", "filter_val": "x"},
            {"rows": "50:60"},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(DataError):
                services.apply_selection(self.df, **kwargs)

    def test_no_code_execution(self):
        with self.assertRaises(DataError):
            services.apply_selection(self.df, rows="__import__('os')")


class PlotTests(SimpleTestCase):
    def setUp(self):
        rng = np.random.default_rng(0)
        self.df = pd.DataFrame(
            {
                "x": rng.normal(size=60),
                "y": rng.normal(size=60),
                "cat": rng.choice(["A", "B", "C"], 60),
            }
        )

    def _is_png(self, b64):
        return base64.b64decode(b64)[:8] == b"\x89PNG\r\n\x1a\n"

    def test_all_kinds(self):
        cases = {
            "hist": {"x": "x"},
            "line": {"y": "y"},
            "scatter": {"x": "x", "y": "y", "hue": "cat"},
            "box": {"x": "cat", "y": "y"},
            "bar": {"x": "cat", "y": "y"},
            "count": {"x": "cat"},
            "heatmap": {},
        }
        for kind, kw in cases.items():
            with self.subTest(kind=kind):
                self.assertTrue(self._is_png(services.make_plot(self.df, kind, **kw)))

    def test_missing_column_error(self):
        with self.assertRaises(DataError):
            services.make_plot(self.df, "hist")

    def test_non_numeric_error(self):
        with self.assertRaises(DataError):
            services.make_plot(self.df, "hist", x="cat")

    def test_heatmap_needs_two_numeric(self):
        with self.assertRaises(DataError):
            services.make_plot(self.df[["x", "cat"]], "heatmap")


class StorageTests(SimpleTestCase):
    def test_roundtrip_and_traversal(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        df = pd.DataFrame({"a": [1, 2]})
        ds = services.save_dataset(df, d)
        pd.testing.assert_frame_equal(services.load_dataset(ds, d), df)
        self.assertIsNone(services.load_dataset("../../etc/passwd", d))
        services.delete_dataset(ds, d)
        self.assertIsNone(services.load_dataset(ds, d))
