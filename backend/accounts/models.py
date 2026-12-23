from django.conf import settings
from django.db import models


class Profile(models.Model):
    """계정에 붙인 스팀 프로필. 사용자가 넣은 주소나 ID를 그대로 둔다 (추천 화면 '나' 칸에 채움)."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    steam_profile = models.CharField(max_length=200, blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)
