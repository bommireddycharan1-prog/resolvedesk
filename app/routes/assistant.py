"""U & ME student-only AI assistant blueprint.

- Strictly restricted to student accounts (USER role).
- Stores ONLY each student's own encrypted provider / API key / model / account ID.
- Chat messages and images are NEVER stored anywhere on the server.
"""

import base64
import re
from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required
from app.extensions import db
from app.models import Category, UserAiSetting
from app.services.ai_assistant_service import (
    ALLOWED_PROVIDERS,
    FALLBACK_MODELS,
    AiAssistantError,
    ask_u_and_me,
    decrypt_api_key,
    encrypt_api_key,
    list_accessible_models,
    mask_api_key,
)

assistant_bp = Blueprint("assistant", __name__, url_prefix="/assistant")

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
DATA_URL_RE = re.compile(r"^data:(image/(?:png|jpeg|jpg|webp|gif));base64,(.+)$", re.DOTALL | re.IGNORECASE)


def _student_only_guard():
    if current_user.is_admin or current_user.is_faculty:
        return jsonify({"error": "U & ME assistant is available for students only."}), 403
    return None


def _get_or_none_setting(user_id: int) -> UserAiSetting | None:
    return UserAiSetting.query.filter_by(user_id=user_id).first()


@assistant_bp.route("/settings", methods=["GET"])
@login_required
def get_settings():
    guard = _student_only_guard()
    if guard:
        return guard

    setting = _get_or_none_setting(current_user.user_id)
    provider = setting.provider if (setting and setting.provider in ALLOWED_PROVIDERS) else "gemini"
    raw_key = decrypt_api_key(setting.api_key_enc) if setting else ""
    model = (setting.model or "") if setting else ""
    account_id = (setting.account_id or "") if setting else ""

    return jsonify(
        {
            "provider": provider,
            "has_key": bool(raw_key),
            "masked_key": mask_api_key(raw_key),
            "model": model or ALLOWED_PROVIDERS[provider]["default_model"],
            "account_id": account_id,
            "providers": [
                {
                    "id": pid,
                    "label": meta["label"],
                    "key_placeholder": meta["key_placeholder"],
                    "requires_account_id": meta["requires_account_id"],
                    "default_model": meta["default_model"],
                }
                for pid, meta in ALLOWED_PROVIDERS.items()
            ],
            "default_models": FALLBACK_MODELS,
        }
    )


@assistant_bp.route("/settings", methods=["POST"])
@login_required
def save_settings():
    guard = _student_only_guard()
    if guard:
        return guard

    data = request.get_json(silent=True) or {}
    provider = str(data.get("provider") or "gemini").strip().lower()
    if provider not in ALLOWED_PROVIDERS:
        return jsonify({"error": "Please select a valid provider (OpenAI, Gemini, NVIDIA, Cloudflare, or Groq)."}), 400

    new_key = str(data.get("api_key") or "").strip()
    clear_key = bool(data.get("clear_key"))
    account_id = str(data.get("account_id") or "").strip()[:100]
    model = str(data.get("model") or "").strip()[:160]

    setting = _get_or_none_setting(current_user.user_id)
    if setting is None:
        setting = UserAiSetting(user_id=current_user.user_id)
        db.session.add(setting)

    setting.provider = provider
    setting.account_id = account_id if provider == "cloudflare" else None
    setting.model = model or ALLOWED_PROVIDERS[provider]["default_model"]

    if clear_key:
        setting.api_key_enc = None
    elif new_key:
        if len(new_key) < 8:
            return jsonify({"error": "API key looks too short. Please enter a valid key."}), 400
        setting.api_key_enc = encrypt_api_key(new_key)

    db.session.commit()
    current_key = decrypt_api_key(setting.api_key_enc)

    return jsonify(
        {
            "ok": True,
            "provider": setting.provider,
            "has_key": bool(current_key),
            "masked_key": mask_api_key(current_key),
            "model": setting.model,
            "account_id": setting.account_id or "",
            "message": "Your personal U & ME settings have been saved." if not clear_key else "Your API key was cleared.",
        }
    )


