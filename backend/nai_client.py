"""Nutanix Enterprise AI (NAI) client for RegX-AI.

Replaces Cursor SDK / legacy hack-reason endpoints for chat completions
and embeddings. Per-user Access Keys are stored in User Settings
(`nai_api_key`); env vars remain as optional server-wide fallbacks.

Endpoints (override via env):
  Chat:       NAI_CHAT_BASE  (gateway chat/completions)
  Embeddings: NAI_EMBED_BASE (/embeddings)
Models:
  Chat:       per-user ``nai_model`` (Enterprise AI catalog ids)
  Embedding:  NAI_EMBEDDING_MODEL  (eng-embed-01)
"""

from __future__ import annotations

import json
import logging
import os
import re
import ssl
import urllib.error
import urllib.request
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

logger = logging.getLogger(__name__)

# Legacy display / API ids. New chats use NAI_CHAT_MODELS via the user preference.
NAI_REASONING_DISPLAY = "nemotron-3-fp4-04"
NAI_REASONING_MODEL = os.getenv("NAI_REASONING_MODEL", "nemotron3-fp4-uni")
NAI_EMBEDDING_MODEL = os.getenv("NAI_EMBEDDING_MODEL", "eng-embed-01")

# Gateway model ids for chat/completions (User Settings → NAI model).
# Default matches the corp gateway curl: model nemotron3-fp4-uni.
NAI_CHAT_MODELS = (
    "nemotron3-fp4-uni",
    "Nutanix Enterprise AI/beam-1-501b",
    "Nutanix Enterprise AI/muse-spark-816b",
    "Nutanix Enterprise AI/ntnx-beam",
    "Nutanix Enterprise AI/ntnx-laguna-s-2-1",
    "Nutanix Enterprise AI/ntnx-muse-glimmer",
    "Nutanix Enterprise AI/ntnx-muse-spark",
    "Nutanix Enterprise AI/ntnx-nemotron3-super",
)
DEFAULT_NAI_MODEL = NAI_REASONING_MODEL

NAI_CHAT_BASE = os.getenv(
    "NAI_CHAT_BASE",
    "https://nai-dre.corp.p10y.ntnxdpro.com/enterpriseai/gateway/v1",
).rstrip("/")
NAI_EMBED_BASE = os.getenv(
    "NAI_EMBED_BASE",
    "https://nai-dre.beta.p10y.ntnxdpro.com/enterpriseai/v1",
).rstrip("/")

# Candidate chat bases when a key is bound to a different NAI host/path.
# Order: explicit env base first, then common corp/beta gateway + v1 variants.
_CHAT_BASE_CANDIDATES = tuple(
    dict.fromkeys(
        [
            NAI_CHAT_BASE,
            "https://nai-dre.corp.p10y.ntnxdpro.com/enterpriseai/gateway/v1",
            "https://nai-dre.corp.p10y.ntnxdpro.com/enterpriseai/v1",
            "https://nai-dre.beta.p10y.ntnxdpro.com/enterpriseai/gateway/v1",
            "https://nai-dre.beta.p10y.ntnxdpro.com/enterpriseai/v1",
        ]
    )
)
_EMBED_BASE_CANDIDATES = tuple(
    dict.fromkeys(
        [
            NAI_EMBED_BASE,
            "https://nai-dre.beta.p10y.ntnxdpro.com/enterpriseai/v1",
            "https://nai-dre.beta.p10y.ntnxdpro.com/enterpriseai/gateway/v1",
            "https://nai-dre.corp.p10y.ntnxdpro.com/enterpriseai/v1",
            "https://nai-dre.corp.p10y.ntnxdpro.com/enterpriseai/gateway/v1",
        ]
    )
)

# Remember which base+auth style worked for this process (avoids repeated 401 probes).
_WORKING_CHAT: Dict[str, str] = {"base": "", "auth": "bearer"}
_WORKING_EMBED: Dict[str, str] = {"base": "", "auth": "bearer"}

# .env names. First match wins. User Settings keys still override these.
# Legacy aliases remain so older deployments keep working.
_ENV_KEY_NAMES = (
    "NAI_REASONING_API_KEY",
    "NAI_Reasoning_API_KEY",
    "NAI_API_KEY",
    "AI_API_KEY",
)
_ENV_EMBED_KEY_NAMES = (
    "NAI_EMBEDDING_API_KEY",
    "NAI_Embedding_API_KEY",
    "NAI_EMBED_API_KEY",
)

SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE


def sanitize_api_key(value: Optional[str]) -> str:
    """Normalize pasted keys: trim, drop quotes, strip a leading 'Bearer '."""
    key = str(value or "").strip()
    if not key or "****" in key:
        return ""
    if (key.startswith('"') and key.endswith('"')) or (key.startswith("'") and key.endswith("'")):
        key = key[1:-1].strip()
    # Users often paste the full header value from curl samples.
    if key.lower().startswith("bearer "):
        key = key[7:].strip()
    return key


