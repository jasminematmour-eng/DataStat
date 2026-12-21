import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _writable_dir(preferred: Path, fallback: Path) -> Path:
    """Renvoie `preferred` s'il est inscriptible, sinon `fallback`.

    Sous Windows, certains dossiers (OneDrive, « Accès contrôlé aux dossiers »)
    refusent l'écriture : on retombe alors sur le dossier personnel.
    """
    try:
        preferred.mkdir(parents=True, exist_ok=True)
        probe = preferred / ".write_test"
        probe.write_text("ok")
        probe.unlink()
        return preferred
    except OSError:
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


# --------------------------------------------------------------------------
# Sécurité (valeurs de développement ; surchargées par variables d'environnement)
# --------------------------------------------------------------------------
SECRET_KEY = os.environ.get("STATLAB_SECRET_KEY", "dev-only-change-me-in-production")
DEBUG = os.environ.get("STATLAB_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("STATLAB_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

# --------------------------------------------------------------------------
# Applications
# --------------------------------------------------------------------------
INSTALLED_APPS = [
    # "analyzer" AVANT l'admin : ses templates registration/* (connexion,
    # mot de passe oublié...) remplacent ceux de l'admin pour les utilisateurs.
    "analyzer",
    "analyzer.admin_apps.StatLabAdminConfig",  # admin avec tableau de bord (remplace django.contrib.admin)
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# --------------------------------------------------------------------------
# Données : base SQLite + fichiers des jeux de données
# --------------------------------------------------------------------------
# Dossier de travail inscriptible (base + jeux de données). Modifiable avec
# la variable d'environnement STATLAB_DATA_DIR.
DATA_DIR = (
    Path(os.environ["STATLAB_DATA_DIR"])
    if os.environ.get("STATLAB_DATA_DIR")
    else _writable_dir(BASE_DIR / "var", Path.home() / ".statlab")
)
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATA_DIR / "db.sqlite3",
    }
}

DATASETS_DIR = DATA_DIR / "datasets"
MAX_UPLOAD_MB = 20
MAX_DATASETS_PER_USER = 25
DATA_UPLOAD_MAX_MEMORY_SIZE = MAX_UPLOAD_MB * 1024 * 1024

# --------------------------------------------------------------------------
# Authentification
# --------------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "analyzer:datasets"
LOGOUT_REDIRECT_URL = "login"

# Réinitialisation du mot de passe : en développement, l'e-mail est affiché
# dans le TERMINAL où tourne `runserver`. Pour envoyer de vrais e-mails,
# remplacer par le backend SMTP (EMAIL_HOST, EMAIL_PORT, EMAIL_HOST_USER...).
EMAIL_BACKEND = os.environ.get(
    "STATLAB_EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend"
)
DEFAULT_FROM_EMAIL = "StatLab <no-reply@statlab.local>"

# --------------------------------------------------------------------------
# Internationalisation, fichiers statiques
# --------------------------------------------------------------------------
LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
