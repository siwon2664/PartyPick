from django.conf import settings
from django.db import models


class SavedParty(models.Model):
    """'파티 저장'으로 남긴 추천. 본인만 고치고 지울 수 있다. 비회원은 브라우저에만 저장한다 (frontend/src/parties.js)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='saved_parties')
    name = models.CharField(max_length=40)
    data = models.JSONField()       # {members: [{profile, nickname}], filters, result, at}. 화면이 준 그대로 돌려준다
    # '파티원에게도 보이기'를 켜면 파티원의 steamid64를 띄어쓰기로 이어 둔다 (끄면 빈 값). 같은 스팀 프로필을 등록한 계정에 보인다.
    # ponytail: 부분 문자열로 찾아 표 전체를 훑는다. 파티가 수만 개가 되면 파티원 표를 따로 만든다
    shared_with = models.CharField(max_length=160, blank=True, default='')
    hidden_by = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name='+')   # 초대받고 숨긴 사람
    created_at = models.DateTimeField(auto_now_add=True)


class Vote(models.Model):
    """추천 결과로 만든 투표. 주소 (token)를 아는 사람은 누구나 보고 투표한다."""
    token = models.CharField(max_length=32, unique=True)
    owner = models.CharField(max_length=32)     # 만든 사람만 아는 값. 게임을 정할 때 확인하고 응답에는 넣지 않는다
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE, related_name='+')    # 비회원이면 null
    members = models.CharField(max_length=160, blank=True, default='')  # 파티원 steamid64 (SavedParty.shared_with와 같은 모양). 응답에 넣지 않는다
    title = models.CharField(max_length=40)
    app_ids = models.JSONField()                # 추천 순서
    picked = models.IntegerField(null=True)     # 정해진 게임
    created_at = models.DateTimeField(auto_now_add=True)


class Ballot(models.Model):
    vote = models.ForeignKey(Vote, on_delete=models.CASCADE, related_name='ballots')
    voter = models.CharField(max_length=64)     # 브라우저마다 만든 임의 값. 응답에 넣지 않는다
    name = models.CharField(max_length=20)
    choices = models.JSONField()                # {"730": "like" | "nope" | "played"}

    class Meta:
        constraints = [models.UniqueConstraint(fields=['vote', 'voter'], name='one_ballot_per_voter')]
