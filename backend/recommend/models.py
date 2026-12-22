from django.conf import settings
from django.db import models


class SavedParty(models.Model):
    """'파티 저장'으로 남긴 추천. 본인만 보고 지울 수 있다. 비회원은 브라우저에만 저장한다 (frontend/src/parties.js)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='saved_parties')
    name = models.CharField(max_length=40)
    data = models.JSONField()       # {members: [{profile, nickname}], filters, result, at}. 화면이 준 그대로 돌려준다
    created_at = models.DateTimeField(auto_now_add=True)
