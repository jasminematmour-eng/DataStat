"""Outils partagés par les tests (pas de tests ici)."""
import shutil
import tempfile
from pathlib import Path

import pandas as pd
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from .models import Dataset

PASSWORD = "Tr0ub4dor-&-Cheval-9"


class TempDatasetsMixin:
    """Redirige le stockage des jeux de données vers un dossier temporaire."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.mkdtemp()
        cls._override = override_settings(DATASETS_DIR=Path(cls._tmp))
        cls._override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._override.disable()
        shutil.rmtree(cls._tmp, ignore_errors=True)


def make_user(username, email=None, **extra):
    User = get_user_model()
    return User.objects.create_user(
        username, email or f"{username}@example.com", PASSWORD, **extra
    )


def make_dataset(owner, name="Jeu", df=None, source=Dataset.Source.UPLOAD):
    if df is None:
        df = pd.DataFrame({"a": [1, 2, 3, 4], "b": [2.5, 3.5, None, 5.5], "t": list("wxyz")})
    return Dataset.create_from_df(owner, df, name, source, "fichier.csv")


def csv_upload(content=b"a,b\n1,2\n3,4\n5,6\n", name="t.csv"):
    return SimpleUploadedFile(name, content)
