# Iteration 7: private messages, comment replies, user photo, plan gating
import json
import os
import subprocess
import uuid

import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
API = f"{BASE_URL}/api"


def _token(email):
    out = subprocess.check_output(["/root/.venv/bin/python", "/app/scripts/clerk_test_user.py", email])
    return json.loads(out)["token"]


def _mongo(js):
    subprocess.check_call(["mongosh", "newmusiq", "--quiet", "--eval", js])


@pytest.fixture(scope="module")
def alex():
    s = requests.Session()
    s.headers["Authorization"] = "Bearer " + _token("listener+clerk_test@example.com")
    return s


@pytest.fixture(scope="module")
def newbie():
    s = requests.Session()
    s.headers["Authorization"] = "Bearer " + _token("newbie+clerk_test@example.com")
    return s


@pytest.fixture(scope="module")
def created_message_ids():
    ids = []
    yield ids
    if ids:
        _mongo(f"db.messages.deleteMany({{id: {{$in: {json.dumps(ids)}}}}})")


@pytest.fixture(scope="module")
def created_comment_ids():
    ids = []
    yield ids
    if ids:
        _mongo(f"db.comments.deleteMany({{id: {{$in: {json.dumps(ids)}}}}})")


# Auth gating
class TestAuthGate:
    @pytest.mark.parametrize("path", ["/messages/threads", "/messages/users?q=new", "/messages/with/newbie", "/messages/unread", "/me/comment-replies"])
    def test_requires_token(self, path):
        assert requests.get(API + path).status_code == 401


# Messaging flow
class TestMessages:
    def test_user_search(self, alex):
        r = alex.get(API + "/messages/users", params={"q": "new"})
        assert r.status_code == 200
        names = [u["username"] for u in r.json()]
        assert "newbie" in names and "alexmorgan" not in names

    def test_user_search_excludes_self(self, alex):
        r = alex.get(API + "/messages/users", params={"q": "alex"})
        assert r.status_code == 200
        assert all(u["username"] != "alexmorgan" for u in r.json())

    def test_send_and_read_flow(self, alex, newbie, created_message_ids):
        text = f"TEST_msg {uuid.uuid4().hex[:6]}"
        before = newbie.get(API + "/messages/unread").json()["count"]
        r = alex.post(API + "/messages/with/newbie", json={"text": text})
        assert r.status_code == 200
        m = r.json()
        created_message_ids.append(m["id"])
        assert m["text"] == text and m["mine"] is True
        # alex sees it in conversation
        conv = alex.get(API + "/messages/with/newbie").json()
        assert conv["username"] == "newbie" and conv["messages"][-1]["text"] == text
        # unread for newbie increments
        assert newbie.get(API + "/messages/unread").json()["count"] == before + 1
        th = newbie.get(API + "/messages/threads").json()
        t = next(t for t in th if t["username"] == "alexmorgan")
        assert t["unread"] >= 1 and t["last"]["text"] == text and t["last"]["mine"] is False
        # newbie opens convo -> read
        conv2 = newbie.get(API + "/messages/with/alexmorgan").json()
        assert conv2["messages"][-1]["mine"] is False
        assert newbie.get(API + "/messages/unread").json()["count"] == 0

    def test_send_validation(self, alex):
        assert alex.post(API + "/messages/with/newbie", json={"text": ""}).status_code == 422
        assert alex.post(API + "/messages/with/newbie", json={"text": "   "}).status_code == 400
        assert alex.post(API + "/messages/with/newbie", json={"text": "x" * 1001}).status_code == 422
        assert alex.post(API + "/messages/with/alexmorgan", json={"text": "hi"}).status_code == 400
        assert alex.post(API + "/messages/with/nosuchuser_zz", json={"text": "hi"}).status_code == 404

    def test_user_photo_404_or_image(self, alex):
        r = alex.get(API + "/users/newbie/photo")
        assert r.status_code in (200, 404)
        assert alex.get(API + "/users/nosuchuser_zz/photo").status_code == 404


# Comment replies
class TestReplies:
    def test_reply_unknown_parent_404(self, newbie):
        r = newbie.post(API + "/comments", json={"message": "TEST_reply", "parent_id": "nope-" + uuid.uuid4().hex})
        assert r.status_code == 404

    def test_reply_to_approved(self, alex, newbie, created_comment_ids):
        parent = "844b0588-6761-4f66-b368-2d75a2525eb8"
        r = newbie.post(API + "/comments", json={"message": "TEST_reply ok", "parent_id": parent})
        assert r.status_code == 200, r.text
        d = r.json()
        created_comment_ids.append(d["id"])
        assert d["parent_id"] == parent and d["reply_to"] == "alexmorgan"
        # pending reply not in alex's replies
        reps = alex.get(API + "/me/comment-replies").json()
        assert all(x["id"] != d["id"] for x in reps)
        assert any(x["display_name"] == "newbie" and x["your_comment"] for x in reps)

    def test_reply_to_pending_parent_404(self, newbie, created_comment_ids):
        r = newbie.post(API + "/comments", json={"message": "TEST_parent pending"})
        assert r.status_code == 200
        pid = r.json()["id"]
        created_comment_ids.append(pid)
        assert newbie.post(API + "/comments", json={"message": "TEST_x", "parent_id": pid}).status_code == 404


# Standard plan gating (temporarily sets newbie to standard, restores pro)
class TestStandardGate:
    def test_standard_forbidden(self, newbie):
        _mongo('db.profiles.updateOne({username_lower:"newbie"},{$set:{plan:"standard"}})')
        try:
            for p in ["/messages/threads", "/messages/users?q=al", "/messages/with/alexmorgan", "/me/comment-replies"]:
                assert newbie.get(API + p).status_code == 403, p
            assert newbie.post(API + "/messages/with/alexmorgan", json={"text": "hi"}).status_code == 403
            u = newbie.get(API + "/messages/unread")
            assert u.status_code == 200 and u.json()["count"] == 0
        finally:
            _mongo('db.profiles.updateOne({username_lower:"newbie"},{$set:{plan:"pro"}})')
