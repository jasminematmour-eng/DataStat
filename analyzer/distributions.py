"""Lois de probabilité discrètes et continues : calculs, graphiques, simulation.

Comme services.py, ce module ne dépend pas de Django. Les formules sont
écrites avec `math` et numpy (pas besoin de scipy).
"""
from __future__ import annotations

import base64
import io
import math
from dataclasses import dataclass

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from .services import DataError  # noqa: E402

MAX_BINOMIAL_N = 1000
MAX_LAMBDA = 500
MAX_UNIFORM_VALUES = 1000
MAX_SAMPLE = 100_000
MAX_ABS = 1e9
MIN_WIDTH = 1e-6
MAX_TABLE_ROWS = 100

# Type de calcul -> libellé
EVENTS = {
    "eq": "P(X = x)",
    "le": "P(X ≤ x)",
    "lt": "P(X < x)",
    "ge": "P(X ≥ x)",
    "gt": "P(X > x)",
    "between": "P(a ≤ X ≤ b)",
}


@dataclass(frozen=True)
class Param:
    name: str
    label: str
    default: str
    integer: bool = False


@dataclass(frozen=True)
class Law:
    key: str
    name: str
    discrete: bool
    notation: str
    formula: str
    description: str
    params: tuple[Param, ...]


LAWS = {
    law.key: law
    for law in (
        Law(
            "bernoulli", "Bernoulli", True, "X ~ B(p)",
            "P(X = 1) = p ;  P(X = 0) = 1 − p",
            "Une seule épreuve à deux issues : succès (1) ou échec (0).",
            (Param("p", "Probabilité de succès p", "0.5"),),
        ),
        Law(
            "binomiale", "Binomiale", True, "X ~ B(n, p)",
            "P(X = k) = C(n, k) · p^k · (1 − p)^(n − k)",
            "Nombre de succès en n épreuves de Bernoulli indépendantes.",
            (Param("n", "Nombre d'épreuves n", "10", True), Param("p", "Probabilité de succès p", "0.5")),
        ),
        Law(
            "uniforme_discrete", "Uniforme discrète", True, "X ~ U{a, …, b}",
            "P(X = k) = 1 / (b − a + 1)",
            "Tous les entiers de a à b ont la même probabilité (ex. un dé).",
            (Param("a", "Minimum a", "1", True), Param("b", "Maximum b", "6", True)),
        ),
        Law(
            "poisson", "Poisson", True, "X ~ P(λ)",
            "P(X = k) = e^(−λ) · λ^k / k!",
            "Nombre d'événements sur un intervalle, au rythme moyen λ.",
            (Param("lam", "Moyenne λ", "3"),),
        ),
        Law(
            "uniforme_continue", "Uniforme continue", False, "X ~ U(a, b)",
            "f(x) = 1 / (b − a)  sur [a, b]",
            "Toutes les valeurs de l'intervalle [a, b] ont la même densité.",
            (Param("a", "Borne inférieure a", "0"), Param("b", "Borne supérieure b", "1")),
        ),
        Law(
            "normale", "Normale (gaussienne)", False, "X ~ N(μ, σ²)",
            "f(x) = exp(−(x − μ)² / (2σ²)) / (σ · √(2π))",
            "La courbe en cloche, de moyenne μ et d'écart-type σ.",
            (Param("mu", "Moyenne μ", "0"), Param("sigma", "Écart-type σ (pas la variance)", "1")),
        ),
    )
}


# --------------------------------------------------------------------------
# Lecture et validation de la saisie
# --------------------------------------------------------------------------
def get_law(key: str) -> Law:
    if key not in LAWS:
        raise DataError("Loi de probabilité inconnue.")
    return LAWS[key]


