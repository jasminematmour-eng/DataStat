from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from analyzer import views as analyzer_views

urlpatterns = [
    path("admin/", admin.site.urls),
    # Comptes : connexion / déconnexion / mot de passe (django.contrib.auth) + inscription
    path(
        "accounts/login/",
        auth_views.LoginView.as_view(redirect_authenticated_user=True),
        name="login",
    ),
    path("accounts/register/", analyzer_views.register, name="register"),
    path("accounts/", include("django.contrib.auth.urls")),
    path("", include("analyzer.urls")),
]
