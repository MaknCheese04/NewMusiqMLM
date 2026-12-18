import re
import time
from urllib.parse import quote_plus

import requests
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

try:
    from backend.deps import db, require_completed, require_level
except ModuleNotFoundError:
    from deps import db, require_completed, require_level

songs_router = APIRouter(prefix="/api/songs")
_cache: dict = {}
TTL = 1800


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def song_key(title: str, artist: str) -> str:
    return f"{norm(artist)}|{norm(title)}"


def deezer(path: str, params: dict):
    key = path + repr(sorted(params.items()))
    hit = _cache.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    try:
        data = requests.get(f"https://api.deezer.com{path}", params=params, timeout=8).json()
        if "error" in data:
            time.sleep(1)
            data = requests.get(f"https://api.deezer.com{path}", params=params, timeout=8).json()
    except (requests.RequestException, ValueError):
        return {}
    if "error" not in data:
        _cache[key] = (time.time() + TTL, data)
    return data


def track_out(t: dict) -> dict:
    return {"title": t.get("title", ""), "artist": t.get("artist", {}).get("name", ""), "album": t.get("album", {}).get("title", ""),
            "cover": t.get("album", {}).get("cover_xl") or t.get("album", {}).get("cover_big", ""), "preview": t.get("preview", ""),
            "duration": t.get("duration", 0), "deezer": t.get("link", "")}


def find_track(title: str, artist: str) -> dict | None:
    data = deezer("/search", {"q": f'artist:"{artist}" track:"{title}"', "limit": 1}).get("data") or \
        deezer("/search", {"q": f"{artist} {title}", "limit": 1}).get("data")
    return track_out(data[0]) if data else None


def links(title: str, artist: str, deezer_link: str = "") -> list:
    q = f"{title} {artist}"
    out = [("YouTube", f"https://www.youtube.com/results?search_query={quote_plus(q)}"),
           ("Spotify", f"https://open.spotify.com/search/{quote_plus(q)}"),
           ("Pandora", f"https://www.pandora.com/search/{quote_plus(q)}/all"),
           ("Amazon Music", f"https://music.amazon.com/search/{quote_plus(q)}"),
           ("Tidal", f"https://listen.tidal.com/search?q={quote_plus(q)}"),
           ("SoundCloud", f"https://soundcloud.com/search?q={quote_plus(q)}"),
           ("Deezer", deezer_link or f"https://www.deezer.com/search/{quote_plus(q)}")]
    return [{"name": n, "url": u} for n, u in out]


async def rating(key: str, user_id: str) -> dict:
    rows = await db.song_ratings.aggregate([{"$match": {"key": key}}, {"$group": {"_id": None, "avg": {"$avg": "$stars"}, "n": {"$sum": 1}}}]).to_list(1)
    mine = await db.song_ratings.find_one({"key": key, "user_id": user_id}, {"_id": 0, "stars": 1})
    return {"avg": round(rows[0]["avg"], 1) if rows else 0, "count": rows[0]["n"] if rows else 0, "mine": (mine or {}).get("stars", 0)}


@songs_router.get("/info")
async def info(title: str = Query(min_length=1, max_length=200), artist: str = Query(default="", max_length=200),
               profile: dict = Depends(require_completed)):
    t = await run_in_threadpool(find_track, title, artist) or {}
    key = song_key(title, artist)
    return {"key": key, "title": title, "artist": artist, "album": t.get("album", ""), "cover": t.get("cover", ""),
            "preview": t.get("preview", ""), "duration": t.get("duration", 0), "links": links(title, artist, t.get("deezer", "")),
            "rating": await rating(key, profile["user_id"])}


@songs_router.get("/cover")
async def cover(title: str = Query(min_length=1, max_length=200), artist: str = Query(default="", max_length=200),
                profile: dict = Depends(require_completed)):
    t = await run_in_threadpool(find_track, title, artist) or {}
    return {"cover": t.get("cover", "")}


class RateIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    artist: str = Field(default="", max_length=200)
    stars: int = Field(ge=1, le=5)


@songs_router.post("/rate")
async def rate(body: RateIn, profile: dict = Depends(require_level(1))):
    key = song_key(body.title, body.artist)
    await db.song_ratings.update_one({"key": key, "user_id": profile["user_id"]},
                                     {"$set": {"stars": body.stars, "title": body.title, "artist": body.artist}}, upsert=True)
    return await rating(key, profile["user_id"])


@songs_router.get("/search")
async def search(q: str = Query(min_length=1, max_length=120), profile: dict = Depends(require_completed)):
    tracks = (await run_in_threadpool(deezer, "/search", {"q": q, "limit": 20})).get("data") or []
    artists = (await run_in_threadpool(deezer, "/search/artist", {"q": q, "limit": 6})).get("data") or []
    return {"songs": [track_out(t) for t in tracks],
            "artists": [{"name": a["name"], "picture": a.get("picture_xl", "")} for a in artists]}


@songs_router.get("/artist")
async def artist(name: str = Query(min_length=1, max_length=200), profile: dict = Depends(require_completed)):
    found = (await run_in_threadpool(deezer, "/search/artist", {"q": name, "limit": 1})).get("data") or []
    if not found:
        raise HTTPException(status_code=404, detail="We couldn't find that artist.")
    a = found[0]
    top = (await run_in_threadpool(deezer, f"/artist/{a['id']}/top", {"limit": 15})).get("data") or []
    return {"name": a["name"], "picture": a.get("picture_xl", ""), "fans": a.get("nb_fan", 0), "top": [track_out(t) for t in top]}
