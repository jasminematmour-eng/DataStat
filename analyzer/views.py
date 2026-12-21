from pathlib import Path

import pandas as pd
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_http_methods, require_POST

from . import distributions, services
from .forms import RegisterForm
from .models import Analysis, Dataset
from .services import DataError

SLICE_KEYS = ("rows", "cols", "filter_col", "filter_op", "filter_val")
PLOT_KEYS = ("kind", "x", "y", "hue", "bins")


# --------------------------------------------------------------------------
# Comptes
# --------------------------------------------------------------------------
def register(request):
    if request.user.is_authenticated:
        return redirect("analyzer:datasets")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Bienvenue ! Votre compte a été créé.")
        return redirect("analyzer:datasets")
    return render(request, "registration/register.html", {"form": form})


# --------------------------------------------------------------------------
# Jeux de données
# --------------------------------------------------------------------------
@login_required
def dataset_list(request):
    datasets = Dataset.objects.for_user(request.user).annotate(n_analyses=Count("analyses"))
    recent = Analysis.objects.for_user(request.user)[:5]
    return render(
        request,
        "analyzer/datasets.html",
        {
            "datasets": datasets,
            "recent": recent,
            "max_datasets": settings.MAX_DATASETS_PER_USER,
        },
    )


@login_required
@require_POST
def dataset_create(request):
    action = request.POST.get("action", "")
    user = request.user
    try:
        if Dataset.objects.for_user(user).count() >= settings.MAX_DATASETS_PER_USER:
            raise DataError(
                f"Limite atteinte : {settings.MAX_DATASETS_PER_USER} jeux de données maximum. "
                "Supprimez-en un avant d'en ajouter."
            )
        if action == "upload":
            uploaded = request.FILES.get("file")
            if not uploaded:
                raise DataError("Choisissez un fichier à importer.")
            if uploaded.size > settings.MAX_UPLOAD_MB * 1024 * 1024:
                raise DataError(f"Fichier trop volumineux (max {settings.MAX_UPLOAD_MB} Mo).")
            df = services.load_file(uploaded)
            source = Dataset.Source.UPLOAD
            filename = uploaded.name
            default_name = Path(filename).stem
        elif action == "manual":
            df = services.parse_manual(request.POST.get("values", ""))
            source = Dataset.Source.MANUAL
            filename = ""
            default_name = f"Saisie du {timezone.localtime():%d/%m/%Y %H:%M}"
        else:
            raise DataError("Action inconnue.")
    except DataError as exc:
        messages.error(request, str(exc))
        return redirect("analyzer:datasets")

    name = request.POST.get("name", "").strip()[:120] or default_name[:120] or "Sans titre"
    dataset = Dataset.create_from_df(user, df, name, source, filename)
    Analysis.log(user, dataset, Analysis.Tool.IMPORT, source=source, fichier=filename, taille=f"{len(df)}x{df.shape[1]}")
    Analysis.log(user, dataset, Analysis.Tool.STATS, lignes=len(df))
    messages.success(request, f"« {dataset.name} » importé : {len(df)} ligne(s), {df.shape[1]} colonne(s).")
    return redirect(dataset)


@login_required
@require_POST
def dataset_delete(request, pk):
    dataset = get_object_or_404(Dataset.objects.for_user(request.user), pk=pk)
    name = dataset.name
    dataset.delete()
    request.session.pop(f"ws_{pk}", None)
    messages.success(request, f"« {name} » a été supprimé.")
    return redirect("analyzer:datasets")