def parse_number(text, label: str) -> float:
    """Nombre fini ; la virgule décimale française est acceptée."""
    raw = str(text if text is not None else "").strip().replace(",", ".")
    if not raw:
        raise DataError(f"Renseignez « {label} ».")
    try:
        value = float(raw)
    except ValueError:
        raise DataError(f"« {label} » doit être un nombre.") from None
    if not math.isfinite(value) or abs(value) > MAX_ABS:
        raise DataError(f"« {label} » est hors limites (±{MAX_ABS:.0e}).")
    return value


def parse_params(key: str, data) -> dict:
    """Lit et valide les paramètres d'une loi depuis un dictionnaire."""
    values = {}
    for param in get_law(key).params:
        value = parse_number(data.get(param.name), param.label)
        if param.integer:
            if value != int(value):
                raise DataError(f"« {param.label} » doit être un entier.")
            value = int(value)
        values[param.name] = value

    if "p" in values and not 0 <= values["p"] <= 1:
        raise DataError("La probabilité p doit être comprise entre 0 et 1.")
    if key == "binomiale" and not 1 <= values["n"] <= MAX_BINOMIAL_N:
        raise DataError(f"n doit être compris entre 1 et {MAX_BINOMIAL_N}.")
    if key == "poisson" and not 0 < values["lam"] <= MAX_LAMBDA:
        raise DataError(f"λ doit être strictement positif et au plus égal à {MAX_LAMBDA}.")
    if key == "uniforme_discrete":
        if values["a"] > values["b"]:
            raise DataError("Il faut a ≤ b.")
        if values["b"] - values["a"] + 1 > MAX_UNIFORM_VALUES:
            raise DataError(f"Au plus {MAX_UNIFORM_VALUES} valeurs entre a et b.")
    if key == "uniforme_continue" and values["b"] - values["a"] < MIN_WIDTH:
        raise DataError("Il faut a < b.")
    if key == "normale" and values["sigma"] < MIN_WIDTH:
        raise DataError("L'écart-type σ doit être strictement positif.")
    return values


# --------------------------------------------------------------------------
# Calculs
# --------------------------------------------------------------------------
def moments(key: str, v: dict) -> dict:
    """Espérance, variance et écart-type théoriques."""
    if key == "bernoulli":
        mean, var = v["p"], v["p"] * (1 - v["p"])
    elif key == "binomiale":
        mean, var = v["n"] * v["p"], v["n"] * v["p"] * (1 - v["p"])
    elif key == "uniforme_discrete":
        mean, var = (v["a"] + v["b"]) / 2, ((v["b"] - v["a"] + 1) ** 2 - 1) / 12
    elif key == "poisson":
        mean, var = v["lam"], v["lam"]
    elif key == "uniforme_continue":
        mean, var = (v["a"] + v["b"]) / 2, (v["b"] - v["a"]) ** 2 / 12
    else:
        mean, var = v["mu"], v["sigma"] ** 2
    return {"esperance": mean, "variance": var, "ecart_type": math.sqrt(var)}


def pmf_table(key: str, v: dict) -> tuple[np.ndarray, np.ndarray]:
    """(valeurs k, probabilités P(X = k)) d'une loi discrète.

    Pour Poisson (support infini), la table est arrêtée très loin dans la
    queue, là où les probabilités restantes sont négligeables.
    """
    if key == "bernoulli":
        return np.array([0, 1]), np.array([1 - v["p"], v["p"]])
    if key == "uniforme_discrete":
        k = np.arange(v["a"], v["b"] + 1)
        return k, np.full(len(k), 1 / len(k))
    if key == "binomiale":
        n, p = v["n"], v["p"]
        k = np.arange(n + 1)
        if p in (0, 1):
            return k, (k == n * p).astype(float)
        # calcul en logarithmes : évite les dépassements pour n grand
        logs = [
            math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1)
            + i * math.log(p) + (n - i) * math.log1p(-p)
            for i in range(n + 1)
        ]
        return k, np.exp(logs)
    if key == "poisson":
        lam = v["lam"]
        k = np.arange(int(lam + 20 * math.sqrt(lam) + 40))
        logs = [-lam + i * math.log(lam) - math.lgamma(i + 1) for i in range(len(k))]
        return k, np.exp(logs)
    raise DataError("Cette loi n'est pas discrète.")


