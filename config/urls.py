from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from assistant import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", auth_views.LoginView.as_view(template_name="assistant/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("api/", include("assistant.urls")),
    path("manuals/<int:pk>/pdf/", views.manual_pdf, name="manual-pdf"),
    path("", views.index, name="index"),
]