@login_required
@require_http_methods(["GET", "POST"])
def dataset_detail(request, pk):
    """Espace de travail : sélection (slicing), statistiques, graphiques."""
    dataset = get_object_or_404(Dataset.objects.for_user(request.user), pk=pk)
    df = dataset.load_df()
    if df is None:
        messages.error(
            request,
            "Les données de ce jeu sont introuvables sur le serveur. Supprimez-le puis réimportez-le.",
        )
        return redirect("analyzer:datasets")

    key = f"ws_{dataset.pk}"
    state = request.session.get(key, {})
    slice_params = {k: state.get("slice", {}).get(k, "") for k in SLICE_KEYS}
    plot_params = {k: state.get("plot", {}).get(k, "") for k in PLOT_KEYS}
    plot_params["bins"] = plot_params["bins"] or 20
    plot_params["kind"] = plot_params["kind"] or "hist"
    slice_form = slice_params  # valeurs affichées dans le formulaire
    plot_png = None

    if request.method == "POST":
        action = request.POST.get("action", "")
        if action == "clear_slice":
            state["slice"] = {}
            request.session[key] = state
            return redirect(dataset)

        if action in {"slice", "plot", "download"}:
            typed = {k: request.POST.get(k, "").strip() for k in SLICE_KEYS}
            try:
                selected = services.apply_selection(df, **typed)
            except DataError as exc:
                messages.error(request, str(exc))
                slice_form = typed
            else:
                slice_params = slice_form = typed
                state["slice"] = typed
                request.session[key] = state
                try:
                    if action == "slice":
                        if any(typed.values()):
                            flt = f"{typed['filter_col']} {typed['filter_op']} {typed['filter_val']}" if typed["filter_col"] and typed["filter_val"] else ""
                            Analysis.log(request.user, dataset, Analysis.Tool.SLICE, lignes=typed["rows"], colonnes=typed["cols"], filtre=flt)
                        Analysis.log(request.user, dataset, Analysis.Tool.STATS, lignes=len(selected))
                        messages.success(
                            request,
                            f"Sélection appliquée : {len(selected)} ligne(s), {selected.shape[1]} colonne(s).",
                        )

                    elif action == "download":
                        Analysis.log(request.user, dataset, Analysis.Tool.EXPORT, lignes=len(selected))
                        response = HttpResponse(
                            selected.to_csv(index=False), content_type="text/csv; charset=utf-8"
                        )
                        filename = f"selection_{slugify(dataset.name) or dataset.pk}.csv"
                        response["Content-Disposition"] = f'attachment; filename="{filename}"'
                        return response

                    elif action == "plot":
                        plot_params = {k: request.POST.get(k, "").strip() for k in PLOT_KEYS}
                        state["plot"] = plot_params
                        request.session[key] = state
                        try:
                            bins = int(plot_params["bins"] or 20)
                        except ValueError:
                            raise DataError("Le nombre de classes doit être un entier.") from None
                        plot_png = services.make_plot(
                            selected,
                            plot_params["kind"],
                            x=plot_params["x"],
                            y=plot_params["y"],
                            hue=plot_params["hue"],
                            bins=bins,
                        )
                        Analysis.log(
                            request.user,
                            dataset,
                            Analysis.Tool(f"plot_{plot_params['kind']}"),
                            x=plot_params["x"],
                            y=plot_params["y"],
                            couleur=plot_params["hue"],
                            classes=plot_params["bins"] if plot_params["kind"] == "hist" else "",
                        )
                except DataError as exc:
                    messages.error(request, str(exc))

    # Sélection active (toujours une sélection valide : celle mémorisée).
    try:
        selected = services.apply_selection(df, **slice_params)
    except DataError:
        selected = df
    head = selected.head(50)
    context = {
        "dataset": dataset,
        "slice": slice_form,
        "plot": plot_params,
        "plot_kinds": services.PLOT_KINDS,
        "filter_ops": services.FILTER_OPS,
        "plot_png": plot_png,
        "columns": list(df.columns),
        "total_rows": len(df),
        "total_cols": df.shape[1],
        "sel_rows": len(selected),
        "sel_cols": selected.shape[1],
        "preview_cols": list(selected.columns),
        "preview_rows": head.astype(object).where(head.notna(), "").values.tolist(),
        "stats": services.compute_stats(selected),
        "active_slice": slice_params,
    }
    return render(request, "analyzer/dataset_detail.html", context)