def access_key_format_error(value: Optional[str], env_name: str = "NAI_Reasoning_API_KEY") -> str:
    """Return a user-facing message when a pasted NAI key is not a full UUID."""
    key = sanitize_api_key(value)
    parts = key.split("-") if key else []
    if len(parts) == 5 and all(part.isalnum() for part in parts):
        lengths = [len(part) for part in parts]
        if lengths != [8, 4, 4, 4, 12]:
            return (
                "%s is not a full NAI Access Key. A key looks like 8-4-4-4-12 characters. "
                "This value is %s. Copy the complete Access Key from Nutanix Enterprise AI "
                "into .env and restart the backend."
                % (env_name, "-".join(str(n) for n in lengths))
            )
    return ""


def looks_like_key_name(value: Optional[str]) -> bool:
    """Heuristic: NAI 'Key Name' labels are not bearer tokens."""
    key = sanitize_api_key(value)
    if not key:
        return False
    # e.g. CDP-DPRO-5192-AINTNX-1047
    if re.fullmatch(r"[A-Z]{2,}(?:-[A-Z0-9]{2,}){2,}", key):
        return True
    if key.upper().startswith("CDP-DPRO-") or "AINTNX" in key.upper():
        return True
    return False

# Cursor-page and older NAI ids. These never override the saved chat model.
_LEGACY_MODEL_IDS = {
    NAI_REASONING_DISPLAY,
    "nemotron-3-fp4-04",
    "nemotron-3-fp4-05",
    "hack-reason",
    "claude-sonnet-4-5",
    "claude-haiku-4-5",
    "claude-sonnet-4-6",
    "claude-sonnet-4.6",
    "claude-sonnet-4.6-high",
    "auto-smart",
}


class NaiError(Exception):
    """Raised when an NAI request fails."""

    def __init__(self, message: str, status: Optional[int] = None, body: str = ""):
        super().__init__(message)
        self.status = status
        self.body = body or ""


def _catalog_model(model: Optional[str]) -> str:
    raw = (model or "").strip()
    if not raw:
        return ""
    for mid in NAI_CHAT_MODELS:
        if raw == mid or raw.lower() == mid.lower():
            return mid
    return ""


def _saved_nai_model(username: Optional[str] = None) -> str:
    """User Settings chat model, or the catalog default."""
    try:
        from user_keys import get_nai_model

        return get_nai_model(username) or DEFAULT_NAI_MODEL
    except Exception:
        return DEFAULT_NAI_MODEL


def gateway_model_id(model: Optional[str] = None) -> str:
    """Unified-endpoint name the corp gateway expects in ``model``.

    Catalog ids are ``Nutanix Enterprise AI/<endpoint>``. The gateway matches
    the endpoint name only. A catalog label that is not assigned to the API
    key returns 401 ``failed to validate API Key against multi-endpoint types``.
    """
    raw = (model or "").strip()
    prefix = "Nutanix Enterprise AI/"
    if raw.lower().startswith(prefix.lower()):
        raw = raw[len(prefix):].strip()
    return raw


def reasoning_request_model(model: Optional[str] = None, username: Optional[str] = None) -> str:
    """Model string sent to the corp chat gateway.

    The working request uses ``nemotron3-fp4-uni``. Catalog labels such as
    ``Nutanix Enterprise AI/...`` are not that endpoint, so they map to it.
    """
    explicit = (model or "").strip()
    if explicit.lower() == NAI_REASONING_MODEL.lower():
        return NAI_REASONING_MODEL
    resolved = resolve_model(model, username=username)
    if (
        not resolved
        or resolved in _LEGACY_MODEL_IDS
        or resolved.lower().startswith("nutanix enterprise ai/")
    ):
        return NAI_REASONING_MODEL
    return gateway_model_id(resolved) or NAI_REASONING_MODEL


def catalog_gateway_models(preferred: Optional[str] = None) -> List[str]:
    """Endpoint names to try, preferred first, then the rest of the catalog."""
    names: List[str] = []
    seeds: List[str] = []
    if preferred:
        seeds.append(preferred)
    seeds.extend(NAI_CHAT_MODELS)
    for mid in seeds:
        short = gateway_model_id(mid)
        if short and short not in names:
            names.append(short)
    return names


def resolve_model(model: Optional[str] = None, username: Optional[str] = None) -> str:
    """Catalog id if ``model`` is one; otherwise the user's saved NAI model.

    Empty, unknown, and legacy Cursor / nemotron ids (``_LEGACY_MODEL_IDS``)
    fall back to the saved model so a page-local Claude selection cannot
    override NAI chat.
    """
    catalog = _catalog_model(model)
    if catalog:
        return catalog
    raw = (model or "").strip()
    if raw and raw not in _LEGACY_MODEL_IDS and raw.lower() not in {
        item.lower() for item in _LEGACY_MODEL_IDS
    }:
        logger.debug("NAI model %r is not in the catalog; using the saved model", raw)
    return _saved_nai_model(username)


def env_api_key() -> str:
    for name in _ENV_KEY_NAMES:
        val = sanitize_api_key(os.getenv(name) or "")
        if val:
            return val
    return ""


def env_embed_api_key() -> str:
    for name in _ENV_EMBED_KEY_NAMES:
        val = sanitize_api_key(os.getenv(name) or "")
        if val:
            return val
    return ""


