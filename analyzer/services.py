"""Logique métier : import, statistiques, slicing et graphiques.

Aucune dépendance à Django ici, ce qui permet de la tester et de la
réutiliser facilement (notebook, script, autre projet).
"""
from __future__ import annotations

import base64
import io
import pickle
import re
import uuid
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # backend sans fenêtre, obligatoire côté serveur
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import seaborn as sns  # noqa: E402

ALLOWED_EXTENSIONS = {".csv", ".tsv", ".txt", ".xlsx", ".xls", ".json"}


class DataError(ValueError):
    """Erreur lisible par l'utilisateur final."""


# --------------------------------------------------------------------------
# Import des données
# --------------------------------------------------------------------------
def parse_manual(text: str) -> pd.DataFrame:
    """Transforme une saisie libre en DataFrame.

    - Une seule colonne de nombres : séparés par espaces, virgules,
      points-virgules ou retours à la ligne ("12, 15.5 18; 20").
    - Virgule décimale française acceptée uniquement si elle est
      collée à des chiffres ET qu'il n'y a pas d'autre séparateur
      (ex. "12,5\\n13,2").
    """
    text = (text or "").strip()
    if not text:
        raise DataError("Aucune valeur saisie.")

    # Cas "une valeur par ligne avec virgule décimale" : 12,5 / 13,2
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) > 1 and all(re.fullmatch(r"-?\d+,\d+|-?\d+", ln) for ln in lines):
        tokens = [ln.replace(",", ".") for ln in lines]
    else:
        tokens = [t for t in re.split(r"[\s;,]+", text) if t]

    values = []
    for tok in tokens:
        try:
            values.append(float(tok))
        except ValueError:
            raise DataError(f"Valeur non numérique : « {tok} ».") from None
    return pd.DataFrame({"valeurs": values})


def load_file(uploaded) -> pd.DataFrame:
    """Lit un fichier uploadé (CSV, TSV, Excel, JSON) en DataFrame."""
    name = getattr(uploaded, "name", "") or ""
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DataError(
            f"Format « {ext or 'inconnu'} » non supporté. "
            f"Formats acceptés : {', '.join(sorted(ALLOWED_EXTENSIONS))}."
        )
    try:
        if ext in {".xlsx", ".xls"}:
            df = pd.read_excel(uploaded)
        elif ext == ".json":
            df = pd.read_json(uploaded)
        else:
            raw = uploaded.read()
            for encoding in ("utf-8-sig", "latin-1"):
                try:
                    text = raw.decode(encoding)
                    break
                except UnicodeDecodeError:
                    continue
            # sep=None + engine python : détecte , ; tabulation, |
            df = pd.read_csv(io.StringIO(text), sep=None, engine="python")
    except Exception as exc:  # noqa: BLE001 - on re-formule pour l'utilisateur
        raise DataError(f"Impossible de lire le fichier : {exc}") from exc

    if df.empty:
        raise DataError("Le fichier ne contient aucune donnée.")
    df.columns = [str(c).strip() for c in df.columns]
    return df