# --------------------------------------------------------------------------
# Lois de probabilité
# --------------------------------------------------------------------------
@login_required
@require_http_methods(["GET", "POST"])
def laws(request):
    """Calculs, graphiques et simulation pour les lois discrètes et continues."""
    data = request.POST if request.method == "POST" else request.GET
    key = data.get("law", "")
    if key not in distributions.LAWS:
        key = "bernoulli"
    law = distributions.LAWS[key]
    values = {p.name: data.get(p.name, p.default) for p in law.params}
    form = {
        "event": data.get("event", "le"),
        "x": data.get("x", "1" if law.discrete else "0.5"),
        "x2": data.get("x2", ""),
        "size": data.get("size", "1000"),
        "seed": data.get("seed", ""),
    }
    context = {
        "laws": distributions.LAWS.values(),
        "law": law,
        "fields": [(p, values[p.name]) for p in law.params],
        "events": distributions.EVENTS,
        "form": form,
        "max_sample": distributions.MAX_SAMPLE,
    }

    try:
        params = distributions.parse_params(key, values)
        if request.method == "POST" and request.POST.get("action") == "simulate":
            return _simulate_law(request, law, params, form)

        event = x = x2 = None
        if request.method == "POST":
            event = form["event"]
            x = distributions.parse_number(form["x"], "x (ou a)")
            if event == "between":
                x2 = distributions.parse_number(form["x2"], "b")
            result = distributions.probability(key, params, event, x, x2)
            context["result"] = f"{result:.6g}"
            context["result_percent"] = f"{100 * result:.4g}"
            context["result_label"] = distributions.describe_event(event, x, x2)
            Analysis.log(
                request.user, None, Analysis.Tool.LAW,
                loi=law.name, **params, calcul=context["result_label"], resultat=context["result"],
            )
        context["moments"] = {k: f"{m:.6g}" for k, m in distributions.moments(key, params).items()}
        context["plot_png"] = distributions.make_law_plot(key, params, event or "", x, x2)
        if law.discrete:
            context["table"] = distributions.table_rows(key, params)
    except DataError as exc:
        messages.error(request, str(exc))

    return render(request, "analyzer/laws.html", context)


def _simulate_law(request, law, params, form):
    """Tire un échantillon et l'enregistre comme jeu de données de l'utilisateur."""
    user = request.user
    if Dataset.objects.for_user(user).count() >= settings.MAX_DATASETS_PER_USER:
        raise DataError(
            f"Limite atteinte : {settings.MAX_DATASETS_PER_USER} jeux de données maximum. "
            "Supprimez-en un avant d'en ajouter."
        )
    try:
        size = int(form["size"])
        seed = int(form["seed"]) if form["seed"].strip() else None
        if seed is not None and seed < 0:
            raise ValueError
    except ValueError:
        raise DataError("La taille et la graine doivent être des entiers positifs.") from None

    sample = distributions.simulate(law.key, params, size, seed)
    shown = ", ".join(f"{k}={v:g}" for k, v in params.items())
    dataset = Dataset.create_from_df(
        user,
        pd.DataFrame({"x": sample}),
        f"Simulation {law.name} ({shown})"[:120],
        Dataset.Source.SIMULATION,
    )
    Analysis.log(user, dataset, Analysis.Tool.SIMULATION, loi=law.name, **params, taille=size, graine=seed)
    messages.success(request, f"Échantillon de {size} valeur(s) créé. Vous pouvez l'analyser ci-dessous.")
    return redirect(dataset)


# --------------------------------------------------------------------------
# Historique
# --------------------------------------------------------------------------
@login_required
def history(request):
    analyses = Analysis.objects.for_user(request.user)
    tool = request.GET.get("tool", "")
    if tool in Analysis.Tool.values:
        analyses = analyses.filter(tool=tool)
    else:
        tool = ""
    page = Paginator(analyses, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "analyzer/history.html",
        {"page": page, "tools": Analysis.Tool.choices, "tool": tool},
    )
