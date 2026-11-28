"""Per-user API key storage for RegX User Settings.

Keys are encrypted at rest (Fernet) and returned masked on GET.
Used for Cursor / Atlassian Jira / Confluence personal tokens.

Encryption uses a stable key file under data/ so tokens survive backend
restarts even when SECRET_KEY is randomly generated.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import threading
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

ALLOWED_KEY_NAMES = (
    "cursor_api_key",
    "nai_api_key",
    "nai_embed_api_key",
    "atlassian_jira_token",
    "atlassian_confluence_token",
    "gerrit_http_password",
    "sourcegraph_token",
    "flux_username",
    "flux_password",
)

# Non-secret preferences stored plaintext alongside encrypted keys.
ALLOWED_PREFS = ("ai_provider", "nai_model")
AI_PROVIDER_VALUES = ("cursor", "nai")
DEFAULT_AI_PROVIDER = "cursor"
_PREFS_BLOB_KEY = "_prefs"

_LOCK = threading.Lock()
_FERNET = None


def _data_dir() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    data_dir = os.path.join(os.path.dirname(here), "data")
    os.makedirs(data_dir, exist_ok=True)
    return data_dir


def _store_path() -> str:
    override = (os.environ.get("REGX_USER_KEYS_FILE") or "").strip()
    if override:
        parent = os.path.dirname(override)
        if parent:
            os.makedirs(parent, exist_ok=True)
        return override
    return os.path.join(_data_dir(), "user_api_keys.json")


def _fernet_key_path() -> str:
    override = (os.environ.get("REGX_USER_KEYS_FERNET_FILE") or "").strip()
    if override:
        parent = os.path.dirname(override)
        if parent:
            os.makedirs(parent, exist_ok=True)
        return override
    return os.path.join(_data_dir(), "user_api_keys.fernet")


def _fernet():
    """Stable Fernet cipher (persisted file, or env-derived)."""
    global _FERNET
    if _FERNET is not None:
        return _FERNET

    try:
        from cryptography.fernet import Fernet
    except ImportError as exc:
        raise RuntimeError(
            "cryptography package is required for user API key encryption"
        ) from exc

    # 1) Explicit env secret (optional)
    env_secret = (
        os.environ.get("REGX_USER_KEYS_SECRET")
        or os.environ.get("SECRET_KEY")
        or os.environ.get("REGX_SECRET_KEY")
        or ""
    ).strip()

    key_path = _fernet_key_path()
    key_bytes = None

    # 2) Prefer persisted Fernet key so restarts don't invalidate stored tokens
    #    when Flask generates a random SECRET_KEY each boot.
    if os.path.isfile(key_path):
        try:
            with open(key_path, "rb") as fh:
                key_bytes = fh.read().strip()
        except Exception as exc:
            logger.warning("Could not read user-keys fernet file: %s", exc)

    if not key_bytes:
        if env_secret and env_secret != "regx-dev-user-keys-insecure":
            digest = hashlib.sha256(env_secret.encode("utf-8")).digest()
            key_bytes = base64.urlsafe_b64encode(digest)
        else:
            key_bytes = Fernet.generate_key()
        try:
            with open(key_path, "wb") as fh:
                fh.write(key_bytes)
            try:
                os.chmod(key_path, 0o600)
            except OSError:
                pass
            logger.info("Created stable user-keys encryption file at %s", key_path)
        except Exception as exc:
            logger.warning("Could not persist user-keys fernet file: %s", exc)

    _FERNET = Fernet(key_bytes)
    return _FERNET


def _load_raw() -> Dict[str, Any]:
    path = _store_path()
    if not os.path.isfile(path):
        return {"users": {}}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return {"users": {}}
        if not isinstance(data.get("users"), dict):
            data["users"] = {}
        return data
    except Exception as exc:
        logger.error("Failed to load user API keys store: %s", exc)
        return {"users": {}}


def _save_raw(data: Dict[str, Any]) -> None:
    path = _store_path()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, sort_keys=True)
    os.replace(tmp, path)


def _encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def _decrypt(token: str) -> str:
    return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")


def mask_secret(value: str) -> str:
    """Mask a secret for API responses (keeps enough shape for the UI)."""
    if not value:
        return ""
    s = str(value)
    if len(s) <= 8:
        return "****" + s[-2:]
    return s[:4] + "****" + s[-4:]


# Read-only shared service accounts. A User Settings value for the same field
# overrides the env default. Write paths (for example Create ENG) must keep
# calling get_user_key directly and must not use jira_readonly.
SERVICE_ACCOUNT_KEYS = {
    "sourcegraph": ("sourcegraph_token", "SOURCEGRAPH_TOKEN"),
    "confluence": ("atlassian_confluence_token", "CONFLUENCE_TOKEN"),
    "gerrit": ("gerrit_http_password", "GERRIT_HTTP_PASSWORD"),
    "jira_readonly": ("atlassian_jira_token", "JIRA_READONLY_TOKEN"),
}


def resolve_service_token(
    tool: str,
    username: Optional[str] = None,
    explicit: Optional[str] = None,
) -> str:
    """Resolve a read-only tool token: explicit, then user settings, then env."""
    tok = (explicit or "").strip()
    if tok and "****" not in tok:
        return tok
    spec = SERVICE_ACCOUNT_KEYS.get(tool)
    if not spec:
        return ""
    key_name, env_name = spec
    if username:
        saved = (get_user_key(username, key_name) or "").strip()
        if saved:
            return saved
    return (os.environ.get(env_name) or "").strip()


def get_user_key(username: str, key_name: str) -> Optional[str]:
    """Return decrypted key for user, or None."""
    if not username or key_name not in ALLOWED_KEY_NAMES:
        return None
    with _LOCK:
        data = _load_raw()
        user_blob = (data.get("users") or {}).get(str(username).strip().lower()) or {}
        enc = user_blob.get(key_name)
        if not enc:
            return None
        try:
            return _decrypt(enc)
        except Exception as exc:
            logger.warning("Failed to decrypt %s for %s: %s", key_name, username, exc)
            return None


def normalize_ai_provider(value: Optional[str]) -> str:
    """Return a valid AI provider id (`cursor` or `nai`)."""
    raw = str(value or "").strip().lower()
    if raw in ("cursor", "cursor_sdk", "cursor-sdk"):
        return "cursor"
    if raw in ("nai", "nutanix", "nutanix_ai", "enterprise_ai"):
        return "nai"
    return DEFAULT_AI_PROVIDER


def normalize_nai_model(value: Optional[str]) -> str:
    """Return a catalog NAI chat model id, or the default."""
    try:
        from nai_client import DEFAULT_NAI_MODEL, NAI_CHAT_MODELS
    except Exception:
        raw = str(value or "").strip()
        return raw
    raw = str(value or "").strip()
    for mid in NAI_CHAT_MODELS:
        if raw == mid or raw.lower() == mid.lower():
            return mid
    return DEFAULT_NAI_MODEL


def get_user_pref(username: str, pref_name: str, default: Optional[str] = None) -> Optional[str]:
    """Return a plaintext preference for the user."""
    if not username or pref_name not in ALLOWED_PREFS:
        return default
    with _LOCK:
        data = _load_raw()
        user_blob = (data.get("users") or {}).get(str(username).strip().lower()) or {}
        prefs = user_blob.get(_PREFS_BLOB_KEY) or {}
        if not isinstance(prefs, dict):
            return default
        val = prefs.get(pref_name)
        if val is None or str(val).strip() == "":
            return default
        if pref_name == "ai_provider":
            return normalize_ai_provider(val)
        if pref_name == "nai_model":
            return normalize_nai_model(val)
        return str(val).strip()


def get_ai_provider(username: Optional[str] = None) -> str:
    """AI backend for the complete tool: `cursor` (SDK) or `nai`."""
    if not username:
        return DEFAULT_AI_PROVIDER
    return get_user_pref(username, "ai_provider", DEFAULT_AI_PROVIDER) or DEFAULT_AI_PROVIDER


def get_nai_model(username: Optional[str] = None) -> str:
    """Chat model used for every NAI call for this user."""
    from nai_client import DEFAULT_NAI_MODEL

    if not username:
        return DEFAULT_NAI_MODEL
    return get_user_pref(username, "nai_model", DEFAULT_NAI_MODEL) or DEFAULT_NAI_MODEL


def get_user_keys_masked(username: str) -> Dict[str, str]:
    """Return all known keys for user, values masked (empty string if unset)."""
    from nai_client import DEFAULT_NAI_MODEL

    out = {k: "" for k in ALLOWED_KEY_NAMES}
    out["ai_provider"] = DEFAULT_AI_PROVIDER
    out["nai_model"] = DEFAULT_NAI_MODEL
    if not username:
        return out
    with _LOCK:
        data = _load_raw()
        user_blob = (data.get("users") or {}).get(str(username).strip().lower()) or {}
        for key_name in ALLOWED_KEY_NAMES:
            enc = user_blob.get(key_name)
            if not enc:
                continue
            try:
                out[key_name] = mask_secret(_decrypt(enc))
            except Exception:
                # Decrypt failed (e.g. old key) — still show a placeholder so UI
                # knows a value exists and user can re-enter it.
                out[key_name] = "****"
        prefs = user_blob.get(_PREFS_BLOB_KEY) or {}
        if isinstance(prefs, dict) and prefs.get("ai_provider"):
            out["ai_provider"] = normalize_ai_provider(prefs.get("ai_provider"))
        if isinstance(prefs, dict) and prefs.get("nai_model"):
            out["nai_model"] = normalize_nai_model(prefs.get("nai_model"))
    return out


def upsert_user_keys(username: str, keys: Dict[str, str]) -> Dict[str, str]:
    """
    Merge plaintext keys into the store (encrypt). Skips blank / masked values.
    Also accepts preferences ``ai_provider`` (cursor|nai) and ``nai_model``.
    Returns masked view after save.
    """
    if not username:
        raise ValueError("username required")
    uname = str(username).strip().lower()
    to_write = {}
    prefs_to_write = {}
    for key_name, value in (keys or {}).items():
        if key_name in ALLOWED_PREFS:
            if key_name == "ai_provider":
                prefs_to_write[key_name] = normalize_ai_provider(value)
            elif key_name == "nai_model":
                prefs_to_write[key_name] = normalize_nai_model(value)
            elif value is not None and str(value).strip():
                prefs_to_write[key_name] = str(value).strip()
            continue
        if key_name not in ALLOWED_KEY_NAMES:
            continue
        val = str(value or "").strip()
        if not val or "****" in val:
            continue
        # NAI keys are often pasted from curl with a Bearer prefix / quotes.
        if key_name in ("nai_api_key", "nai_embed_api_key"):
            try:
                from nai_client import sanitize_api_key

                val = sanitize_api_key(val) or val
            except Exception:
                if val.lower().startswith("bearer "):
                    val = val[7:].strip()
        to_write[key_name] = val
    if not to_write and not prefs_to_write:
        raise ValueError(
            "No keys to save. Paste a new token or change AI provider / NAI model "
            "(masked values are not re-saved)."
        )

    with _LOCK:
        # Ensure fernet is initialized before write
        _fernet()
        data = _load_raw()
        users = data.setdefault("users", {})
        blob = users.setdefault(uname, {})
        for key_name, val in to_write.items():
            blob[key_name] = _encrypt(val)
        if prefs_to_write:
            prefs = blob.get(_PREFS_BLOB_KEY)
            if not isinstance(prefs, dict):
                prefs = {}
            prefs.update(prefs_to_write)
            blob[_PREFS_BLOB_KEY] = prefs
        _save_raw(data)
    return get_user_keys_masked(uname)


def reset_fernet_cache_for_tests():
    """Test helper: clear cached Fernet instance."""
    global _FERNET
    _FERNET = None


# ---------------------------------------------------------------------------
# Persisted login-credential store
# ---------------------------------------------------------------------------
# The user's LDAP password (captured at login) is cached in-memory in the app
# for downstream JITA basic-auth calls, so entities they create are attributed
# to them (created_by = user) instead of the shared service account. That cache
# is lost on every backend restart. This encrypted, on-disk store lets the
# in-memory cache be rehydrated after a restart so attribution stays reliable.
#
# Stored in a SEPARATE file from API keys, encrypted with the same stable
# Fernet key, with a TTL so stale passwords expire.
import time as _time  # local alias; avoids touching module-level imports

_LOGIN_LOCK = threading.Lock()


def _login_store_path() -> str:
    override = (os.environ.get("REGX_LOGIN_CREDS_FILE") or "").strip()
    if override:
        parent = os.path.dirname(override)
        if parent:
            os.makedirs(parent, exist_ok=True)
        return override
    return os.path.join(_data_dir(), "user_login_creds.json")


def _login_ttl_seconds() -> int:
    try:
        return int(os.environ.get("JWT_EXPIRY_HOURS", "24")) * 3600
    except (TypeError, ValueError):
        return 24 * 3600


def _load_login_raw() -> Dict[str, Any]:
    path = _login_store_path()
    if not os.path.isfile(path):
        return {"users": {}}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict) or not isinstance(data.get("users"), dict):
            return {"users": {}}
        return data
    except Exception as exc:
        logger.error("Failed to load login-creds store: %s", exc)
        return {"users": {}}


def _save_login_raw(data: Dict[str, Any]) -> None:
    path = _login_store_path()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, sort_keys=True)
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def store_login_credential(username: str, password: str) -> None:
    """Persist an encrypted LDAP password + expiry for ``username``."""
    if not username or not password:
        return
    uname = str(username).strip().lower()
    with _LOGIN_LOCK:
        _fernet()  # ensure cipher ready
        data = _load_login_raw()
        users = data.setdefault("users", {})
        users[uname] = {
            "password": _encrypt(password),
            "expires_at": _time.time() + _login_ttl_seconds(),
        }
        try:
            _save_login_raw(data)
        except Exception as exc:
            logger.warning("Could not persist login credential for %s: %s", uname, exc)


def get_login_credential(username: str) -> Optional[str]:
    """Return the decrypted LDAP password for ``username``, or None if missing/expired."""
    if not username:
        return None
    uname = str(username).strip().lower()
    with _LOGIN_LOCK:
        data = _load_login_raw()
        entry = (data.get("users") or {}).get(uname)
        if not isinstance(entry, dict):
            return None
        try:
            if float(entry.get("expires_at", 0)) <= _time.time():
                # Expired — drop it.
                users = data.get("users") or {}
                users.pop(uname, None)
                try:
                    _save_login_raw(data)
                except Exception:
                    pass
                return None
        except (TypeError, ValueError):
            return None
        enc = entry.get("password")
        if not enc:
            return None
        try:
            return _decrypt(enc)
        except Exception as exc:
            logger.warning("Failed to decrypt login credential for %s: %s", uname, exc)
            return None


def clear_login_credential(username: str) -> None:
    """Remove any persisted credential for ``username`` (e.g. on logout)."""
    if not username:
        return
    uname = str(username).strip().lower()
    with _LOGIN_LOCK:
        data = _load_login_raw()
        users = data.get("users") or {}
        if uname in users:
            users.pop(uname, None)
            try:
                _save_login_raw(data)
            except Exception:
                pass
