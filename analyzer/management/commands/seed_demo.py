"""Crée des données de démonstration : utilisateurs, jeux de données et
14 jours d'historique, pour essayer le site et le tableau de bord d'admin.

    python manage.py seed_demo
"""
import random
import secrets
from datetime import datetime, time, timedelta

import numpy as np
import pandas as pd
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from analyzer.models import Analysis, Dataset

User = get_user_model()

# (outil, poids) : les graphiques simples sont plus utilisés que la heatmap.
TOOL_WEIGHTS = [
    (Analysis.Tool.STATS, 10),
    (Analysis.Tool.SLICE, 7),
    (Analysis.Tool.PLOT_HIST, 8),
    (Analysis.Tool.PLOT_LINE, 4),
    (Analysis.Tool.PLOT_SCATTER, 4),
    (Analysis.Tool.PLOT_BOX, 3),
    (Analysis.Tool.PLOT_BAR, 3),
    (Analysis.Tool.PLOT_COUNT, 2),
    (Analysis.Tool.PLOT_HEATMAP, 1),
    (Analysis.Tool.EXPORT, 3),
]


def employees_df(rng, n=60):
    services = rng.choice(["IT", "RH", "Vente", "Finance"], n)
    age = rng.integers(23, 60, n)
    anciennete = np.clip(age - 22 - rng.integers(0, 10, n), 0, None)
    base = pd.Series(services).map({"IT": 9000, "RH": 7000, "Vente": 6500, "Finance": 8500}).to_numpy()
    salaire = np.round((base + anciennete * 220 + rng.normal(0, 900, n)) / 50) * 50
    return pd.DataFrame(
        {"age": age, "anciennete": anciennete, "salaire": salaire, "service": services}
    )


class Command(BaseCommand):
    help = "Crée des utilisateurs, jeux de données et un historique de démonstration."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            help="Mot de passe des comptes créés (par défaut : aléatoire, affiché une seule fois).",
        )

    def handle(self, *args, **options):
        rng = np.random.default_rng(7)
        rnd = random.Random(7)
        password = options["password"] or secrets.token_urlsafe(9)

        # --- Comptes ----------------------------------------------------------
        accounts = [("admin", True), ("demo", False), ("alice", False), ("bob", False)]
        regular = []
        created_any = False
        for username, is_admin in accounts:
            user = User.objects.filter(username=username).first()
            if user is None:
                email = f"{username}@example.com"
                if is_admin:
                    user = User.objects.create_superuser(username, email, password)
                else:
                    user = User.objects.create_user(username, email, password)
                created_any = True
                self.stdout.write(f"  compte créé : {username}")
            if not is_admin:
                regular.append(user)
        if created_any:
            self.stdout.write(self.style.WARNING(f"\nMot de passe des comptes créés : {password}\n"))

        # --- Jeux de données ------------------------------------------------------
        for user in regular:
            if not Dataset.objects.filter(owner=user).exists():
                Dataset.create_from_df(
                    user, employees_df(rng), f"Employés de {user.username}", Dataset.Source.UPLOAD, "employes.csv"
                )
                Dataset.create_from_df(
                    user,
                    pd.DataFrame({"valeurs": np.round(rng.normal(50, 12, 40), 1)}),
                    "Mesures",
                    Dataset.Source.MANUAL,
                )

        # --- Historique sur 14 jours -----------------------------------------------
        if Analysis.objects.exists():
            self.stdout.write("Un historique existe déjà : aucune analyse ajoutée.")
        else:
            tools = [t for t, _ in TOOL_WEIGHTS]
            weights = [w for _, w in TOOL_WEIGHTS]
            today = timezone.localdate()
            batch = []
            for offset in range(13, -1, -1):
                day = today - timedelta(days=offset)
                for _ in range(rnd.randint(3, 14)):
                    user = rnd.choice(regular)
                    dataset = Dataset.objects.filter(owner=user).order_by("?").first()
                    moment = datetime.combine(day, time(rnd.randint(8, 19), rnd.randint(0, 59)))
                    batch.append(
                        Analysis(
                            user=user,
                            dataset=dataset,
                            dataset_name=dataset.name,
                            tool=rnd.choices(tools, weights)[0],
                            params={},
                            created_at=timezone.make_aware(moment),
                        )
                    )
            Analysis.objects.bulk_create(batch)
            self.stdout.write(f"{len(batch)} analyses de démonstration créées.")

        self.stdout.write(self.style.SUCCESS("Données de démonstration prêtes."))
