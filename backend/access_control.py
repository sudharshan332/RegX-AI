"""Team roles for RegX-AI.

Privilege order: super_admin, admin, branch_owner, team_member, view_member.
Anyone not listed is a View Member. Super admin matches either the username
or the nutanix.com email. Privileged routes re-read this file; the JWT role
claim is only a hint for the UI.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from typing import Any, Dict, List, Optional

from flask import g, has_request_context, jsonify, request

from handover_helpers import identity_keys

logger = logging.getLogger(__name__)

ROLE_SUPER = "super_admin"
ROLE_ADMIN = "admin"
ROLE_BRANCH = "branch_owner"
ROLE_MEMBER = "team_member"
ROLE_VIEW = "view_member"

ASSIGNABLE = (ROLE_SUPER, ROLE_ADMIN, ROLE_BRANCH, ROLE_MEMBER, ROLE_VIEW)
_TEAM_LIST_KEYS = {
    ROLE_ADMIN: "admins",
    ROLE_BRANCH: "branch_owners",
    ROLE_MEMBER: "team_members",
}
_LOCK = threading.RLock()

_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_DEFAULT_PATH = os.path.join(_PROJECT_ROOT, "data", "access_control.json")

_SEED = {
    "super_admins": ["sudharshan.musali", "sudharshan.musali@nutanix.com"],
    "teams": {
        "CDP_FT": {"admins": ["swapnil.wankhede"], "branch_owners": [], "team_members": []},
        "CDP_ST": {"admins": ["swapnil.wankhede"], "branch_owners": [], "team_members": []},
    },
}


def access_control_path() -> str:
    override = (os.environ.get("REGX_ACCESS_CONTROL_FILE") or "").strip()
    return override or _DEFAULT_PATH


def _empty_team() -> Dict[str, List[str]]:
    return {"admins": [], "branch_owners": [], "team_members": []}


def _normalize_doc(raw: Any) -> Dict[str, Any]:
    doc = raw if isinstance(raw, dict) else {}
    supers = [str(item).strip() for item in (doc.get("super_admins") or []) if str(item).strip()]
    teams_in = doc.get("teams") if isinstance(doc.get("teams"), dict) else {}
    teams: Dict[str, Dict[str, List[str]]] = {}
    for team_id, block in teams_in.items():
        team_key = str(team_id).strip()
        if not team_key:
            continue
        src = block if isinstance(block, dict) else {}
        teams[team_key] = {
            "admins": _clean_names(src.get("admins")),
            "branch_owners": _clean_names(src.get("branch_owners")),
            "team_members": _clean_names(src.get("team_members")),
        }
    if not supers:
        supers = list(_SEED["super_admins"])
    return {"super_admins": supers, "teams": teams}


def _clean_names(values: Any) -> List[str]:
    if not isinstance(values, list):
        return []
    out = []
    seen = set()
    for item in values:
        text = str(item or "").strip()
        key = text.lower()
        if text and key not in seen:
            seen.add(key)
            out.append(text)
    return out


def load_access_control() -> Dict[str, Any]:
    path = access_control_path()
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return _normalize_doc(json.load(handle))
    except FileNotFoundError:
        return _normalize_doc(_SEED)
    except Exception as exc:
        logger.error("Failed to read access control: %s", exc)
        return _normalize_doc(_SEED)


def save_access_control(doc: Dict[str, Any]) -> Dict[str, Any]:
    normalized = _normalize_doc(doc)
    path = access_control_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with _LOCK:
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(normalized, handle, indent=2)
            handle.write("\n")
    return normalized


def _matches(stored: Any, username: Any, email: Any) -> bool:
    actor = identity_keys(username, email)
    if not actor:
        return False
    values = stored if isinstance(stored, (list, tuple, set)) else [stored]
    return bool(actor & identity_keys(*values))


def resolve_role(username: Any, email: Any = "", team: Any = None) -> str:
    doc = load_access_control()
    if _matches(doc.get("super_admins") or [], username, email):
        return ROLE_SUPER
    team_id = str(team or "").strip()
    block = (doc.get("teams") or {}).get(team_id) or {}
    if _matches(block.get("admins") or [], username, email):
        return ROLE_ADMIN
    if _matches(block.get("branch_owners") or [], username, email):
        return ROLE_BRANCH
    if _matches(block.get("team_members") or [], username, email):
        return ROLE_MEMBER
    return ROLE_VIEW


def current_role() -> str:
    if has_request_context():
        cached = getattr(g, "role", None)
        if cached:
            return str(cached)
        user = getattr(g, "current_user", None) or {}
        team = getattr(g, "team", None)
        return resolve_role(user.get("sub") or user.get("username"), user.get("email"), team)
    return ROLE_VIEW


def can_write(role: str) -> bool:
    return role in (ROLE_SUPER, ROLE_ADMIN, ROLE_BRANCH, ROLE_MEMBER)


def can_edit_configuration(role: str) -> bool:
    return role in (ROLE_SUPER, ROLE_ADMIN, ROLE_BRANCH)


def can_manage_access(role: str) -> bool:
    return role in (ROLE_SUPER, ROLE_ADMIN)


def can_onboard(role: str) -> bool:
    return role == ROLE_SUPER


def ensure_team_slot(team_id: str) -> None:
    team_id = str(team_id or "").strip()
    if not team_id:
        return
    doc = load_access_control()
    teams = doc.setdefault("teams", {})
    if team_id not in teams:
        teams[team_id] = _empty_team()
        save_access_control(doc)


def _drop_identity(names: List[str], username: Any, email: Any) -> List[str]:
    return [name for name in names if not _matches([name], username, email)]


def _super_admin_count_after_removal(doc: Dict[str, Any], username: Any, email: Any) -> int:
    remaining = [name for name in doc.get("super_admins") or [] if not _matches([name], username, email)]
    # Two stored strings can be the same person. Count distinct people.
    people = set()
    for name in remaining:
        people.add(frozenset(identity_keys(name)))
    return len(people)


class AccessError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def assign_role(actor_username: Any, actor_email: Any, actor_team: Any, target: str, role: str, target_team: str) -> Dict[str, Any]:
    """Assign a role. View Member clears the team lists for that person."""
    target = (target or "").strip()
    role = (role or "").strip()
    target_team = (target_team or actor_team or "").strip()
    if not target:
        raise AccessError("username is required")
    if role not in ASSIGNABLE:
        raise AccessError("Unknown role")
    actor_role = resolve_role(actor_username, actor_email, actor_team)
    if _matches(load_access_control().get("super_admins") or [], target, "") and actor_role != ROLE_SUPER:
        raise AccessError("Only a Super admin can change a Super admin", 403)
    if actor_role == ROLE_SUPER:
        pass
    elif actor_role == ROLE_ADMIN:
        if target_team != str(actor_team or "").strip():
            raise AccessError("Admin can assign roles only in the current team", 403)
        if role not in (ROLE_BRANCH, ROLE_MEMBER, ROLE_VIEW):
            raise AccessError("Admin can assign Branch Owner, Team member, or View Member", 403)
    else:
        raise AccessError("You cannot assign roles", 403)

    with _LOCK:
        doc = load_access_control()
        if role == ROLE_SUPER:
            if _super_admin_count_after_removal(doc, target, "") == 0 and not _matches(doc.get("super_admins"), target, ""):
                pass
            doc["super_admins"] = _drop_identity(doc.get("super_admins") or [], target, "")
            doc["super_admins"].append(target)
        elif _matches(doc.get("super_admins") or [], target, "") and role != ROLE_SUPER:
            if _super_admin_count_after_removal(doc, target, "") < 1:
                raise AccessError("The last Super admin cannot be removed", 400)
            doc["super_admins"] = _drop_identity(doc.get("super_admins") or [], target, "")

        teams = doc.setdefault("teams", {})
        if target_team:
            block = teams.setdefault(target_team, _empty_team())
            for key in ("admins", "branch_owners", "team_members"):
                block[key] = _drop_identity(block.get(key) or [], target, "")
            list_key = _TEAM_LIST_KEYS.get(role)
            if list_key:
                block[list_key].append(target)
        return save_access_control(doc)


def _request_path() -> str:
    path = request.path or ""
    if path.startswith("/api/"):
        path = path[4:]
    if len(path) > 1:
        path = path.rstrip("/")
    return path


def is_view_member_mutation(path: str, method: str) -> bool:
    """True when a View Member must not call this route.

    PUT, PATCH, and DELETE are writes except the signed-in user's own keys.
    POST is mixed: analysis and search stay open; catalog, handover, job
    profile, and configuration edits are blocked.
    """
    method = (method or "").upper()
    if method not in ("POST", "PUT", "PATCH", "DELETE"):
        return False
    if path.startswith("/mcp/regression/user-keys"):
        return False
    if method in ("PUT", "PATCH", "DELETE"):
        return True
    allowed = (
        "/mcp/regression/run-plan/search-job-profiles",
        "/mcp/regression/failed-analysis/retrigger-preview",
        "/mcp/regression/configuration/owners/compare",
    )
    if path in allowed:
        return False
    blocked_prefixes = (
        "/mcp/regression/manual-tasks",
        "/mcp/regression/config",
        "/mcp/regression/run-plan",
        "/mcp/regression/run-report/send-email",
        "/mcp/regression/triage-genie/jobs",
        "/mcp/regression/failed-analysis/rdm-approve",
        "/mcp/regression/failed-analysis/rdm-auto-workflow",
        "/mcp/regression/failed-analysis/rdm-patterns/add",
        "/mcp/regression/failed-analysis/saved-tags",
        "/mcp/regression/failed-analysis/retrigger",
        "/mcp/regression/testcase-mgmt/tags/",
        "/mcp/regression/dynamic-jp/create",
        "/mcp/regression/dynamic-jp/update",
        "/mcp/regression/dynamic-jp/delete",
        "/mcp/regression/dynamic-jp/manage-ts/apply",
        "/mcp/regression/deprecate-lst-cr",
        "/mcp/regression/cursor-ai/create-eng-ticket",
        "/mcp/regression/failed-analysis/ai-skill-triage/update-report",
        "/mcp/regression/failed-analysis/ai-skill-triage/create-jira",
        "/mcp/regression/configuration/owners",
        "/mcp/regression/configuration/access",
        "/mcp/regression/configuration/onboard",
        "/mcp/regression/configuration/teams",
    )
    if path in blocked_prefixes or any(path.startswith(prefix) for prefix in blocked_prefixes):
        return True
    if path in ("/mcp/regression/handover-record", "/mcp/regression/deprecation-record"):
        return True
    if path.startswith("/mcp/regression/handover-record-") or path.startswith("/mcp/regression/deprecation-record-"):
        return True
    return False


def install_view_member_gate(app) -> None:
    from auth import decode_jwt

    @app.before_request
    def _block_view_member_writes():
        path = _request_path()
        if not is_view_member_mutation(path, request.method):
            return None
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return None
        payload = decode_jwt(header[7:])
        if not payload:
            return None
        role = resolve_role(payload.get("sub"), payload.get("email"), payload.get("team"))
        if role == ROLE_VIEW:
            return jsonify({"error": "View Member cannot change data", "role": role}), 403
        return None


def forbid(role_ok: bool, message: str = "Forbidden"):
    if role_ok:
        return None
    return jsonify({"error": message, "role": current_role()}), 403