def pdf(key: str, v: dict, x: np.ndarray) -> np.ndarray:
    """Densité f(x) d'une loi continue."""
    x = np.asarray(x, dtype=float)
    if key == "uniforme_continue":
        return np.where((x >= v["a"]) & (x <= v["b"]), 1 / (v["b"] - v["a"]), 0.0)
    z = (x - v["mu"]) / v["sigma"]
    return np.exp(-0.5 * z**2) / (v["sigma"] * math.sqrt(2 * math.pi))


def _continuous_cdf(key: str, v: dict, x: float) -> float:
    if key == "uniforme_continue":
        return min(1.0, max(0.0, (x - v["a"]) / (v["b"] - v["a"])))
    return 0.5 * math.erfc(-(x - v["mu"]) / (v["sigma"] * math.sqrt(2)))


def _continuous_sf(key: str, v: dict, x: float) -> float:
    """P(X > x), calculée directement pour rester précise dans les queues."""
    if key == "uniforme_continue":
        return min(1.0, max(0.0, (v["b"] - x) / (v["b"] - v["a"])))
    return 0.5 * math.erfc((x - v["mu"]) / (v["sigma"] * math.sqrt(2)))


def cdf(key: str, v: dict, x: float) -> float:
    """Fonction de répartition F(x) = P(X ≤ x)."""
    if LAWS[key].discrete:
        k, p = pmf_table(key, v)
        return min(1.0, float(p[k <= x].sum()))
    return _continuous_cdf(key, v, x)


def event_mask(k: np.ndarray, event: str, x: float, x2: float | None = None) -> np.ndarray:
    """Positions de k qui réalisent l'événement demandé."""
    if event == "between":
        return (k >= x) & (k <= x2)
    return {"eq": k == x, "le": k <= x, "lt": k < x, "ge": k >= x, "gt": k > x}[event]


def probability(key: str, v: dict, event: str, x: float, x2: float | None = None) -> float:
    if event not in EVENTS:
        raise DataError("Type de calcul inconnu.")
    if event == "between":
        if x2 is None:
            raise DataError("Renseignez la borne b.")
        if x > x2:
            raise DataError("Il faut a ≤ b pour calculer P(a ≤ X ≤ b).")

    if LAWS[key].discrete:
        k, p = pmf_table(key, v)
        result = float(p[event_mask(k, event, x, x2)].sum())
    elif event == "eq":
        result = 0.0  # loi continue : la probabilité d'un point est nulle
    elif event in ("le", "lt"):
        result = _continuous_cdf(key, v, x)
    elif event in ("ge", "gt"):
        result = _continuous_sf(key, v, x)
    elif key == "normale" and x > v["mu"]:
        result = _continuous_sf(key, v, x) - _continuous_sf(key, v, x2)
    else:
        result = _continuous_cdf(key, v, x2) - _continuous_cdf(key, v, x)
    return min(1.0, max(0.0, result))


def describe_event(event: str, x: float, x2: float | None = None) -> str:
    if event == "between":
        return f"P({x:g} ≤ X ≤ {x2:g})"
    return EVENTS[event].replace("x", f"{x:g}")


def _window(k: np.ndarray, p: np.ndarray) -> slice:
    """Partie utile de la table (on masque les queues quasi nulles)."""
    useful = np.flatnonzero(p > p.max() * 1e-4)
    return slice(max(0, useful[0] - 1), min(len(k), useful[-1] + 2))