def resolve_api_key(
    username: Optional[str] = None,
    explicit: Optional[str] = None,
    *,
    purpose: str = "chat",
) -> str:
    """Prefer explicit → .env key → per-user Settings key.

    A non-empty ``NAI_Reasoning_API_KEY`` or ``NAI_Embedding_API_KEY`` overrides
    the key saved in User Settings so a restarted backend uses the .env value.

    ``purpose``:
      - ``chat`` / ``reasoning`` → ``NAI_Reasoning_API_KEY`` then ``nai_api_key``
      - ``embed`` / ``embedding`` → ``NAI_Embedding_API_KEY`` then ``nai_embed_api_key``
    """
    cleaned = sanitize_api_key(explicit)
    if cleaned:
        return cleaned
    want_embed = purpose in ("embed", "embedding", "embeddings")
    env_key = env_embed_api_key() if want_embed else env_api_key()
    if env_key:
        logger.info("NAI %s key source=env", "embedding" if want_embed else "reasoning")
        return env_key
    uname = (username or "").strip()
    key_names = (
        ("nai_embed_api_key",) if want_embed else ("nai_api_key",)
    )
    if uname:
        try:
            from user_keys import get_user_key

            for key_name in key_names:
                user_key = sanitize_api_key(get_user_key(uname, key_name) or "")
                if user_key:
                    logger.info(
                        "NAI %s key source=user_settings (%s is empty)",
                        "embedding" if want_embed else "reasoning",
                        "NAI_Embedding_API_KEY" if want_embed else "NAI_Reasoning_API_KEY",
                    )
                    return user_key
        except Exception as exc:
            logger.warning("Could not load NAI key for %s: %s", uname, exc)
    return ""


def _headers(api_key: str, auth_style: str = "bearer") -> Dict[str, str]:
    key = sanitize_api_key(api_key)
    # Match the known-good curl sample for Reasoning: Authorization + Content-Type only.
    headers = {
        "Content-Type": "application/json",
    }
    style = (auth_style or "bearer").strip().lower()
    if style == "api-key":
        # Some Enterprise AI gateways accept raw api-key header.
        headers["Accept"] = "application/json"
        headers["api-key"] = key
        headers["x-api-key"] = key
    elif style == "both":
        # Gateway + upstream inference: send both common forms.
        headers["Accept"] = "application/json"
        headers["Authorization"] = f"Bearer {key}"
        headers["api-key"] = key
        headers["x-api-key"] = key
    else:
        headers["Authorization"] = f"Bearer {key}"
    return headers


def _post_json(
    url: str,
    payload: Dict[str, Any],
    api_key: str,
    timeout: int = 120,
    auth_style: str = "bearer",
) -> Dict[str, Any]:
    """POST JSON while preserving auth headers across redirects.

    stdlib urllib (and requests on cross-host redirects) strip ``Authorization``,
    which surfaces as NAI 401 ``API key is not provided`` on chat/completions
    even when the same token works for /embeddings.
    """
    headers = _headers(api_key, auth_style=auth_style)
    body_bytes = json.dumps(payload).encode("utf-8")

    # Prefer requests (already used by Flask app) with manual redirect following.
    try:
        import requests

        current = url
        for _ in range(6):
            resp = requests.post(
                current,
                data=body_bytes,
                headers=headers,
                timeout=timeout,
                verify=False,
                allow_redirects=False,
            )
            if resp.is_redirect or resp.status_code in (301, 302, 303, 307, 308):
                loc = resp.headers.get("Location") or ""
                if not loc:
                    break
                current = urllib.parse.urljoin(current, loc)
                # 303 must become GET per RFC; NAI gateways normally use 307/308.
                if resp.status_code == 303:
                    get_resp = requests.get(
                        current,
                        headers={k: v for k, v in headers.items() if k.lower() != "content-type"},
                        timeout=timeout,
                        verify=False,
                        allow_redirects=False,
                    )
                    if get_resp.status_code != 200:
                        raise NaiError(
                            f"NAI HTTP {get_resp.status_code}: {(get_resp.text or '')[:300]}",
                            status=get_resp.status_code,
                            body=(get_resp.text or "")[:500],
                        )
                    try:
                        return get_resp.json() if get_resp.text else {}
                    except ValueError as exc:
                        raise NaiError(
                            f"NAI returned non-JSON body: {exc}",
                            body=(get_resp.text or "")[:500],
                        ) from exc
                continue
            if resp.status_code != 200:
                raise NaiError(
                    f"NAI HTTP {resp.status_code}: {(resp.text or '')[:300]}",
                    status=resp.status_code,
                    body=(resp.text or "")[:500],
                )
            try:
                return resp.json() if resp.text else {}
            except ValueError as exc:
                raise NaiError(
                    f"NAI returned non-JSON body: {exc}",
                    body=(resp.text or "")[:500],
                ) from exc
        raise NaiError(f"NAI redirect loop or missing Location for {url}", status=502)
    except ImportError:
        pass
    except NaiError:
        raise
    except Exception as exc:
        # Fall through to urllib if requests transport fails unexpectedly.
        logger.warning("NAI requests transport failed (%s); falling back to urllib", exc)

    class _AuthRedirectHandler(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: N802
            newreq = urllib.request.HTTPRedirectHandler.redirect_request(
                self, req, fp, code, msg, headers, newurl
            )
            if newreq is None:
                return None
            # Re-attach auth headers urllib strips on redirect.
            for hdr in ("Authorization", "api-key", "x-api-key", "Api-Key", "X-Api-Key"):
                val = req.get_header(hdr) or req.headers.get(hdr)
                if val:
                    newreq.add_unredirected_header(hdr, val)
            return newreq

    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=SSL_CTX),
        _AuthRedirectHandler(),
    )
    req = urllib.request.Request(url, data=body_bytes, headers=headers, method="POST")
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            if resp.getcode() != 200:
                raise NaiError(f"NAI HTTP {resp.getcode()}", status=resp.getcode(), body=raw[:500])
            try:
                return json.loads(raw) if raw else {}
            except json.JSONDecodeError as exc:
                raise NaiError(f"NAI returned non-JSON body: {exc}", body=raw[:500]) from exc
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        except Exception:
            body = ""
        raise NaiError(
            f"NAI HTTP {exc.code}: {(body or str(exc))[:300]}",
            status=exc.code,
            body=body[:500],
        ) from exc
    except urllib.error.URLError as exc:
        raise NaiError(f"NAI unreachable: {exc}") from exc


