import re
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

try:
    from backend.deps import db, plan_level, require_completed, require_level
except ModuleNotFoundError:
    from deps import db, plan_level, require_completed, require_level

messages_router = APIRouter(prefix="/api")
PRO = require_level(2)


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def thread_id(a: str, b: str) -> str:
    return ":".join(sorted([a, b]))


async def find_user(username: str) -> dict:
    doc = await db.profiles.find_one({"username_lower": username.strip().lstrip("@").lower(), "completed": True},
                                     {"_id": 0, "user_id": 1, "username": 1, "photo_path": 1})
    if not doc:
        raise HTTPException(status_code=404, detail="We couldn't find that listener.")
    return doc


def msg_out(m: dict, me: str) -> dict:
    return {"id": m["id"], "text": m["text"], "created_at": m["created_at"], "mine": m["from_id"] == me}


@messages_router.get("/messages/users")
async def search_users(q: str = Query(min_length=1, max_length=40), profile: dict = Depends(PRO)):
    rx = "^" + re.escape(q.strip().lstrip("@").lower())
    docs = await db.profiles.find({"username_lower": {"$regex": rx}, "completed": True, "user_id": {"$ne": profile["user_id"]}},
                                  {"_id": 0, "user_id": 1, "username": 1, "photo_path": 1}).limit(8).to_list(8)
    return [{"username": d["username"], "has_photo": bool(d.get("photo_path"))} for d in docs]


@messages_router.get("/messages/threads")
async def threads(profile: dict = Depends(PRO)):
    me = profile["user_id"]
    rows = await db.messages.aggregate([
        {"$match": {"$or": [{"from_id": me}, {"to_id": me}]}},
        {"$sort": {"created_at": -1}},
        {"$group": {"_id": "$thread_id", "last": {"$first": "$$ROOT"},
                    "unread": {"$sum": {"$cond": [{"$and": [{"$eq": ["$to_id", me]}, {"$eq": ["$read", False]}]}, 1, 0]}}}},
        {"$sort": {"last.created_at": -1}}, {"$limit": 50},
    ]).to_list(50)
    others = [r["last"]["to_id"] if r["last"]["from_id"] == me else r["last"]["from_id"] for r in rows]
    names = {d["user_id"]: d async for d in db.profiles.find({"user_id": {"$in": others}}, {"_id": 0, "user_id": 1, "username": 1, "photo_path": 1})}
    return [{"username": names.get(o, {}).get("username", "Former listener"), "has_photo": bool(names.get(o, {}).get("photo_path")),
             "last": msg_out(r["last"], me), "unread": r["unread"]} for r, o in zip(rows, others) if o in names]


@messages_router.get("/messages/unread")
async def unread(profile: dict = Depends(require_completed)):
    if plan_level(profile) < 2:
        return {"count": 0}
    return {"count": await db.messages.count_documents({"to_id": profile["user_id"], "read": False})}


@messages_router.get("/messages/with/{username}")
async def conversation(username: str, profile: dict = Depends(PRO)):
    other = await find_user(username)
    tid = thread_id(profile["user_id"], other["user_id"])
    await db.messages.update_many({"thread_id": tid, "to_id": profile["user_id"], "read": False}, {"$set": {"read": True}})
    docs = await db.messages.find({"thread_id": tid}, {"_id": 0}).sort("created_at", -1).limit(200).to_list(200)
    return {"username": other["username"], "has_photo": bool(other.get("photo_path")),
            "messages": [msg_out(m, profile["user_id"]) for m in reversed(docs)]}


@messages_router.post("/messages/with/{username}")
async def send(username: str, body: MessageIn, profile: dict = Depends(PRO)):
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Write a message first.")
    other = await find_user(username)
    if other["user_id"] == profile["user_id"]:
        raise HTTPException(status_code=400, detail="You can't message yourself.")
    doc = {"id": str(uuid.uuid4()), "thread_id": thread_id(profile["user_id"], other["user_id"]), "from_id": profile["user_id"],
           "to_id": other["user_id"], "text": text, "read": False, "created_at": now_iso()}
    await db.messages.insert_one(doc)
    return msg_out(doc, profile["user_id"])


@messages_router.get("/me/comment-replies")
async def comment_replies(profile: dict = Depends(PRO)):
    docs = await db.comments.find({"parent_user_id": profile["user_id"], "status": "approved"},
                                  {"_id": 0, "id": 1, "display_name": 1, "message": 1, "created_at": 1, "parent_id": 1}).sort("created_at", -1).to_list(50)
    parents = {d["id"]: d["message"] async for d in db.comments.find({"id": {"$in": [x["parent_id"] for x in docs]}}, {"_id": 0, "id": 1, "message": 1})}
    return [{**d, "your_comment": parents.get(d["parent_id"], "")} for d in docs]


@messages_router.get("/users/{username}/photo")
async def user_photo(username: str, profile: dict = Depends(require_completed)):
    try:
        from backend.storage import get_object
    except ModuleNotFoundError:
        from storage import get_object
    from fastapi import Response
    from starlette.concurrency import run_in_threadpool
    doc = await db.profiles.find_one({"username_lower": username.lower()}, {"_id": 0, "photo_path": 1, "photo_type": 1})
    if not doc or not doc.get("photo_path"):
        raise HTTPException(status_code=404, detail="No photo")
    data, ctype = await run_in_threadpool(get_object, doc["photo_path"])
    return Response(content=data, media_type=doc.get("photo_type", ctype), headers={"Cache-Control": "private, max-age=300"})
