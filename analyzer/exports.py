"""Aides d'export CSV pour l'admin (compatibles Excel français)."""
import csv

import pandas as pd
from django.http import HttpResponse

# Une cellule qui commence par l'un de ces caractères est interprétée comme
# une FORMULE par Excel : on la neutralise (injection CSV).
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value):
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


def sanitize_df(df: pd.DataFrame) -> pd.DataFrame:
    """Copie du DataFrame dont les colonnes TEXTE sont protégées contre l'injection CSV."""
    out = df.copy()
    for i in range(out.shape[1]):
        column = out.iloc[:, i]
        if not pd.api.types.is_numeric_dtype(column):
            out.isetitem(i, column.map(safe_cell))
    return out


def df_to_csv_text(df: pd.DataFrame) -> str:
    """CSV « Excel français » : BOM UTF-8, séparateur ; et virgule décimale."""
    return "\ufeff" + sanitize_df(df).to_csv(index=False, sep=";", decimal=",")


def csv_response(filename: str, header, rows) -> HttpResponse:
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("\ufeff")
    writer = csv.writer(response, delimiter=";")
    writer.writerow(header)
    for row in rows:
        writer.writerow([safe_cell(cell) for cell in row])
    return response
