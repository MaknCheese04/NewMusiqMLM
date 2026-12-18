# Iteration 8: Deezer-backed songs API (info/cover/rate/search/artist), per-song comments, search, playlists/likes with song items
import json
import os
import subprocess
import uuid

import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"
TITLE, ARTIST = "Blinding Lights", "The Weeknd"
KEY = "theweeknd|blindinglights"


def _token(email):
    out = subprocess.run(["/root/.venv/bin/python", "/app/scripts/clerk_test_user.py", email], capture_output=True, text=True, timeout=60).stdout
    start = out.find("{")
    return json.loads(out[start:])["token"]


@pytest.fixture(scope="module")
def alex():
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {_token('listener+clerk_test@example.com')}"
    return s


@pytest.fixture(scope="module")
def newbie():
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {_token('newbie+clerk_test@example.com')}"
    return s


# Auth guard
def test_songs_info_requires_auth():
    r = requests.get(f"{API}/songs/info", params={"title": TITLE, "artist": ARTIST})
    assert r.status_code == 401


# Song info: cover, preview, 7 links, rating
def test_song_info(alex):
    r = alex.get(f"{API}/songs/info", params={"title": TITLE, "artist": ARTIST}, timeout=30)
    assert r.status_code == 200
    d = r.json()
    assert d["key"] == KEY
    assert d["cover"].startswith("http")
    assert d["preview"].startswith("http")
    names = [l["name"] for l in d["links"]]
    assert names == ["YouTube", "Spotify", "Pandora", "Amazon Music", "Tidal", "SoundCloud", "Deezer"]
    assert set(d["rating"]) >= {"avg", "count", "mine"}


def test_song_info_validation(alex):
    assert alex.get(f"{API}/songs/info", params={"title": ""}).status_code == 422


def test_song_cover(alex):
    r = alex.get(f"{API}/songs/cover", params={"title": TITLE, "artist": ARTIST}, timeout=30)
    assert r.status_code == 200 and r.json()["cover"].startswith("http")


# Rating: everyone rates, avg + mine
def test_rate_and_avg(alex, newbie):
    t = f"TEST_song_{uuid.uuid4().hex[:6]}"
    r1 = alex.post(f"{API}/songs/rate", json={"title": t, "artist": "TEST_artist", "stars": 4})
    assert r1.status_code == 200 and r1.json() == {"avg": 4.0, "count": 1, "mine": 4}
    r2 = newbie.post(f"{API}/songs/rate", json={"title": t, "artist": "TEST_artist", "stars": 2})
    assert r2.json()["avg"] == 3.0 and r2.json()["count"] == 2 and r2.json()["mine"] == 2
    r3 = alex.post(f"{API}/songs/rate", json={"title": t, "artist": "TEST_artist", "stars": 5})
    assert r3.json()["count"] == 2 and r3.json()["mine"] == 5 and r3.json()["avg"] == 3.5
    info = alex.get(f"{API}/songs/info", params={"title": t, "artist": "TEST_artist"}, timeout=30).json()
    assert info["rating"]["mine"] == 5


def test_rate_validation(alex):
    assert alex.post(f"{API}/songs/rate", json={"title": TITLE, "artist": ARTIST, "stars": 6}).status_code == 422
    assert alex.post(f"{API}/songs/rate", json={"title": TITLE, "artist": ARTIST, "stars": 0}).status_code == 422


def test_songs_search(alex):
    r = alex.get(f"{API}/songs/search", params={"q": "adele"}, timeout=30)
    assert r.status_code == 200
    d = r.json()
    assert len(d["songs"]) > 0 and len(d["artists"]) > 0
    assert any("Adele" in a["name"] for a in d["artists"])


def test_artist(alex):
    r = alex.get(f"{API}/songs/artist", params={"name": ARTIST}, timeout=30)
    assert r.status_code == 200
    d = r.json()
    assert d["name"] == ARTIST and d["fans"] > 0 and len(d["top"]) > 0 and d["picture"].startswith("http")


def test_artist_not_found(alex):
    r = alex.get(f"{API}/songs/artist", params={"name": "zzqxjvnonexistentartist987"}, timeout=30)
    assert r.status_code == 404


# Full search (features.py)
def test_full_search(alex):
    r = alex.get(f"{API}/search", params={"q": "adele"}, timeout=40)
    assert r.status_code == 200
    d = r.json()
    print(list(d.keys()))
    assert len(d.get("songs", [])) > 0 and len(d.get("artists", [])) > 0


# Per-song comments
def test_comments_per_song(newbie):
    sk = f"test|song{uuid.uuid4().hex[:6]}"
    r = newbie.post(f"{API}/comments", json={"message": "TEST_comment per song", "song_key": sk, "song_title": "TEST song"})
    assert r.status_code == 200
    cid = r.json()["id"]
    lst = newbie.get(f"{API}/comments", params={"song": sk}).json()
    assert [c["id"] for c in lst] == [cid]
    other = newbie.get(f"{API}/comments", params={"song": KEY}).json()
    assert cid not in [c["id"] for c in other]
    pytest.created_comment = cid


# Playlists with song items + likes
def test_playlist_song_flow(alex):
    r = alex.post(f"{API}/me/playlists", data={"name": "TEST_pl_iter8"})
    assert r.status_code == 200
    pid = r.json()["id"]
    item = {"kind": "song", "ref_id": KEY, "title": TITLE, "artist": ARTIST, "artwork": "", "preview_url": ""}
    assert alex.post(f"{API}/me/playlists/{pid}/items", json=item).status_code == 200
    pl = [p for p in alex.get(f"{API}/me/playlists").json() if p["id"] == pid][0]
    assert pl["items"][0]["key"] == f"song:{KEY}"
    assert alex.delete(f"{API}/me/playlists/{pid}/items/song:{requests.utils.quote(KEY, safe='')}").status_code == 200
    pl = [p for p in alex.get(f"{API}/me/playlists").json() if p["id"] == pid][0]
    assert pl["items"] == []
    assert alex.delete(f"{API}/me/playlists/{pid}").status_code == 200
    assert pid not in [p["id"] for p in alex.get(f"{API}/me/playlists").json()]


def test_admin_routes_alex(alex):
    r = alex.get(f"{API}/admin/feedback")
    assert r.status_code == 200
