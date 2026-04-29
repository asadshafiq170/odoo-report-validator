from django.urls import path
from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("run/", views.run_create, name="run_create"),
    path("run/<int:run_id>/", views.run_detail, name="run_detail"),
    path("run/<int:run_id>/status/", views.run_status, name="run_status"),
    path("run/<int:run_id>/artifact/", views.run_artifact, name="run_artifact"),
    path("sample-csv/<str:config_key>/", views.sample_csv, name="sample_csv"),
]