def table_rows(key: str, v: dict) -> list[dict]:
    """Lignes k / P(X = k) / F(k) affichées pour une loi discrète."""
    k, p = pmf_table(key, v)
    cumul = np.minimum(np.cumsum(p), 1.0)
    part = _window(k, p)
    rows = [
        {"k": int(i), "p": f"{a:.6g}", "F": f"{b:.6g}"}
        for i, a, b in zip(k[part], p[part], cumul[part])
    ]
    if len(rows) > MAX_TABLE_ROWS:  # on garde la zone la plus probable
        start = max(0, int(np.argmax(p[part])) - MAX_TABLE_ROWS // 2)
        start = min(start, len(rows) - MAX_TABLE_ROWS)
        rows = rows[start : start + MAX_TABLE_ROWS]
    return rows


# --------------------------------------------------------------------------
# Graphiques
# --------------------------------------------------------------------------
def make_law_plot(key: str, v: dict, event: str = "", x: float | None = None, x2: float | None = None) -> str:
    """Densité (ou probabilités) et fonction de répartition, PNG en base64.

    La zone correspondant au calcul demandé est coloriée en orange.
    """
    law = get_law(key)
    fig, (left, right) = plt.subplots(1, 2, figsize=(10, 4), dpi=110)
    try:
        if law.discrete:
            k, p = pmf_table(key, v)
            cumul = np.minimum(np.cumsum(p), 1.0)
            part = _window(k, p)
            k, p, cumul = k[part], p[part], cumul[part]
            colors = np.full(len(k), "#2f5bea", dtype=object)
            if event:
                colors[event_mask(k, event, x, x2)] = "#f79009"
            left.bar(k, p, width=0.8 if len(k) < 60 else 1.0, color=list(colors))
            left.set_title("Probabilités P(X = k)")
            left.set_ylim(bottom=0)
            right.step(np.r_[k[0] - 1, k, k[-1] + 1], np.r_[cumul[0] - p[0], cumul, cumul[-1]],
                       where="post", color="#2f5bea")
            for axis in (left, right):
                axis.set_xlabel("k")
                axis.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
        else:
            if key == "normale":
                lo, hi = v["mu"] - 4 * v["sigma"], v["mu"] + 4 * v["sigma"]
            else:
                margin = 0.25 * (v["b"] - v["a"])
                lo, hi = v["a"] - margin, v["b"] + margin
            grid = np.linspace(lo, hi, 800)
            density = pdf(key, v, grid)
            left.plot(grid, density, color="#2f5bea")
            left.set_title("Densité f(x)")
            left.set_ylim(bottom=0)
            if event == "eq":
                left.axvline(x, color="#f79009", linestyle="--")
            elif event:
                zone = event_mask(grid, event, x, x2)
                left.fill_between(grid, density, where=zone, color="#f79009", alpha=0.45)
            right.plot(grid, [_continuous_cdf(key, v, g) for g in grid], color="#2f5bea")
            for axis in (left, right):
                axis.set_xlabel("x")
                axis.set_xlim(lo, hi)
        right.set_title("Fonction de répartition F(x)")
        right.set_ylim(-0.02, 1.05)
        for axis in (left, right):
            axis.grid(alpha=0.3)
        fig.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png")
        return base64.b64encode(buf.getvalue()).decode("ascii")
    finally:
        plt.close(fig)


# --------------------------------------------------------------------------
# Simulation
# --------------------------------------------------------------------------
def simulate(key: str, v: dict, size: int, seed: int | None = None) -> np.ndarray:
    """Tire un échantillon aléatoire suivant la loi."""
    if not 1 <= size <= MAX_SAMPLE:
        raise DataError(f"La taille de l'échantillon doit être comprise entre 1 et {MAX_SAMPLE}.")
    rng = np.random.default_rng(seed)
    if key == "bernoulli":
        return rng.binomial(1, v["p"], size)
    if key == "binomiale":
        return rng.binomial(v["n"], v["p"], size)
    if key == "uniforme_discrete":
        return rng.integers(v["a"], v["b"], size, endpoint=True)
    if key == "poisson":
        return rng.poisson(v["lam"], size)
    if key == "uniforme_continue":
        return rng.uniform(v["a"], v["b"], size)
    return rng.normal(v["mu"], v["sigma"], size)
