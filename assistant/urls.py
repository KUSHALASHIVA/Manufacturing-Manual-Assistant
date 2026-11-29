from django.urls import path
from . import views

urlpatterns = [
    path("me/", views.MeView.as_view()),
    path("machines/", views.MachineListCreate.as_view()),
    path("manuals/", views.ManualListCreate.as_view()),
    path("ask/", views.AskView.as_view()),
    path("history/", views.HistoryView.as_view()),
    path("log/", views.LogView.as_view()),
]
