"""Tests for the student-only U & ME AI assistant."""

from unittest.mock import patch
from app.extensions import db
from app.models import Category, Department, User, UserAiSetting
from app.services.ai_assistant_service import _extract_draft, decrypt_api_key


def _make_user(email, role="USER", dept_id=None, approved=True):
    u = User(
        full_name=email.split("@")[0].title(),
        email=email,
        role=role,
        department_id=dept_id,
        is_active=True,
        is_faculty_approved=approved,
        email_verified=True,
        session_version=1,
    )
    u.set_password("StrongPass1")
    db.session.add(u)
    db.session.commit()
    return u


def _login(client, email, password="StrongPass1"):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=True)


def test_student_sees_u_and_me_bubble_and_faculty_blocked(client, app):
    with app.app_context():
        dept = Department.query.first()
        _make_user("student1@sasi.ac.in", role="USER", dept_id=dept.department_id)
        _make_user("fac1@sasi.ac.in", role="FACULTY", dept_id=dept.department_id, approved=True)

    _login(client, "student1@sasi.ac.in")
    page = client.get("/complaints/new")
    assert page.status_code == 200
    assert b"umeBubble" in page.data
    assert b"U &amp; ME" in page.data or b"U & ME" in page.data
    client.post("/logout")

    _login(client, "fac1@sasi.ac.in")
    assert client.get("/assistant/settings").status_code == 403
    assert client.post("/assistant/chat", json={"messages": [{"role": "user", "text": "hi"}]}).status_code == 403


def test_per_student_keys_isolated_and_encrypted(client, app):
    with app.app_context():
        dept = Department.query.first()
        s1 = _make_user("alice@sasi.ac.in", role="USER", dept_id=dept.department_id)
        s2 = _make_user("bob@sasi.ac.in", role="USER", dept_id=dept.department_id)
        s1_id, s2_id = s1.user_id, s2.user_id

    # Alice saves her Gemini key
    _login(client, "alice@sasi.ac.in")
    resp = client.post(
        "/assistant/settings",
        json={"provider": "gemini", "api_key": "AIzaAliceSecretKey1234", "model": "gemini-2.0-flash"},
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["has_key"] is True
    assert "AIzaAliceSecretKey1234" not in str(data)  # never returned in plaintext
    assert data["masked_key"].endswith("1234")

    # Invalid provider rejected
    bad = client.post("/assistant/settings", json={"provider": "unknown_ai", "api_key": "1234567890"})
    assert bad.status_code == 400
    client.post("/logout")

    # Bob logs in — must NOT see Alice's key
    _login(client, "bob@sasi.ac.in")
    bob_settings = client.get("/assistant/settings").get_json()
    assert bob_settings["has_key"] is False
    assert bob_settings["masked_key"] == ""
    assert {p["id"] for p in bob_settings["providers"]} == {"openai", "gemini", "nvidia", "cloudflare", "groq"}

    # Bob saves his own Groq key
    resp2 = client.post(
        "/assistant/settings",
        json={"provider": "groq", "api_key": "gsk_BobPrivateKey9999", "model": "llama-3.3-70b-versatile"},
    )
    assert resp2.status_code == 200
    assert resp2.get_json()["provider"] == "groq"

    # Verify DB stores encrypted values and strictly separate rows
    with app.app_context():
        a_row = UserAiSetting.query.filter_by(user_id=s1_id).first()
        b_row = UserAiSetting.query.filter_by(user_id=s2_id).first()
        assert a_row.api_key_enc != "AIzaAliceSecretKey1234"
        assert b_row.api_key_enc != "gsk_BobPrivateKey9999"
        assert decrypt_api_key(a_row.api_key_enc) == "AIzaAliceSecretKey1234"
        assert decrypt_api_key(b_row.api_key_enc) == "gsk_BobPrivateKey9999"


def test_draft_extraction_and_chat_endpoint(client, app):
    with app.app_context():
        dept = Department.query.first()
        _make_user("charan@sasi.ac.in", role="USER", dept_id=dept.department_id)
        cats = [{"id": c.category_id, "name": c.category_name} for c in Category.query.all()]
        target_cat = cats[0]["name"]

    sample = (
        "Sure! Here is a clear complaint draft for you:\n"
        "```complaint_draft\n"
        f'{{"title": "Broken projector in seminar hall", "category": "{target_cat}", '
        '"priority": "High", "description": "The projector in the 2nd floor seminar hall is not turning on since morning."}\n'
        "```"
    )
    reply, draft = _extract_draft(sample, cats)
    assert "```" not in reply
    assert draft is not None
    assert draft["category_id"] == cats[0]["id"]
    assert draft["priority"] == "High"

    _login(client, "charan@sasi.ac.in")
    client.post("/assistant/settings", json={"provider": "gemini", "api_key": "AIzaTestKey12345678", "model": "gemini-2.0-flash"})
    with patch("app.routes.assistant.ask_u_and_me") as mock_ask:
        mock_ask.return_value = {"reply": reply, "draft": draft, "model": "gemini-2.0-flash", "provider": "gemini"}
        res = client.post(
            "/assistant/chat",
            json={"messages": [{"role": "user", "text": "projector broken in seminar hall"}]},
        )
        assert res.status_code == 200
        body = res.get_json()
        assert body["draft"]["title"] == "Broken projector in seminar hall"
        assert body["draft"]["category_id"] == cats[0]["id"]


def test_models_require_key_and_nvidia_returns_all_categorized(client, app):
    with app.app_context():
        dept = Department.query.first()
        _make_user("nvidia_student@sasi.ac.in", role="USER", dept_id=dept.department_id)

    _login(client, "nvidia_student@sasi.ac.in")

    # Without a key, no models are returned directly
    empty = client.post("/assistant/models", json={"provider": "nvidia", "api_key": ""}).get_json()
    assert empty["models"] == []
    assert empty["source"] == "none"

    # With a key, ALL NVIDIA models are returned and categorized into vision/chat
    mock_nvidia_resp = {
        "data": [
            {"id": "nvidia/llama-3.1-nemotron-70b-instruct"},
            {"id": "meta/llama-3.2-11b-vision-instruct"},
            {"id": "custom/any-new-model-v2"},
            {"id": "microsoft/phi-4-multimodal-instruct"},
        ]
    }
    with patch("app.services.ai_assistant_service._http_json", return_value=mock_nvidia_resp):
        res = client.post("/assistant/models", json={"provider": "nvidia", "api_key": "nvapi-testkey12345"})
        assert res.status_code == 200
        body = res.get_json()
        assert body["source"] == "live"
        assert body["counts"] == {"all": 4, "vision": 2, "chat": 2}
        ids = {m["id"] for m in body["models"]}
        assert "custom/any-new-model-v2" in ids
