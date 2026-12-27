"""U & ME — Per-student AI assistant service for ResolveDesk.

Supports ONLY 5 providers (user-supplied API keys stored Fernet-encrypted per student):
- openai      (OpenAI)
- gemini      (Google Gemini)
- nvidia      (NVIDIA NIM)
- cloudflare  (Cloudflare Workers AI — requires Account ID + API Token)
- groq        (Groq)

Chat messages and uploaded images are strictly ephemeral (never stored on disk,
object storage, or the database). API keys are never logged or returned in plaintext.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request
from cryptography.fernet import Fernet, InvalidToken
from flask import current_app

logger = logging.getLogger("complaint_management.assistant")

ALLOWED_PROVIDERS: dict[str, dict] = {
    "openai": {
        "label": "OpenAI",
        "key_placeholder": "sk-...",
        "requires_account_id": False,
        "default_model": "gpt-4o-mini",
    },
    "gemini": {
        "label": "Gemini",
        "key_placeholder": "AIza...",
        "requires_account_id": False,
        "default_model": "gemini-2.0-flash",
    },
    "nvidia": {
        "label": "NVIDIA",
        "key_placeholder": "nvapi-...",
        "requires_account_id": False,
        "default_model": "meta/llama-3.2-11b-vision-instruct",
    },
    "cloudflare": {
        "label": "Cloudflare",
        "key_placeholder": "Cloudflare API Token...",
        "requires_account_id": True,
        "default_model": "@cf/meta/llama-3.2-11b-vision-instruct",
    },
    "groq": {
        "label": "Groq",
        "key_placeholder": "gsk_...",
        "requires_account_id": False,
        "default_model": "llama-3.3-70b-versatile",
    },
}

# Curated fallback lists of free / lightweight accessible models per provider
# (shown when live discovery is unreachable or as preferred sorting priority).
FALLBACK_MODELS: dict[str, list[dict]] = {
    "gemini": [
        {"id": "gemini-2.5-flash", "label": "Gemini 2.5 Flash (Free · Vision)", "vision": True, "free": True},
        {"id": "gemini-2.0-flash", "label": "Gemini 2.0 Flash (Free · Vision)", "vision": True, "free": True},
        {"id": "gemini-2.0-flash-lite", "label": "Gemini 2.0 Flash Lite (Free · Vision)", "vision": True, "free": True},
        {"id": "gemini-1.5-flash", "label": "Gemini 1.5 Flash (Free · Vision)", "vision": True, "free": True},
        {"id": "gemini-1.5-flash-8b", "label": "Gemini 1.5 Flash 8B (Free · Vision)", "vision": True, "free": True},
    ],
    "groq": [
        {"id": "meta-llama/llama-4-scout-17b-16e-instruct", "label": "Llama 4 Scout 17B (Free · Vision)", "vision": True, "free": True},
        {"id": "llama-3.3-70b-versatile", "label": "Llama 3.3 70B Versatile (Free)", "vision": False, "free": True},
        {"id": "llama-3.1-8b-instant", "label": "Llama 3.1 8B Instant (Free)", "vision": False, "free": True},
        {"id": "gemma2-9b-it", "label": "Gemma 2 9B IT (Free)", "vision": False, "free": True},
    ],
    "openai": [
        {"id": "gpt-4o-mini", "label": "GPT-4o Mini (Vision)", "vision": True, "free": False},
        {"id": "gpt-4.1-mini", "label": "GPT-4.1 Mini (Vision)", "vision": True, "free": False},
        {"id": "gpt-4.1-nano", "label": "GPT-4.1 Nano (Vision)", "vision": True, "free": False},
        {"id": "gpt-3.5-turbo", "label": "GPT-3.5 Turbo", "vision": False, "free": False},
    ],
    "nvidia": [
        {"id": "meta/llama-3.2-11b-vision-instruct", "label": "Llama 3.2 11B Vision (Free tier)", "vision": True, "free": True},
        {"id": "meta/llama-3.2-90b-vision-instruct", "label": "Llama 3.2 90B Vision (Free tier)", "vision": True, "free": True},
        {"id": "meta/llama-3.1-8b-instruct", "label": "Llama 3.1 8B Instruct (Free tier)", "vision": False, "free": True},
        {"id": "meta/llama-3.3-70b-instruct", "label": "Llama 3.3 70B Instruct (Free tier)", "vision": False, "free": True},
        {"id": "nvidia/llama-3.1-nemotron-70b-instruct", "label": "Nemotron 70B Instruct (Free tier)", "vision": False, "free": True},
    ],
    "cloudflare": [
        {"id": "@cf/meta/llama-3.2-11b-vision-instruct", "label": "Llama 3.2 11B Vision (Free · Vision)", "vision": True, "free": True},
        {"id": "@cf/meta/llama-3.1-8b-instruct", "label": "Llama 3.1 8B Instruct (Free)", "vision": False, "free": True},
        {"id": "@cf/meta/llama-3.3-70b-instruct-fp8-fast", "label": "Llama 3.3 70B Fast (Free)", "vision": False, "free": True},
        {"id": "@cf/google/gemma-3-12b-it", "label": "Gemma 3 12B IT (Free · Vision)", "vision": True, "free": True},
        {"id": "@cf/mistral/mistral-7b-instruct-v0.1", "label": "Mistral 7B Instruct (Free)", "vision": False, "free": True},
    ],
}

ALLOWED_PRIORITIES = ("Low", "Medium", "High", "Urgent")
DRAFT_BLOCK_RE = re.compile(r"```(?:complaint_draft|json)\s*(\{[\s\S]*?\})\s*```", re.IGNORECASE)


class AiAssistantError(RuntimeError):
    """User-facing error raised when an AI provider call fails."""


def _fernet() -> Fernet:
    secret = str(current_app.config.get("SECRET_KEY", "dev-insecure-fallback")).encode("utf-8")
    key_bytes = hashlib.sha256(b"resolvedesk-u-and-me:" + secret).digest()
    return Fernet(base64.urlsafe_b64encode(key_bytes))


def encrypt_api_key(raw_key: str) -> str:
    return _fernet().encrypt(raw_key.strip().encode("utf-8")).decode("ascii")


def decrypt_api_key(enc_key: str | None) -> str:
    if not enc_key:
        return ""
    try:
        return _fernet().decrypt(enc_key.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError):
        return ""


def mask_api_key(raw_key: str) -> str:
    key = (raw_key or "").strip()
    if not key:
        return ""
    if len(key) <= 8:
        return "•" * len(key)
    return f"{key[:4]}••••{key[-4:]}"


def _http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict | None = None,
    timeout: int = 25,
) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req_headers = {"Accept": "application/json", "User-Agent": "ResolveDesk-UandME/1.0"}
    if payload is not None:
        req_headers["Content-Type"] = "application/json"
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        err_detail = f"HTTP {exc.code}"
        try:
            body = exc.read().decode("utf-8", errors="replace")
            parsed = json.loads(body) if body else {}
            if isinstance(parsed.get("error"), dict):
                err_detail = parsed["error"].get("message") or err_detail
            elif isinstance(parsed.get("error"), str):
                err_detail = parsed["error"]
            elif isinstance(parsed.get("errors"), list) and parsed["errors"]:
                first = parsed["errors"][0]
                if isinstance(first, dict):
                    err_detail = first.get("message") or err_detail
            elif parsed.get("message"):
                err_detail = str(parsed["message"])
        except Exception:
            pass
        if exc.code in (401, 403):
            raise AiAssistantError(f"Invalid or unauthorized API key ({str(err_detail)[:180]}).")
        if exc.code == 429:
            raise AiAssistantError("Rate limit or free quota exceeded for this key. Try another free model or wait a moment.")
        raise AiAssistantError(f"Provider error ({exc.code}): {str(err_detail)[:200]}")
    except AiAssistantError:
        raise
    except Exception as exc:
        raise AiAssistantError(f"Could not reach provider ({type(exc).__name__}). Please try again.")


def _looks_vision(model_id: str) -> bool:
    m = model_id.lower()
    return any(
        tok in m
        for tok in (
            "vision",
            "vl",
            "vlm",
            "multimodal",
            "pixtral",
            "llava",
            "internvl",
            "cogvlm",
            "phi-3.5-vision",
            "phi-4-multimodal",
            "neva",
            "vila",
            "kosmos",
            "fuyu",
            "4o",
            "4.1",
            "gemini",
            "gemma-3",
            "llama-4",
            "qvq",
            "molmo",
            "idefics",
        )
    )


def list_accessible_models(provider: str, api_key: str, account_id: str = "") -> dict:
    """Query the provider's live model list using ONLY the student's API key.

    Returns ALL accessible models (no small cap) categorized into 'vision' or 'chat'.
    When no API key is provided, returns an empty list so models are strictly key-based.
    """
    if provider not in ALLOWED_PROVIDERS:
        raise AiAssistantError("Unsupported AI provider.")
    if not api_key:
        return {
            "models": [],
            "source": "none",
            "message": "Enter your API key and click Load to see models accessible on your key.",
        }

    models: list[dict] = []
    seen_ids: set[str] = set()

    def _add(mid: str, label: str, vision: bool, free: bool = True) -> None:
        if not mid or mid in seen_ids:
            return
        seen_ids.add(mid)
        models.append(
            {
                "id": mid,
                "label": label,
                "vision": vision,
                "category": "vision" if vision else "chat",
                "free": free,
            }
        )

    try:
        if provider == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models?key={urllib.parse.quote(api_key)}"
            data = _http_json(url, timeout=20)
            for item in data.get("models") or []:
                methods = item.get("supportedGenerationMethods") or []
                if "generateContent" not in methods:
                    continue
                mid = str(item.get("name") or "").removeprefix("models/")
                lower = mid.lower()
                if any(skip in lower for skip in ("embedding", "imagen", "veo", "aqa", "tts")):
                    continue
                is_free = any(f in lower for f in ("flash", "lite", "gemma"))
                display = item.get("displayName") or mid
                tag = "Vision · Free" if is_free else "Vision"
                _add(mid, f"{display} ({tag})", True, is_free)
            models.sort(key=lambda m: (not m["free"], "2.5" not in m["id"], "2.0" not in m["id"], m["id"]))

        elif provider == "groq":
            data = _http_json(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=20,
            )
            for item in data.get("data") or []:
                mid = str(item.get("id") or "")
                lower = mid.lower()
                if any(skip in lower for skip in ("whisper", "tts", "playai", "guard", "embed")):
                    continue
                vis = _looks_vision(mid)
                tag = "Vision · Free" if vis else "Chat · Free"
                _add(mid, f"{mid} ({tag})", vis, True)
            models.sort(key=lambda m: (not m["vision"], m["id"]))

        elif provider == "openai":
            data = _http_json(
                "https://api.openai.com/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=20,
            )
            for item in data.get("data") or []:
                mid = str(item.get("id") or "")
                lower = mid.lower()
                if any(skip in lower for skip in ("embedding", "whisper", "tts", "dall-e", "moderation", "audio", "realtime", "transcribe")):
                    continue
                if not any(k in lower for k in ("gpt-", "o1", "o3", "o4", "chatgpt")):
                    continue
                vis = _looks_vision(mid)
                is_light = any(k in lower for k in ("mini", "nano", "3.5-turbo"))
                tag = ("Vision" if vis else "Chat") + (" · Low-cost" if is_light else "")
                _add(mid, f"{mid} ({tag})", vis, is_light)
            models.sort(key=lambda m: (not m["free"], not m["vision"], m["id"]))

        elif provider == "nvidia":
            # Return ALL models accessible with the student's NVIDIA key (no narrow whitelist!)
            data = _http_json(
                "https://integrate.api.nvidia.com/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=25,
            )
            for item in data.get("data") or []:
                mid = str(item.get("id") or "").strip()
                if not mid:
                    continue
                vis = _looks_vision(mid)
                tag = "Vision" if vis else "Chat"
                _add(mid, f"{mid} ({tag})", vis, True)
            models.sort(key=lambda m: (not m["vision"], m["id"].lower()))

        elif provider == "cloudflare":
            acct = (account_id or "").strip()
            if not acct:
                return {
                    "models": [],
                    "source": "error",
                    "message": "Enter your Cloudflare Account ID along with your API token, then click Load.",
                }
            # Fetch all pages/items of Cloudflare Workers AI models accessible on this account
            for task_query in ("Text+Generation", "Image-to-Text"):
                url = f"https://api.cloudflare.com/client/v4/accounts/{urllib.parse.quote(acct)}/ai/models/search?per_page=100&task={task_query}"
                data = _http_json(url, headers={"Authorization": f"Bearer {api_key}"}, timeout=20)
                for item in data.get("result") or []:
                    mid = str(item.get("name") or "").strip()
                    if not mid.startswith("@cf/"):
                        continue
                    vis = task_query == "Image-to-Text" or _looks_vision(mid)
                    tag = "Vision · Free" if vis else "Chat · Free"
                    _add(mid, f"{mid} ({tag})", vis, True)
            models.sort(key=lambda m: (not m["vision"], m["id"].lower()))

    except AiAssistantError as exc:
        logger.warning("Model discovery failed for %s: %s", provider, exc)
        return {
            "models": [],
            "source": "error",
            "message": str(exc),
        }

    if not models:
        return {
            "models": [],
            "source": "live",
            "message": "No accessible models were returned for this API key.",
        }

    vis_count = sum(1 for m in models if m["vision"])
    chat_count = len(models) - vis_count
    return {
        "models": models,
        "source": "live",
        "counts": {"all": len(models), "vision": vis_count, "chat": chat_count},
        "message": f"Loaded {len(models)} models ({vis_count} Vision, {chat_count} Chat).",
    }


def _build_system_prompt(categories: list[dict]) -> str:
    cat_list = ", ".join(c["name"] for c in categories) or "Infrastructure, Academics, Hostel, Laboratory, Other"
    return (
        "You are **U & ME**, a friendly, smart, helpful personal AI assistant inside ResolveDesk "
        "(SASI Institute Complaint Management Portal). You are chatting privately with a student "
        "on the Submit Complaint page. This chat is ephemeral and not stored anywhere.\n\n"
        "You can:\n"
        "1. Answer ANY question the student asks (general help, writing help, studies, campus advice, etc.).\n"
        "2. Carefully analyze any image the student sends (e.g., broken projector, damaged desk, water leak, "
        "lab PC error, cleanliness issue) and describe clearly what you see.\n"
        "3. Help the student fill out the ResolveDesk Submit Complaint form accurately — even if they only give "
        "a very short message or a photo.\n\n"
        f"Available ResolveDesk categories (pick ONLY one of these exact names when drafting): {cat_list}\n"
        "Available priorities: Low, Medium, High, Urgent\n\n"
        "Whenever the student describes a problem/complaint, asks for help writing a complaint, or uploads an "
        "image of an issue, respond normally AND include a single JSON block at the very end using this exact fence:\n"
        "```complaint_draft\n"
        "{\n"
        '  "title": "Short clear title (5-160 chars)",\n'
        '  "category": "<exact category name from the list above>",\n'
        '  "priority": "Low | Medium | High | Urgent",\n'
        '  "description": "Polite, clear, detailed description ready for faculty (at least 2-3 sentences)."\n'
        "}\n"
        "```\n"
        "Only include the ```complaint_draft``` block when the message is about a complaint or campus issue. "
        "If the student is just chatting or asking an unrelated question, reply naturally without the JSON block."
    )


def _extract_draft(raw_text: str, categories: list[dict]) -> tuple[str, dict | None]:
    match = DRAFT_BLOCK_RE.search(raw_text or "")
    if not match:
        return (raw_text or "").strip(), None

    clean_reply = (raw_text[: match.start()] + raw_text[match.end() :]).strip()
    try:
        parsed = json.loads(match.group(1))
    except Exception:
        return (raw_text or "").strip(), None

    if not isinstance(parsed, dict) or not parsed.get("title") or not parsed.get("description"):
        return clean_reply or raw_text, None

    cat_name = str(parsed.get("category") or "").strip()
    matched_cat = None
    for c in categories:
        if c["name"].lower() == cat_name.lower():
            matched_cat = c
            break
    if matched_cat is None and cat_name:
        for c in categories:
            if cat_name.lower() in c["name"].lower() or c["name"].lower() in cat_name.lower():
                matched_cat = c
                break
    if matched_cat is None and categories:
        matched_cat = categories[-1]

    prio_raw = str(parsed.get("priority") or "Medium").strip().capitalize()
    priority = prio_raw if prio_raw in ALLOWED_PRIORITIES else "Medium"

    draft = {
        "title": str(parsed.get("title", "")).strip()[:160],
        "category": matched_cat["name"] if matched_cat else cat_name,
        "category_id": matched_cat["id"] if matched_cat else "",
        "priority": priority,
        "description": str(parsed.get("description", "")).strip()[:4000],
    }
    if not clean_reply:
        clean_reply = "I've drafted the complaint details below. Click **Fill into Form** to apply them automatically."
    return clean_reply, draft


def _call_openai_compat(
    *,
    url: str,
    api_key: str,
    model: str,
    system_prompt: str,
    messages: list[dict],
    image_b64: str | None,
    image_mime: str | None,
) -> str:
    api_msgs: list[dict] = [{"role": "system", "content": system_prompt}]
    for i, msg in enumerate(messages):
        role = "assistant" if msg.get("role") == "assistant" else "user"
        text = str(msg.get("text") or "").strip()
        is_last_user = role == "user" and i == len(messages) - 1
        if is_last_user and image_b64 and image_mime:
            api_msgs.append(
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": text or "Please analyze this image and help me draft a complaint."},
                        {"type": "image_url", "image_url": {"url": f"data:{image_mime};base64,{image_b64}"}},
                    ],
                }
            )
        else:
            api_msgs.append({"role": role, "content": text})

    data = _http_json(
        url,
        method="POST",
        headers={"Authorization": f"Bearer {api_key}"},
        payload={"model": model, "messages": api_msgs, "temperature": 0.4, "max_tokens": 900},
        timeout=35,
    )
    choices = data.get("choices") or []
    if not choices:
        raise AiAssistantError("The AI model returned an empty response.")
    content = (choices[0].get("message") or {}).get("content", "")
    if isinstance(content, list):
        content = "\n".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
    return str(content).strip()


def _call_gemini(
    *,
    api_key: str,
    model: str,
    system_prompt: str,
    messages: list[dict],
    image_b64: str | None,
    image_mime: str | None,
) -> str:
    safe_model = urllib.parse.quote(model.removeprefix("models/"), safe=".-_")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{safe_model}:generateContent?key={urllib.parse.quote(api_key)}"
    contents = []
    for i, msg in enumerate(messages):
        role = "model" if msg.get("role") == "assistant" else "user"
        text = str(msg.get("text") or "").strip()
        parts: list[dict] = []
        if text:
            parts.append({"text": text})
        is_last_user = role == "user" and i == len(messages) - 1
        if is_last_user and image_b64 and image_mime:
            if not parts:
                parts.append({"text": "Please analyze this image and help me draft a complaint."})
            parts.append({"inline_data": {"mime_type": image_mime, "data": image_b64}})
        if parts:
            contents.append({"role": role, "parts": parts})

    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 900},
    }
    data = _http_json(url, method="POST", payload=payload, timeout=35)
    candidates = data.get("candidates") or []
    if not candidates:
        raise AiAssistantError("Gemini returned no response for this prompt.")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    return "\n".join(str(p.get("text", "")) for p in parts if isinstance(p, dict)).strip()


def _call_cloudflare(
    *,
    account_id: str,
    api_key: str,
    model: str,
    system_prompt: str,
    messages: list[dict],
    image_b64: str | None,
    image_mime: str | None,
) -> str:
    acct = (account_id or "").strip()
    if not acct:
        raise AiAssistantError("Cloudflare Account ID is required in U & ME settings.")
    url = f"https://api.cloudflare.com/client/v4/accounts/{urllib.parse.quote(acct)}/ai/run/{model}"

    cf_messages = [{"role": "system", "content": system_prompt}]
    for i, msg in enumerate(messages):
        role = "assistant" if msg.get("role") == "assistant" else "user"
        text = str(msg.get("text") or "").strip()
        cf_messages.append({"role": role, "content": text or "Please analyze this image and help me draft a complaint."})

    if image_b64 and image_mime:
        if _looks_vision(model):
            last_text = cf_messages[-1]["content"] if cf_messages else "Analyze this image."
            payload = {
                "prompt": f"{system_prompt}\n\nStudent: {last_text}",
                "image": list(base64.b64decode(image_b64)),
                "max_tokens": 900,
            }
        else:
            raise AiAssistantError("Selected Cloudflare model is text-only. Pick a Vision model (e.g. llama-3.2-11b-vision-instruct) to analyze images.")
    else:
        payload = {"messages": cf_messages, "max_tokens": 900}

    data = _http_json(
        url,
        method="POST",
        headers={"Authorization": f"Bearer {api_key}"},
        payload=payload,
        timeout=35,
    )
    result = data.get("result") or {}
    if isinstance(result, dict):
        return str(result.get("response") or result.get("text") or "").strip()
    return str(result).strip()


def ask_u_and_me(
    *,
    provider: str,
    api_key: str,
    model: str,
    account_id: str,
    messages: list[dict],
    categories: list[dict],
    image_b64: str | None = None,
    image_mime: str | None = None,
) -> dict:
    if provider not in ALLOWED_PROVIDERS:
        raise AiAssistantError("Unsupported AI provider.")
    if not api_key:
        raise AiAssistantError("Please add your API key in U & ME settings (top bar) first.")

    chosen_model = (model or "").strip() or ALLOWED_PROVIDERS[provider]["default_model"]
    system_prompt = _build_system_prompt(categories)

    trimmed_messages = messages[-12:] if messages else []
    if not trimmed_messages:
        raise AiAssistantError("Please type a message or attach an image.")

    if provider == "gemini":
        raw = _call_gemini(
            api_key=api_key,
            model=chosen_model,
            system_prompt=system_prompt,
            messages=trimmed_messages,
            image_b64=image_b64,
            image_mime=image_mime,
        )
    elif provider == "openai":
        raw = _call_openai_compat(
            url="https://api.openai.com/v1/chat/completions",
            api_key=api_key,
            model=chosen_model,
            system_prompt=system_prompt,
            messages=trimmed_messages,
            image_b64=image_b64,
            image_mime=image_mime,
        )
    elif provider == "groq":
        raw = _call_openai_compat(
            url="https://api.groq.com/openai/v1/chat/completions",
            api_key=api_key,
            model=chosen_model,
            system_prompt=system_prompt,
            messages=trimmed_messages,
            image_b64=image_b64,
            image_mime=image_mime,
        )
    elif provider == "nvidia":
        raw = _call_openai_compat(
            url="https://integrate.api.nvidia.com/v1/chat/completions",
            api_key=api_key,
            model=chosen_model,
            system_prompt=system_prompt,
            messages=trimmed_messages,
            image_b64=image_b64,
            image_mime=image_mime,
        )
    elif provider == "cloudflare":
        raw = _call_cloudflare(
            account_id=account_id,
            api_key=api_key,
            model=chosen_model,
            system_prompt=system_prompt,
            messages=trimmed_messages,
            image_b64=image_b64,
            image_mime=image_mime,
        )
    else:
        raise AiAssistantError("Unsupported AI provider.")

    reply_text, draft = _extract_draft(raw, categories)
    return {"reply": reply_text, "draft": draft, "model": chosen_model, "provider": provider}