def _ordered_bases(candidates: Sequence[str], preferred: str = "") -> List[str]:
    out: List[str] = []
    pref = (preferred or "").rstrip("/")
    if pref:
        out.append(pref)
    for base in candidates:
        b = (base or "").rstrip("/")
        if b and b not in out:
            out.append(b)
    return out


def _pick_best_nai_error(errors: Sequence[Tuple[str, NaiError]]) -> NaiError:
    """Prefer corp Reasoning errors over beta 404 noise from wrong hosts."""
    if not errors:
        return NaiError("NAI request failed with no endpoints attempted", status=502)

    corp_marker = "nai-dre.corp.p10y.ntnxdpro.com"

    def score(item: Tuple[str, NaiError]) -> Tuple[int, int, int]:
        label, exc = item
        body = f"{exc} {exc.body}".lower()
        on_corp = 1 if corp_marker in label else 0
        # Deprioritize empty-key noise and wrong-host 404s.
        if "api key is not provided" in body:
            return (0, on_corp, exc.status or 0)
        if exc.status == 404 and not on_corp:
            return (0, on_corp, 0)
        if "multi-endpoint" in body:
            return (2, on_corp, exc.status or 0)
        if exc.status in (401, 403):
            return (3, on_corp, exc.status or 0)
        if on_corp and "bearer" in label:
            return (5, on_corp, exc.status or 0)
        if "bearer" in label:
            return (4, on_corp, exc.status or 0)
        return (1, on_corp, exc.status or 0)

    label, best = max(errors, key=score)
    detail = " | ".join(f"{lbl} -> {exc}" for lbl, exc in errors[:5])
    return NaiError(
        f"{best} (tried {len(errors)} endpoint/auth variants; best={label})",
        status=best.status,
        body=(best.body or "") + (f"\nAttempts: {detail}" if detail else ""),
    )


