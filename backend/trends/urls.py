"""config/urls.py에 `path("", include("trends.urls"))`로 붙인다."""
from django.urls import path

from . import views

urlpatterns = [
    path("api/v1/trends", views.trends),
    path("api/v1/trends/genres", views.genres),
    path("api/v1/live-streams", views.live_streams),
    path("api/v1/games/live", views.games_live),
    path("api/v1/recent", views.recent),
]
