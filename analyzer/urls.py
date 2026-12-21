from django.urls import path

from . import views

app_name = "analyzer"

urlpatterns = [
    path("", views.dataset_list, name="datasets"),
    path("datasets/new/", views.dataset_create, name="dataset_create"),
    path("datasets/<int:pk>/", views.dataset_detail, name="dataset"),
    path("datasets/<int:pk>/delete/", views.dataset_delete, name="dataset_delete"),
    path("laws/", views.laws, name="laws"),
    path("history/", views.history, name="history"),
]
