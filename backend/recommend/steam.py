"""스팀 Web API: 프로필 입력 → steamid64 → 보유 게임 목록."""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from reco.env import env

API = "https://api.steampowered.com"


class SteamError(Exception):
    pass


def _get(path: str, **params) -> dict:
    url = f"{API}{path}?" + urllib.parse.urlencode({"key": env("STEAM_API_KEY"), "format": "json", **params})
    try:
        return json.load(urllib.request.urlopen(url, timeout=10))
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise SteamError("스팀 서버에 연결하지 못했어요") from e


def resolve(text: str) -> str:
    """steamid64, 프로필 주소(/profiles/숫자, /id/이름), 사용자 지정 ID를 steamid64로 바꾼다."""
    text = text.strip().rstrip("/")
    if m := re.fullmatch(r"(?:https?://)?steamcommunity\.com/profiles/(\d{17})|(\d{17})", text):
        return m.group(1) or m.group(2)
    m = re.fullmatch(r"(?:https?://)?steamcommunity\.com/id/([\w-]+)|([\w-]{2,32})", text)
    if not m:
        raise SteamError(f"스팀 프로필 주소나 ID가 아니에요: {text[:60]}")
    r = _get("/ISteamUser/ResolveVanityURL/v1/", vanityurl=m.group(1) or m.group(2))["response"]
    if r.get("success") != 1:
        raise SteamError(f"스팀 프로필을 찾지 못했어요: {text[:60]}")
    return r["steamid"]


def owned_games(steamid: str) -> list[tuple[int, int]]:
    """[(app_id, 플레이 시간 분)]. 비공개 프로필이면 빈 목록."""
    r = _get("/IPlayerService/GetOwnedGames/v1/", steamid=steamid, include_played_free_games=1)
    return [(g["appid"], g.get("playtime_forever", 0)) for g in r.get("response", {}).get("games", [])]


def summary(steamid: str) -> dict:
    """스팀에 보이는 이름과 사진. 비공개 프로필도 둘은 공개다."""
    players = _get("/ISteamUser/GetPlayerSummaries/v2/", steamids=steamid).get("response", {}).get("players", [])
    if not players:
        raise SteamError("스팀 프로필을 찾지 못했어요")
    return {"steam_id": steamid, "nickname": players[0]["personaname"], "avatar": players[0].get("avatarmedium")}
