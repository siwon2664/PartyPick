"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from recommend import game, home, parties, spa, views, votes

urlpatterns = [
    path('api/recommend/party/', views.party),
    path('api/recommend/reasons/', views.reasons),
    path('api/recommend/parse/', views.parse),
    path('api/recommend/tags/', views.tags),
    path('api/recommend/similar/<int:app_id>/', views.similar),
    path('api/recommend/profile/', views.profile),
    path('api/v1/home', home.home),
    path('api/v1/saved-parties', parties.saved_parties),
    path('api/v1/saved-parties/<int:party_id>', parties.saved_party),
    path('api/v1/votes', votes.votes),
    path('api/v1/votes/<str:token>', votes.vote),
    path('api/v1/votes/<str:token>/ballot', votes.ballot),
    path('api/v1/votes/<str:token>/pick', votes.pick),
    path('api/v1/games/<int:app_id>', game.game),
    path('api/v1/games/<int:app_id>/art/<str:kind>', game.art),
    path('', include('trends.urls')),
    path('', include('accounts.urls')),
    path('', include('events.urls')),
]
if settings.DEBUG:          # 관리자 화면은 공개 주소에 내놓지 않는다
    urlpatterns.append(path('admin/', admin.site.urls))
urlpatterns += [path('', spa.spa), path('<path:path>', spa.spa)]     # 나머지 주소는 Vue 화면