@assistant_bp.route("/models", methods=["POST"])
@login_required
def load_models():
    guard = _student_only_guard()
    if guard:
        return guard

    data = request.get_json(silent=True) or {}
    provider = str(data.get("provider") or "gemini").strip().lower()
    if provider not in ALLOWED_PROVIDERS:
        return jsonify({"error": "Unsupported AI provider."}), 400

    supplied_key = str(data.get("api_key") or "").strip()
    supplied_account = str(data.get("account_id") or "").strip()

    setting = _get_or_none_setting(current_user.user_id)
    if not supplied_key and setting and setting.provider == provider:
        supplied_key = decrypt_api_key(setting.api_key_enc)
    if not supplied_account and setting and setting.provider == provider:
        supplied_account = setting.account_id or ""

    result = list_accessible_models(provider, supplied_key, supplied_account)
    return jsonify(result)


@assistant_bp.route("/chat", methods=["POST"])
@login_required
def chat():
    guard = _student_only_guard()
    if guard:
        return guard

    data = request.get_json(silent=True) or {}
    setting = _get_or_none_setting(current_user.user_id)

    provider = str(data.get("provider") or (setting.provider if setting else "gemini")).strip().lower()
    if provider not in ALLOWED_PROVIDERS:
        return jsonify({"error": "Unsupported AI provider."}), 400

    supplied_key = str(data.get("api_key") or "").strip()
    if not supplied_key and setting:
        supplied_key = decrypt_api_key(setting.api_key_enc)
    if not supplied_key:
        return jsonify({"error": "Please open U & ME settings (top bar) and save your own API key first."}), 400

    model = str(data.get("model") or (setting.model if setting else "") or ALLOWED_PROVIDERS[provider]["default_model"]).strip()
    account_id = str(data.get("account_id") or (setting.account_id if setting else "") or "").strip()

    raw_messages = data.get("messages") or []
    if not isinstance(raw_messages, list):
        return jsonify({"error": "Invalid message list."}), 400

    cleaned_messages = []
    for item in raw_messages[-12:]:
        if not isinstance(item, dict):
            continue
        role = "assistant" if item.get("role") == "assistant" else "user"
        text = str(item.get("text") or "").strip()[:3000]
        if text:
            cleaned_messages.append({"role": role, "text": text})

    image_b64 = None
    image_mime = None
    image_data_url = str(data.get("image_data_url") or "").strip()
    if image_data_url:
        m = DATA_URL_RE.match(image_data_url)
        if not m:
            return jsonify({"error": "Unsupported image format. Please upload PNG, JPG, WEBP, or GIF."}), 400
        mime = m.group(1).lower()
        if mime == "image/jpg":
            mime = "image/jpeg"
        b64_part = m.group(2).strip()
        try:
            raw_bytes = base64.b64decode(b64_part, validate=True)
        except Exception:
            return jsonify({"error": "Invalid image data."}), 400
        if len(raw_bytes) > MAX_IMAGE_BYTES:
            return jsonify({"error": "Image must be 5 MB or smaller."}), 400
        image_b64 = b64_part
        image_mime = mime
        if not cleaned_messages or cleaned_messages[-1]["role"] != "user":
            cleaned_messages.append({"role": "user", "text": "Please analyze this image and help me draft the complaint."})

    categories_rows = Category.query.filter_by(is_active=True).order_by(Category.category_name.asc()).all()
    categories = [{"id": c.category_id, "name": c.category_name} for c in categories_rows]

    try:
        result = ask_u_and_me(
            provider=provider,
            api_key=supplied_key,
            model=model,
            account_id=account_id,
            messages=cleaned_messages,
            categories=categories,
            image_b64=image_b64,
            image_mime=image_mime,
        )
        return jsonify(result)
    except AiAssistantError as exc:
        return jsonify({"error": str(exc)}), 502