# --------------------------------------------------------------------------
# Stockage (un fichier pickle par jeu de données, identifié par un UUID)
# --------------------------------------------------------------------------
def _dataset_path(directory: Path, dataset_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", dataset_id or ""):
        raise DataError("Identifiant de jeu de données invalide.")
    return Path(directory) / f"{dataset_id}.pkl"


def save_dataset(df: pd.DataFrame, directory: Path) -> str:
    Path(directory).mkdir(parents=True, exist_ok=True)
    dataset_id = uuid.uuid4().hex
    with open(_dataset_path(directory, dataset_id), "wb") as fh:
        pickle.dump(df, fh)
    return dataset_id


def load_dataset(dataset_id: str | None, directory: Path) -> pd.DataFrame | None:
    if not dataset_id:
        return None
    try:
        path = _dataset_path(directory, dataset_id)
    except DataError:
        return None
    if not path.exists():
        return None
    with open(path, "rb") as fh:
        return pickle.load(fh)  # fichier écrit par nous-mêmes uniquement


def delete_dataset(dataset_id: str | None, directory: Path) -> None:
    if not dataset_id:
        return
    try:
        _dataset_path(directory, dataset_id).unlink(missing_ok=True)
    except DataError:
        pass


# --------------------------------------------------------------------------
# Statistiques
# --------------------------------------------------------------------------
def _clean(x):
    """float numpy -> float Python arrondi, NaN -> None."""
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return None
    return round(float(x), 4)


def numeric_columns(df: pd.DataFrame) -> list[str]:
    return list(df.select_dtypes(include="number").columns)


def compute_stats(df: pd.DataFrame) -> list[dict]:
    """Statistiques descriptives pour chaque colonne numérique."""
    rows = []
    for col in numeric_columns(df):
        s = df[col].dropna()
        if s.empty:
            continue
        counts = s.value_counts()
        if counts.iloc[0] == 1:
            mode = None  # toutes les valeurs sont distinctes : pas de mode
        else:
            modes = sorted(counts[counts == counts.iloc[0]].index.tolist())
            mode = [_clean(m) for m in modes[:5]]
        rows.append(
            {
                "colonne": col,
                "n": int(s.count()),
                "manquantes": int(df[col].isna().sum()),
                "moyenne": _clean(s.mean()),
                "mediane": _clean(s.median()),
                "mode": mode,
                "ecart_type": _clean(s.std(ddof=1)),  # échantillon
                "ecart_type_pop": _clean(s.std(ddof=0)),  # population
                "variance": _clean(s.var(ddof=1)),
                "min": _clean(s.min()),
                "q1": _clean(s.quantile(0.25)),
                "q3": _clean(s.quantile(0.75)),
                "max": _clean(s.max()),
                "etendue": _clean(s.max() - s.min()),
                "asymetrie": _clean(s.skew()),
                "kurtosis": _clean(s.kurt()),
            }
        )
    return rows


# --------------------------------------------------------------------------
# Slicing / sélection de lignes et colonnes
# --------------------------------------------------------------------------
_SLICE_RE = re.compile(r"^\s*(-?\d*)\s*:\s*(-?\d*)\s*(?::\s*(-?\d*))?\s*$")
FILTER_OPS = ("==", "!=", ">", ">=", "<", "<=", "contient")


def parse_slice(expr: str) -> slice:
    """'10:50', ':20', '-5:', '::2' -> objet slice (comme numpy/pandas)."""
    m = _SLICE_RE.match(expr)
    if not m:
        raise DataError(
            f"Slice invalide : « {expr} ». Format attendu : début:fin ou début:fin:pas (ex. 0:10, -5:, ::2)."
        )
    start, stop, step = (int(g) if g not in (None, "") else None for g in m.groups())
    if step == 0:
        raise DataError("Le pas du slice ne peut pas être 0.")
    return slice(start, stop, step)


def apply_selection(
    df: pd.DataFrame,
    rows: str = "",
    cols: str = "",
    filter_col: str = "",
    filter_op: str = "",
    filter_val: str = "",
) -> pd.DataFrame:
    """Applique filtre -> slice de lignes (iloc) -> sélection de colonnes.

    rows : slice positionnel, ex. "0:10", "-5:", "::2"
    cols : noms séparés par des virgules ("age, taille") OU slice
           positionnel ("0:3")
    filtre : colonne + opérateur + valeur (==, !=, >, >=, <, <=, contient)
    """
    out = df

    # 1) filtre sur valeurs (sécurisé : pas d'eval)
    if filter_col and filter_op and filter_val != "":
        if filter_col not in out.columns:
            raise DataError(f"Colonne inconnue pour le filtre : « {filter_col} ».")
        if filter_op not in FILTER_OPS:
            raise DataError(f"Opérateur inconnu : « {filter_op} ».")
        s = out[filter_col]
        if filter_op == "contient":
            mask = s.astype(str).str.contains(filter_val, case=False, regex=False)
        else:
            if pd.api.types.is_numeric_dtype(s):
                try:
                    val = float(filter_val.replace(",", "."))
                except ValueError:
                    raise DataError(
                        f"« {filter_val} » n'est pas un nombre (colonne numérique)."
                    ) from None
            else:
                val = filter_val
            mask = {
                "==": s == val,
                "!=": s != val,
                ">": s > val,
                ">=": s >= val,
                "<": s < val,
                "<=": s <= val,
            }[filter_op]
        out = out[mask]

    # 2) slicing des lignes (positions, comme df.iloc[a:b:c])
    if rows.strip():
        out = out.iloc[parse_slice(rows)]

    # 3) sélection de colonnes
    if cols.strip():
        if ":" in cols:
            out = out.iloc[:, parse_slice(cols)]
        else:
            names = [c.strip() for c in cols.split(",") if c.strip()]
            unknown = [c for c in names if c not in out.columns]
            if unknown:
                raise DataError(
                    f"Colonne(s) inconnue(s) : {', '.join(unknown)}. "
                    f"Disponibles : {', '.join(map(str, out.columns))}."
                )
            out = out[names]

    if out.empty:
        raise DataError("La sélection ne renvoie aucune ligne.")
    return out


# --------------------------------------------------------------------------
# Graphiques
# --------------------------------------------------------------------------
PLOT_KINDS = {
    "hist": "Histogramme",
    "line": "Courbe (lineplot)",
    "scatter": "Nuage de points",
    "box": "Boîte à moustaches",
    "bar": "Diagramme en barres (moyenne par catégorie)",
    "count": "Effectifs par catégorie",
    "heatmap": "Matrice de corrélation (heatmap)",
}


def _need(df: pd.DataFrame, col: str, label: str, numeric: bool = False) -> str:
    if not col:
        raise DataError(f"Choisissez une colonne pour {label}.")
    if col not in df.columns:
        raise DataError(f"Colonne inconnue : « {col} ».")
    if numeric and not pd.api.types.is_numeric_dtype(df[col]):
        raise DataError(f"La colonne « {col} » doit être numérique pour {label}.")
    return col


def make_plot(
    df: pd.DataFrame,
    kind: str,
    x: str = "",
    y: str = "",
    hue: str = "",
    bins: int = 20,
) -> str:
    """Génère un graphique et le renvoie en PNG encodé base64."""
    if kind not in PLOT_KINDS:
        raise DataError("Type de graphique inconnu.")
    hue = hue if hue and hue in df.columns else None

    sns.set_theme(style="whitegrid", context="notebook")
    fig, ax = plt.subplots(figsize=(8, 4.8), dpi=110)
    try:
        if kind == "hist":
            col = _need(df, x, "l'histogramme (axe X)", numeric=True)
            sns.histplot(data=df, x=col, bins=max(1, min(int(bins), 200)), kde=True, hue=hue, ax=ax)
            ax.set_title(f"Distribution de {col}")

        elif kind == "line":
            ycol = _need(df, y, "la courbe (axe Y)", numeric=True)
            if x:
                _need(df, x, "la courbe (axe X)")
                sns.lineplot(data=df, x=x, y=ycol, hue=hue, ax=ax)
                ax.set_title(f"{ycol} en fonction de {x}")
            else:
                sns.lineplot(x=np.arange(len(df)), y=df[ycol].to_numpy(), ax=ax)
                ax.set_xlabel("Position de la ligne")
                ax.set_ylabel(ycol)
                ax.set_title(f"{ycol} par position")

        elif kind == "scatter":
            xcol = _need(df, x, "le nuage de points (axe X)", numeric=True)
            ycol = _need(df, y, "le nuage de points (axe Y)", numeric=True)
            sns.scatterplot(data=df, x=xcol, y=ycol, hue=hue, ax=ax)
            ax.set_title(f"{ycol} vs {xcol}")

        elif kind == "box":
            ycol = _need(df, y, "la boîte à moustaches (axe Y)", numeric=True)
            if x:
                _need(df, x, "la boîte à moustaches (catégorie)")
                sns.boxplot(data=df, x=x, y=ycol, hue=hue, ax=ax)
                ax.set_title(f"{ycol} par {x}")
            else:
                sns.boxplot(data=df, y=ycol, ax=ax)
                ax.set_title(f"Boîte à moustaches de {ycol}")

        elif kind == "bar":
            xcol = _need(df, x, "le diagramme en barres (catégorie)")
            ycol = _need(df, y, "le diagramme en barres (valeur)", numeric=True)
            sns.barplot(data=df, x=xcol, y=ycol, hue=hue, errorbar="sd", ax=ax)
            ax.set_title(f"Moyenne de {ycol} par {xcol}")

        elif kind == "count":
            xcol = _need(df, x, "les effectifs (catégorie)")
            sns.countplot(data=df, x=xcol, hue=hue, ax=ax)
            ax.set_title(f"Effectifs par {xcol}")

        elif kind == "heatmap":
            nums = df.select_dtypes(include="number")
            if nums.shape[1] < 2:
                raise DataError("Il faut au moins 2 colonnes numériques pour une corrélation.")
            sns.heatmap(nums.corr(), annot=True, fmt=".2f", cmap="vlag", vmin=-1, vmax=1, ax=ax)
            ax.set_title("Corrélations (Pearson)")

        if ax.get_xticklabels() and kind in {"bar", "count", "box"}:
            plt.setp(ax.get_xticklabels(), rotation=30, ha="right")
        fig.tight_layout()

        buf = io.BytesIO()
        fig.savefig(buf, format="png")
        return base64.b64encode(buf.getvalue()).decode("ascii")
    finally:
        plt.close(fig)  # indispensable : sinon fuite mémoire du serveur