def _post_with_failover(
    path_suffix: str,
    payload: Dict[str, Any],
    api_key: str,
    *,
    candidates: Sequence[str],
    working: Dict[str, str],
    timeout: int = 120,
    auth_styles: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Try host/auth combinations until one accepts the key."""
    key = sanitize_api_key(api_key)
    # Do not pin a previously-failed beta host ahead of the known-good corp chat base.
    bases = [b for b in candidates if b] if candidates else []
    seen = set()
    ordered_bases: List[str] = []
    for base in bases:
        b = base.rstrip("/")
        if b and b not in seen:
            seen.add(b)
            ordered_bases.append(b)

    # Prefer Bearer (matches NAI curl samples); then both; api-key last.
    styles: List[str] = []
    preferred_auth = (working.get("auth") or "bearer").lower()
    for style in list(auth_styles or (preferred_auth, "bearer", "both", "api-key")):
        if style and style not in styles:
            styles.append(style)

    errors: List[Tuple[str, NaiError]] = []
    for base in ordered_bases:
        url = f"{base.rstrip('/')}/{path_suffix.lstrip('/')}"
        for style in styles:
            label = f"{url} [{style}]"
            try:
                data = _post_json(url, payload, key, timeout=timeout, auth_style=style)
                working["base"] = base.rstrip("/")
                working["auth"] = style
                logger.info("NAI %s succeeded via base=%s auth=%s", path_suffix, base, style)
                return data
            except NaiError as exc:
                errors.append((label, exc))
                # Wrong path: skip other auth styles on this host.
                if exc.status == 404:
                    break
                # Non-auth failures on a reachable host: don't keep thrashing styles.
                if exc.status and exc.status not in (401, 403):
                    raise
                continue
    raise _pick_best_nai_error(errors)


def _chat_base_candidates() -> List[str]:
    """Reasoning/chat is on corp gateway; embeddings are on beta — do not mix preference.

    Known-good curl:
      https://nai-dre.corp.p10y.ntnxdpro.com/enterpriseai/gateway/v1/chat/completions
    """
    corp_gateway = "https://nai-dre.corp.p10y.ntnxdpro.com/enterpriseai/gateway/v1"
    preferred_working = (_WORKING_CHAT.get("base") or "").rstrip("/")
    # Only reuse a prior working chat base when it is the corp gateway (never beta).
    pinned = preferred_working if "nai-dre.corp." in preferred_working else ""
    return _ordered_bases(
        [
            pinned,
            NAI_CHAT_BASE,
            corp_gateway,
            "https://nai-dre.corp.p10y.ntnxdpro.com/enterpriseai/v1",
            # Beta chat paths are last-resort only; /embeddings living on beta does not
            # mean chat/completions is available there (often 404).
            "https://nai-dre.beta.p10y.ntnxdpro.com/enterpriseai/gateway/v1",
            "https://nai-dre.beta.p10y.ntnxdpro.com/enterpriseai/v1",
        ],
        "",
    )


def chat_completions(
    messages: Sequence[Dict[str, str]],
    *,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    username: Optional[str] = None,
    max_tokens: Optional[int] = 4096,
    temperature: Optional[float] = None,
    timeout: int = 120,
) -> Dict[str, Any]:
    """Call NAI chat/completions. Returns the raw JSON response."""
    key = resolve_api_key(username=username, explicit=api_key, purpose="chat")
    if not key:
        raise NaiError(
            "NAI Reasoning Access Key missing. Set NAI_Reasoning_API_KEY in .env or save it under Settings → API Keys.",
            status=403,
        )
    if looks_like_key_name(key):
        raise NaiError(
            "Value looks like an NAI Key Name (e.g. CDP-DPRO-...), not the Access Key/token. "
            "Paste the secret token issued for chat/completions.",
            status=401,
        )
    format_error = access_key_format_error(key)
    if format_error:
        raise NaiError(format_error, status=401)
    # Match Enterprise AI gateway samples: model + messages are required.
    # The gateway model field is the unified endpoint name, not the catalog label.
    # Keep optional fields minimal — some gateway key types reject extras.
    payload: Dict[str, Any] = {
        "model": reasoning_request_model(model, username=username),
        "messages": list(messages),
    }
    if max_tokens is not None:
        payload["max_tokens"] = int(max_tokens)
    if temperature is not None:
        payload["temperature"] = temperature
    # Bearer-first on corp gateway (exact curl shape); other styles only as fallback.
    return _post_with_failover(
        "chat/completions",
        payload,
        key,
        candidates=_chat_base_candidates(),
        working=_WORKING_CHAT,
        timeout=timeout,
        auth_styles=("bearer", "both"),
    )


def extract_message_content(response: Dict[str, Any]) -> str:
    choices = response.get("choices") or []
    if not choices:
        raise NaiError("NAI returned no choices")
    content = (choices[0].get("message") or {}).get("content", "")
    return (content or "").strip()


def chat_text(
    system_prompt: str,
    user_content: str,
    *,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    username: Optional[str] = None,
    max_tokens: int = 2048,
    timeout: int = 90,
) -> str:
    """Convenience wrapper: system + user → assistant text."""
    messages = [
        {"role": "system", "content": system_prompt or "You are a helpful assistant."},
        {"role": "user", "content": user_content or ""},
    ]
    resp = chat_completions(
        messages,
        model=model,
        api_key=api_key,
        username=username,
        max_tokens=max_tokens,
        timeout=timeout,
    )
    return extract_message_content(resp)


def chat_messages(
    messages: Sequence[Dict[str, str]],
    *,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    username: Optional[str] = None,
    max_tokens: int = 4096,
    timeout: int = 120,
) -> str:
    resp = chat_completions(
        messages,
        model=model,
        api_key=api_key,
        username=username,
        max_tokens=max_tokens,
        timeout=timeout,
    )
    return extract_message_content(resp)


def embeddings(
    inputs: Union[str, Sequence[str]],
    *,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    username: Optional[str] = None,
    timeout: int = 60,
) -> List[List[float]]:
    """Return embedding vectors for one or more input strings."""
    key = resolve_api_key(username=username, explicit=api_key, purpose="embed")
    if not key:
        raise NaiError(
            "NAI Embedding Access Key missing. Save it under Settings → API Keys "
            "(NAI Embedding Access Key, or Reasoning key if shared).",
            status=403,
        )
    if looks_like_key_name(key):
        raise NaiError(
            "Value looks like an NAI Key Name (e.g. CDP-DPRO-...), not the Access Key/token. "
            "Paste the secret token for /embeddings.",
            status=401,
        )
    if isinstance(inputs, str):
        input_list: List[str] = [inputs]
    else:
        input_list = [str(x) for x in inputs]
    payload = {
        "model": (model or NAI_EMBEDDING_MODEL).strip() or NAI_EMBEDDING_MODEL,
        "input": input_list,
        "encoding_format": "float",
    }
    data = _post_with_failover(
        "embeddings",
        payload,
        key,
        candidates=_EMBED_BASE_CANDIDATES,
        working=_WORKING_EMBED,
        timeout=timeout,
    )
    items = data.get("data") or []
    # Preserve input order by index when present.
    ordered = sorted(items, key=lambda row: row.get("index", 0))
    vectors: List[List[float]] = []
    for row in ordered:
        emb = row.get("embedding")
        if isinstance(emb, list):
            vectors.append([float(x) for x in emb])
    if len(vectors) != len(input_list):
        raise NaiError(
            f"NAI embeddings count mismatch: got {len(vectors)} for {len(input_list)} inputs"
        )
    return vectors


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return dot / ((na ** 0.5) * (nb ** 0.5))


def _probe_corp_chat(api_key: str, model_name: str, timeout: int = 45) -> Dict[str, Any]:
    """One Bearer call to the corp gateway for a unified endpoint name."""
    corp_base = "https://nai-dre.corp.p10y.ntnxdpro.com/enterpriseai/gateway/v1"
    data = _post_json(
        f"{corp_base}/chat/completions",
        {
            "model": model_name,
            "messages": [
                {"role": "system", "content": "You are helpful"},
                {"role": "user", "content": "Reply with exactly one word: hello"},
            ],
        },
        api_key,
        timeout=timeout,
        auth_style="bearer",
    )
    return data


def _validate_chat_key(
    api_key: str,
    model: Optional[str] = None,
    username: Optional[str] = None,
) -> Dict[str, Any]:
    """Live check against reasoning chat/completions gateway."""
    key = sanitize_api_key(api_key)
    corp_chat = (
        "https://nai-dre.corp.p10y.ntnxdpro.com/enterpriseai/gateway/v1/chat/completions"
    )
    if not key:
        return {"valid": None, "message": "Not provided"}
    if looks_like_key_name(key):
        return {
            "valid": False,
            "message": (
                "This looks like an NAI Key Name (label), not the secret Access Key. "
                "Paste the token used in `Authorization: Bearer <token>` for "
                f"{corp_chat}."
            ),
        }
    format_error = access_key_format_error(key)
    if format_error:
        return {"valid": False, "message": format_error, "endpoint": corp_chat}
    selected = NAI_REASONING_MODEL
    # Try the saved model first; if the key is assigned to a different unified
    # endpoint, iterate through the rest of the catalog so validation discovers
    # the endpoint the key actually authorizes (avoids false 401 "multi-endpoint").
    candidates = catalog_gateway_models(selected)
    tried: List[str] = []
    last_error: Optional[NaiError] = None
    for endpoint_name in candidates:
        tried.append(endpoint_name)
        try:
            resp = _probe_corp_chat(key, endpoint_name)
            text = extract_message_content(resp)
            _WORKING_CHAT["base"] = "https://nai-dre.corp.p10y.ntnxdpro.com/enterpriseai/gateway/v1"
            _WORKING_CHAT["auth"] = "bearer"
            note = ""
            if endpoint_name != selected:
                note = (
                    f" The saved NAI model endpoint is {selected}; this key is assigned "
                    f"to {endpoint_name}. Select that model on this page."
                )
            return {
                "valid": True,
                "message": (
                    f"Reasoning OK against {corp_chat} "
                    f"(unified endpoint {endpoint_name}, auth=bearer).{note}"
                ),
                "sample": (text or "")[:80],
                "endpoint": corp_chat,
                "model": endpoint_name,
            }
        except NaiError as exc:
            last_error = exc
            body = f"{exc} {exc.body}".lower()
            # Only a wrong endpoint name is worth trying the next catalog model.
            if "multi-endpoint" not in body:
                break
            continue
        except Exception as exc:
            return {"valid": None, "message": f"Could not reach NAI Reasoning: {exc}"}

    exc = last_error or NaiError("NAI Reasoning check failed", status=502)
    body = f"{exc} {exc.body}".lower()
    if "multi-endpoint" in body or exc.status in (401, 403):
        return {
            "valid": False,
            "message": (
                "Unauthorized on Reasoning endpoint: this API key is not assigned to a "
                "chat unified endpoint. In Nutanix Enterprise AI, open API Client Keys "
                "and assign this key to the unified endpoint named "
                f"{selected} (NAI model on this page). The gateway model must be that "
                "endpoint name, not an embeddings key. Tried: "
                + ", ".join(tried)
                + f". Gateway: {corp_chat}."
            ),
            "endpoint": corp_chat,
            "model": selected,
        }
    return {
        "valid": None if exc.status not in (401, 403, 404) else False,
        "message": f"Reasoning live check failed: {exc}. Gateway: {corp_chat}.",
        "endpoint": corp_chat,
        "model": selected,
    }


def _validate_embed_key(api_key: str) -> Dict[str, Any]:
    """Live check against embeddings endpoint."""
    key = sanitize_api_key(api_key)
    if not key:
        return {"valid": None, "message": "Not provided"}
    try:
        vectors = embeddings(["nai key validation ping"], api_key=key, timeout=45)
        dims = len(vectors[0]) if vectors else 0
        return {
            "valid": True,
            "message": (
                f"Embedding OK against {NAI_EMBED_BASE} "
                f"(model {NAI_EMBEDDING_MODEL}, dims={dims})"
            ),
            "endpoint": f"{NAI_EMBED_BASE}/embeddings",
        }
    except NaiError as exc:
        body = (exc.body or str(exc)).lower()
        hint = ""
        if "multi-endpoint" in body or exc.status in (401, 403):
            hint = (
                " This key is not authorized for embeddings. "
                "Use the Embedding Access Key / API key for "
                f"{NAI_EMBED_BASE} (model {NAI_EMBEDDING_MODEL})."
            )
        if exc.status in (401, 403):
            return {
                "valid": False,
                "message": f"Unauthorized on Embedding endpoint: {exc}.{hint}",
                "endpoint": f"{NAI_EMBED_BASE}/embeddings",
            }
        return {
            "valid": None,
            "message": f"Embedding live check failed: {exc}",
            "endpoint": f"{NAI_EMBED_BASE}/embeddings",
        }
    except Exception as exc:
        return {"valid": None, "message": f"Could not reach NAI Embedding: {exc}"}


def validate_api_key(
    api_key: str,
    embed_api_key: Optional[str] = None,
    model: Optional[str] = None,
    username: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate Reasoning and Embedding keys against their real endpoints.

    Returns overall ``valid`` True only if Reasoning succeeds (required for AI ops).
    Embedding is reported separately; a shared key is tried for both when embed
    key is omitted.

    Embedding is validated first so a successful embed host can be preferred for
    the Reasoning/chat failover (same NAI environment).
    """
    chat_key = sanitize_api_key(api_key)
    embed_key = sanitize_api_key(embed_api_key) or chat_key
    if not chat_key and not embed_key:
        return {"valid": None, "message": "Not provided"}

    # Embed first — seeds _WORKING_EMBED for chat host preference.
    embed_result = _validate_embed_key(embed_key) if embed_key else {
        "valid": None,
        "message": "Embedding key not provided",
    }
    # If Reasoning field empty but Embedding key works, try that token for chat too.
    chat_try_key = chat_key or (embed_key if embed_result.get("valid") is True else "")
    chat_result = _validate_chat_key(chat_try_key, model=model, username=username) if chat_try_key else {
        "valid": None,
        "message": "Reasoning key not provided",
    }
    # One more attempt: if dedicated Reasoning key failed with empty-key/redirect
    # symptoms, retry chat using the known-good Embedding token on the embed host.
    # Skip when the gateway already said the key is not a chat unified-endpoint key.
    chat_msg = (chat_result.get("message") or "").lower()
    if (
        chat_result.get("valid") is False
        and embed_result.get("valid") is True
        and embed_key
        and chat_key
        and embed_key != chat_key
        and "multi-endpoint" not in chat_msg
        and "not assigned to a chat unified endpoint" not in chat_msg
    ):
        retry = _validate_chat_key(embed_key, model=model, username=username)
        if retry.get("valid") is True:
            chat_result = retry
            chat_result["message"] = (
                (retry.get("message") or "")
                + " (used Embedding Access Key for chat — consider saving it as Reasoning key too)"
            )

    parts = [
        f"Reasoning: {chat_result.get('message')}",
        f"Embedding: {embed_result.get('message')}",
    ]
    if chat_result.get("valid") is True:
        overall = True
    elif chat_result.get("valid") is False:
        overall = False
    else:
        overall = None

    return {
        "valid": overall,
        "message": " | ".join(parts),
        "chat": chat_result,
        "embedding": embed_result,
    }


_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.I)


