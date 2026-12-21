import math

import numpy as np
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from . import distributions as d
from .models import Analysis, Dataset
from .services import DataError
from .testutils import TempDatasetsMixin, make_user


def params(key, **over):
    data = {p.name: p.default for p in d.LAWS[key].params}
    data.update(over)
    return d.parse_params(key, data)


class CalculTests(SimpleTestCase):
    def test_valeurs_de_reference(self):
        cases = [
            ("bernoulli", {"p": "0,3"}, "eq", 1, None, 0.3),
            ("binomiale", {}, "eq", 5, None, 252 / 1024),
            ("binomiale", {}, "le", 2, None, 56 / 1024),
            ("uniforme_discrete", {}, "between", 2, 4, 0.5),
            ("poisson", {}, "eq", 0, None, math.exp(-3)),
            ("poisson", {}, "gt", 0, None, 1 - math.exp(-3)),
            ("uniforme_continue", {"b": "10"}, "between", 2, 5, 0.3),
            ("normale", {}, "le", 0, None, 0.5),
            ("normale", {}, "between", -1.96, 1.96, 0.9500042097),
        ]
        for key, over, event, x, x2, expected in cases:
            with self.subTest(key=key, event=event):
                self.assertAlmostEqual(d.probability(key, params(key, **over), event, x, x2), expected, places=8)

    def test_strict_et_large(self):
        v = params("binomiale")
        self.assertAlmostEqual(d.probability("binomiale", v, "lt", 3), d.probability("binomiale", v, "le", 2))
        self.assertAlmostEqual(d.probability("binomiale", v, "ge", 3), d.probability("binomiale", v, "gt", 2))
        self.assertEqual(d.probability("binomiale", v, "eq", 2.5), 0)
        self.assertEqual(d.probability("normale", params("normale"), "eq", 0), 0)

    def test_queue_de_la_normale(self):
        p = d.probability("normale", params("normale"), "gt", 10)
        self.assertGreater(p, 0)
        self.assertLess(p, 1e-20)

    def test_tables_somment_a_un_et_moments_coherents(self):
        for key, law in d.LAWS.items():
            if not law.discrete:
                continue
            with self.subTest(key=key):
                v = params(key)
                k, p = d.pmf_table(key, v)
                m = d.moments(key, v)
                self.assertAlmostEqual(p.sum(), 1)
                self.assertAlmostEqual((k * p).sum(), m["esperance"])
                self.assertAlmostEqual(((k - m["esperance"]) ** 2 * p).sum(), m["variance"])

    def test_cas_limites(self):
        for key, over in [("binomiale", {"p": "0"}), ("binomiale", {"p": "1"}), ("binomiale", {"n": "1000"}),
                          ("poisson", {"lam": "500"}), ("uniforme_discrete", {"a": "3", "b": "3"})]:
            with self.subTest(key=key, over=over):
                v = params(key, **over)
                self.assertAlmostEqual(d.pmf_table(key, v)[1].sum(), 1)
                self.assertTrue(d.table_rows(key, v))
                self.assertTrue(d.make_law_plot(key, v, "le", 1))

    def test_parametres_invalides(self):
        for key, over in [("bernoulli", {"p": "1.5"}), ("binomiale", {"n": "2.5"}), ("binomiale", {"n": "0"}),
                          ("poisson", {"lam": "-1"}), ("uniforme_discrete", {"a": "7"}),
                          ("uniforme_continue", {"a": "1"}), ("normale", {"sigma": "0"}),
                          ("normale", {"mu": "nan"}), ("normale", {"mu": "abc"})]:
            with self.subTest(key=key, over=over), self.assertRaises(DataError):
                params(key, **over)

    def test_simulation(self):
        for key in d.LAWS:
            with self.subTest(key=key):
                v = params(key)
                sample = d.simulate(key, v, 20000, seed=1)
                m = d.moments(key, v)
                self.assertAlmostEqual(np.mean(sample), m["esperance"], delta=0.05)
                self.assertTrue(np.array_equal(sample, d.simulate(key, v, 20000, seed=1)))
        with self.assertRaises(DataError):
            d.simulate("normale", params("normale"), 0)


class VueLoisTests(TempDatasetsMixin, TestCase):
    def setUp(self):
        self.user = make_user("alice")
        self.client.force_login(self.user)
        self.url = reverse("analyzer:laws")

    def post(self, key, **extra):
        data = {p.name: p.default for p in d.LAWS[key].params}
        data.update({"law": key, "action": "calc", "event": "le", "x": "1", "x2": "", "size": "50", "seed": "4"})
        data.update(extra)
        return self.client.post(self.url, data)

    def test_connexion_requise(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_chaque_loi_s_affiche_et_calcule(self):
        for key in d.LAWS:
            with self.subTest(key=key):
                self.assertContains(self.client.get(self.url, {"law": key}), "data:image/png")
                self.assertContains(self.post(key), "P(X ≤ 1)")
        self.assertEqual(Analysis.objects.filter(tool=Analysis.Tool.LAW).count(), len(d.LAWS))

    def test_saisie_invalide(self):
        response = self.post("normale", sigma="-2")
        self.assertContains(response, "strictement positif")
        self.assertEqual(Analysis.objects.count(), 0)

    def test_simulation_cree_un_jeu_analysable(self):
        response = self.post("poisson", action="simulate")
        dataset = Dataset.objects.get(owner=self.user)
        self.assertRedirects(response, dataset.get_absolute_url())
        self.assertEqual((dataset.n_rows, dataset.source), (50, Dataset.Source.SIMULATION))
