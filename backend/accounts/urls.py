from django.urls import path

from . import views

urlpatterns = [
    path("api/v1/account", views.account),
    path("api/v1/account/signup", views.signup),
    path("api/v1/account/login", views.login_view),
    path("api/v1/account/logout", views.logout_view),
    path("api/v1/account/steam", views.steam),
    path("api/v1/account/picks", views.picks),
    path("api/v1/account/friends", views.friends),
]