def parse_json_object(text: str) -> Dict[str, Any]:
    """Best-effort extract of a JSON object from model output."""
    raw = (text or "").strip()
    if not raw:
        return {}
    fence = _JSON_FENCE_RE.search(raw)
    if fence:
        raw = fence.group(1).strip()
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        pass
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        try:
            obj = json.loads(raw[start : end + 1])
            return obj if isinstance(obj, dict) else {}
        except Exception:
            return {}
    return {}


def analyze_testcase_with_nai(
    *,
    testcase_name: str,
    exception_summary: str = "",
    exception: str = "",
    steps_log: str = "",
    nutest_test_log: str = "",
    test_log_url: str = "",
    jira_tickets: Optional[Iterable[Any]] = None,
    failure_stage: str = "",
    triage_genie_ticket: str = "",
    glean_tickets: Optional[Iterable[Any]] = None,
    glean_snippets: Optional[Iterable[Any]] = None,
    analysis_type: str = "failed",
    rdm_url: str = "",
    rdm_message: str = "",
    username: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Deep testcase analysis via NAI reasoning model (Cursor-bridge compatible shape)."""
    tickets = list(jira_tickets or [])
    glean = list(glean_tickets or [])
    snippets = list(glean_snippets or [])
    system = (
        "You are a senior Nutanix regression failure analyst. "
        "Classify failures as Test Issue, Product Issue, Infra Issue, or Flaky / Timing. "
        "Respond with a single JSON object only (no markdown outside JSON) using keys: "
        "root_cause, classification, confidence, suggested_fix, failing_code, "
        "related_components (array), jira_duplicates (array), triage_report."
    )
    user_parts = [
        f"Analysis type: {analysis_type}",
        f"Testcase: {testcase_name}",
        f"Failure stage: {failure_stage or 'unknown'}",
        f"Exception summary: {(exception_summary or rdm_message or '')[:1500]}",
        f"Exception: {(exception or rdm_message or '')[:2500]}",
        f"Log URL: {test_log_url or rdm_url or ''}",
        f"RDM URL: {rdm_url or ''}",
        f"Triage Genie ticket: {triage_genie_ticket or ''}",
        f"Jira tickets: {json.dumps(tickets)[:1500]}",
        f"Glean tickets: {json.dumps(glean)[:1500]}",
        f"Glean snippets: {json.dumps(snippets)[:1200]}",
        f"steps.log (truncated):\n{(steps_log or '')[:4000]}",
        f"nutest log (truncated):\n{(nutest_test_log or '')[:4000]}",
    ]
    resolved = resolve_model(model, username=username)
    content = chat_text(
        system,
        "\n\n".join(user_parts),
        model=resolved,
        api_key=api_key,
        username=username,
        max_tokens=3500,
        timeout=180,
    )
    parsed = parse_json_object(content)
    if not parsed:
        parsed = {
            "root_cause": content[:4000] or "NAI returned an empty analysis",
            "classification": "Unknown",
            "confidence": "low",
            "suggested_fix": "",
            "failing_code": "",
            "related_components": [],
            "jira_duplicates": [],
            "triage_report": content[:6000],
        }
    analysis = {
        "root_cause": str(parsed.get("root_cause") or content[:2000] or "").strip(),
        "classification": str(parsed.get("classification") or "Unknown").strip(),
        "confidence": str(parsed.get("confidence") or "medium").strip(),
        "suggested_fix": str(parsed.get("suggested_fix") or "").strip(),
        "failing_code": str(parsed.get("failing_code") or "").strip(),
        "related_components": parsed.get("related_components") or [],
        "jira_duplicates": parsed.get("jira_duplicates") or [],
        "triage_report": str(parsed.get("triage_report") or content[:6000] or "").strip(),
        "provider": "nai",
        "model": resolved,
    }
    if not isinstance(analysis["related_components"], list):
        analysis["related_components"] = [str(analysis["related_components"])]
    if not isinstance(analysis["jira_duplicates"], list):
        analysis["jira_duplicates"] = [str(analysis["jira_duplicates"])]
    return analysis


def follow_up_with_nai(
    question: str,
    *,
    prior_analysis: Optional[Dict[str, Any]] = None,
    recovery_context: Optional[Dict[str, Any]] = None,
    username: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Answer a Deep AI follow-up using NAI + prior analysis context."""
    prior = prior_analysis or {}
    ctx = recovery_context or {}
    system = (
        "You are continuing a regression triage conversation. "
        "Use the prior analysis as authoritative context. "
        "Respond with JSON only: follow_up_answer, root_cause, classification, "
        "suggested_fix, triage_report."
    )
    user = (
        f"Prior analysis:\n{json.dumps(prior, indent=2)[:5000]}\n\n"
        f"Recovery context:\n{json.dumps(ctx, indent=2)[:2000]}\n\n"
        f"User question:\n{(question or '').strip()}"
    )
    resolved = resolve_model(model, username=username)
    content = chat_text(
        system,
        user,
        model=resolved,
        api_key=api_key,
        username=username,
        max_tokens=2500,
        timeout=120,
    )
    parsed = parse_json_object(content)
    return {
        "follow_up_answer": str(
            parsed.get("follow_up_answer") or content or ""
        ).strip(),
        "root_cause": str(parsed.get("root_cause") or prior.get("root_cause") or "").strip(),
        "classification": str(
            parsed.get("classification") or prior.get("classification") or "Unknown"
        ).strip(),
        "suggested_fix": str(
            parsed.get("suggested_fix") or prior.get("suggested_fix") or ""
        ).strip(),
        "triage_report": str(
            parsed.get("triage_report") or prior.get("triage_report") or ""
        ).strip(),
        "provider": "nai",
        "model": resolved,
    }


def sse_chat_events(
    reply: str,
    *,
    model: str = "",
    agent_id: str = "",
    session_id: str = "",
    source: str = "nai",
) -> Iterable[bytes]:
    """Yield SSE chunks compatible with CursorAI streaming UI."""
    text = reply or ""
    # Chunk for progressive UI without needing true token streaming.
    step = 48
    for i in range(0, len(text), step):
        piece = text[i : i + step]
        yield f"data: {json.dumps({'type': 'token', 'text': piece})}\n\n".encode("utf-8")
    done = {
        "type": "done",
        "reply": text,
        "model": model or DEFAULT_NAI_MODEL,
        "agent_id": agent_id or "",
        "session_id": session_id or "",
        "source": source,
        "provider": "nai",
    }
    yield f"data: {json.dumps(done)}\n\n".encode("utf-8")
