"""Statistiques d'usage du tableau de bord d'administration.

Tout est calculé par des requêtes d'agrégation (COUNT, SUM, AVG, GROUP BY)
exécutées par la base de données, jamais en bouclant sur les objets en Python.
"""
from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from .models import Analysis, Dataset

User = get_user_model()
DAYS = 14


def _pct(value, maximum):
    return round(100 * value / maximum) if maximum else 0


def dashboard_data(days: int = DAYS) -> dict:
    now = timezone.now()
    week_ago = now - timedelta(days=7)
    today = timezone.localdate()
    first_day = today - timedelta(days=days - 1)
    start = timezone.make_aware(datetime.combine(first_day, time.min))

    # --- Chiffres clés (1 requête d'agrégation par table) -----------------
    users = User.objects.aggregate(
        total=Count("id"),
        new_7d=Count("id", filter=Q(date_joined__gte=week_ago)),
    )
    datasets = Dataset.objects.aggregate(
        total=Count("id"), rows=Sum("n_rows"), avg_rows=Avg("n_rows")
    )
    analyses = Analysis.objects.aggregate(
        total=Count("id"),
        last_7d=Count("id", filter=Q(created_at__gte=week_ago)),
        active_users_7d=Count("user", distinct=True, filter=Q(created_at__gte=week_ago)),
    )

    # --- Analyses par jour (GROUP BY date) --------------------------------
    per_day = dict(
        Analysis.objects.filter(created_at__gte=start)
        .annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(n=Count("id"))
        .values_list("day", "n")
    )
    series = [
        {"day": first_day + timedelta(days=i), "n": per_day.get(first_day + timedelta(days=i), 0)}
        for i in range(days)
    ]
    max_day = max((p["n"] for p in series), default=0)
    for p in series:
        p["pct"] = _pct(p["n"], max_day)

    # --- Outils les plus utilisés (GROUP BY outil) -------------------------
    labels = dict(Analysis.Tool.choices)
    tool_rows = list(
        Analysis.objects.values("tool").annotate(n=Count("id")).order_by("-n", "tool")[:10]
    )
    max_tool = tool_rows[0]["n"] if tool_rows else 0
    total = analyses["total"] or 0
    top_tools = [
        {
            "label": labels.get(r["tool"], r["tool"]),
            "n": r["n"],
            "pct": _pct(r["n"], max_tool),
            "share": _pct(r["n"], total),
        }
        for r in tool_rows
    ]

    # --- Utilisateurs les plus actifs ---------------------------------------
    user_rows = list(
        Analysis.objects.values("user__username")
        .annotate(n=Count("id"), datasets=Count("dataset", distinct=True))
        .order_by("-n", "user__username")[:5]
    )
    max_user = user_rows[0]["n"] if user_rows else 0
    top_users = [
        {"username": r["user__username"], "n": r["n"], "pct": _pct(r["n"], max_user)}
        for r in user_rows
    ]

    # --- Jeux de données par origine ------------------------------------------
    source_labels = dict(Dataset.Source.choices)
    by_source = [
        {"label": source_labels.get(r["source"], r["source"]), "n": r["n"]}
        for r in Dataset.objects.values("source").annotate(n=Count("id")).order_by("-n")
    ]

    return {
        "days": days,
        "users": users,
        "datasets": {**datasets, "avg_rows": round(datasets["avg_rows"] or 0), "rows": datasets["rows"] or 0},
        "analyses": analyses,
        "per_day": series,
        "top_tools": top_tools,
        "top_users": top_users,
        "by_source": by_source,
    }
