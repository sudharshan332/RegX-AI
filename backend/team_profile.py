"""Per-team TCMS and Sourcegraph settings, plus the data/<teamId>/ scaffold."""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote

logger = logging.getLogger(__name__)

_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_DATA_ROOT = os.path.join(_PROJECT_ROOT, "data")
_TEAMS_FILE = os.path.join(_PROJECT_ROOT, "teams.json")
_TEAM_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{1,31}$")
TCMS_UI = "https://tcms.eng.nutanix.com/#/testcases/milestone/"
_SOURCEGRAPH_REPO = "nugerrit.ntnxdpro.com/nutest-py3-tests"

_TYPE_TO_FEAT = {"all": "all", "regression": "regression", "feat": "feat"}

_BUILTIN = {
    "CDP_FT": {
        "tcms_team": "CDP",
        "milestone": "7.7",
        "category": "FunctionalTest",
        "type": "All",
        "time": "overall",
        "time_start": "",
        "test_set_prefix": "test_sets/milestones/7.7/CDP/",
        "sourcegraph_rev": "ganges-7.7-stable",
        "lst_root": "test_sets/milestones/7.7/CDP",
        "sourcegraph_repo": _SOURCEGRAPH_REPO,
    },
    "CDP_ST": {
        "tcms_team": "CDP",
        "milestone": "7.7",
        "category": "SystemTest",
        "type": "All",
        "time": "overall",
        "time_start": "",
        "test_set_prefix": "test_sets/milestones/7.7/CDP/",
        "sourcegraph_rev": "ganges-7.7-stable",
        "lst_root": "",
        "sourcegraph_repo": _SOURCEGRAPH_REPO,
    },
}


def teams_file_path() -> str:
    override = (os.environ.get("REGX_TEAMS_FILE") or "").strip()
    return override or _TEAMS_FILE


def data_root() -> str:
    override = (os.environ.get("REGX_DATA_ROOT") or "").strip()
    return override or _DATA_ROOT


def load_teams_document() -> Dict[str, Any]:
    try:
        with open(teams_file_path(), "r", encoding="utf-8") as handle:
            doc = json.load(handle)
    except Exception as exc:
        logger.error("Failed to load teams.json: %s", exc)
        return {"teams": [], "default_team": None}
    if not isinstance(doc, dict):
        return {"teams": [], "default_team": None}
    teams = doc.get("teams") if isinstance(doc.get("teams"), list) else []
    return {"teams": teams, "default_team": doc.get("default_team")}


def save_teams_document(doc: Dict[str, Any]) -> None:
    path = teams_file_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(doc, handle, indent=2)
        handle.write("\n")


def _clean(value: Any) -> str:
    return str(value or "").strip()


def profile_from_record(record: Optional[Dict[str, Any]]) -> Dict[str, str]:
    record = record or {}
    team_id = _clean(record.get("id"))
    builtin = dict(_BUILTIN.get(team_id) or {})
    stored = record.get("tcms") if isinstance(record.get("tcms"), dict) else {}
    source = record.get("sourcegraph") if isinstance(record.get("sourcegraph"), dict) else {}
    milestone = _clean(stored.get("milestone") or builtin.get("milestone") or "7.7")
    tcms_team = _clean(stored.get("team") or builtin.get("tcms_team") or team_id)
    prefix = _clean(stored.get("test_set_prefix") or builtin.get("test_set_prefix"))
    if not prefix and milestone and tcms_team:
        prefix = "test_sets/milestones/%s/%s/" % (milestone, tcms_team)
    if prefix and not prefix.endswith("/"):
        prefix += "/"
    return {
        "id": team_id,
        "name": _clean(record.get("name") or team_id),
        "description": _clean(record.get("description")),
        "tcms_team": tcms_team,
        "milestone": milestone,
        "category": _clean(stored.get("category") or builtin.get("category") or "All"),
        "type": _clean(stored.get("type") or builtin.get("type") or "All"),
        "time": _clean(stored.get("time") or builtin.get("time") or "overall"),
        "time_start": _clean(stored.get("time_start") or builtin.get("time_start")),
        "test_set_prefix": prefix,
        "sourcegraph_rev": _clean(source.get("rev") or builtin.get("sourcegraph_rev") or "ganges-7.7-stable"),
        "lst_root": _clean(source.get("lst_root") if source.get("lst_root") is not None else builtin.get("lst_root")).strip("/"),
        "sourcegraph_repo": _clean(source.get("repo") or builtin.get("sourcegraph_repo") or _SOURCEGRAPH_REPO),
    }


def team_record(team_id: str) -> Optional[Dict[str, Any]]:
    wanted = _clean(team_id)
    for record in load_teams_document().get("teams") or []:
        if isinstance(record, dict) and _clean(record.get("id")) == wanted:
            return record
    return None


def profile_for_team(team_id: Optional[str]) -> Dict[str, str]:
    record = team_record(team_id or "")
    if record:
        return profile_from_record(record)
    return profile_from_record({"id": team_id or "", "name": team_id or ""})


def all_tcms_team_names() -> List[str]:
    names = []
    for record in load_teams_document().get("teams") or []:
        if not isinstance(record, dict):
            continue
        name = profile_from_record(record).get("tcms_team")
        if name and name not in names:
            names.append(name)
    return names


def build_tcms_url(profile: Dict[str, str], milestone: Optional[str] = None) -> str:
    milestone = _clean(milestone or profile.get("milestone") or "7.7")
    team = _clean(profile.get("tcms_team"))
    broad = "test_sets/milestones/%s/" % milestone
    prefix = _clean(profile.get("test_set_prefix"))
    if not prefix or ("/milestones/%s/" % milestone) not in prefix:
        prefix = "test_sets/milestones/%s/%s/" % (milestone, team) if team else broad
    filters = [
        {"field": "Test Sets", "value": [broad], "op": "$contains"},
    ]
    if team:
        filters.append({"field": "Team", "op": "$eq", "value": ["%s/%s" % (milestone, team)]})
        filters.append({"field": "Test Sets", "op": "$contains", "value": [prefix]})
    search = quote(json.dumps(filters, separators=(",", ":")), safe="")
    kind = _clean(profile.get("type") or "All") or "All"
    url = "%s%s?search=%s&pass=overall&type=%s" % (TCMS_UI, milestone, search, quote(kind, safe=""))
    category = _clean(profile.get("category") or "All")
    if category and category.lower() != "all":
        url += "&category=%s" % quote(category, safe="")
    if _clean(profile.get("time")) == "date" and _clean(profile.get("time_start")):
        url += "&timeFilter=%s" % quote(profile["time_start"], safe="")
    return url


def qi_context(profile: Dict[str, str], milestone: str, time_filter: str) -> Dict[str, str]:
    """Team filter for TCMS overall QI. Milestone comes from the branch being viewed."""
    team = _clean(profile.get("tcms_team")) or "CDP"
    milestone = _clean(milestone)
    kind = _clean(profile.get("type") or "All").lower() or "all"
    category = _clean(profile.get("category") or "All")
    when = _clean(time_filter) or "all"
    if when in ("", "all") and _clean(profile.get("time")) == "date" and _clean(profile.get("time_start")):
        when = profile["time_start"]
    return {
        "team_name": team,
        "team_value": "%s/%s" % (milestone, team) if milestone else team,
        "test_set_prefix": "test_sets/milestones/%s/%s/" % (milestone, team) if milestone else "",
        "broad_prefix": "test_sets/milestones/%s/" % milestone if milestone else "",
        "feat_type": _TYPE_TO_FEAT.get(kind, "all"),
        "category": "" if category.lower() == "all" else category,
        "time_filter": when,
    }


def _record_from_fields(fields: Dict[str, Any]) -> Dict[str, Any]:
    milestone = _clean(fields.get("milestone") or "7.7")
    tcms_team = _clean(fields.get("tcms_team") or fields.get("team_name"))
    prefix = _clean(fields.get("test_set_prefix"))
    if not prefix and milestone and tcms_team:
        prefix = "test_sets/milestones/%s/%s/" % (milestone, tcms_team)
    if prefix and not prefix.endswith("/"):
        prefix += "/"
    return {
        "id": _clean(fields.get("id")),
        "name": _clean(fields.get("name") or fields.get("id")),
        "description": _clean(fields.get("description")),
        "tcms": {
            "milestone": milestone,
            "team": tcms_team,
            "test_set_prefix": prefix,
            "time": _clean(fields.get("time") or "overall") or "overall",
            "time_start": _clean(fields.get("time_start")),
            "type": _clean(fields.get("type") or "All") or "All",
            "category": _clean(fields.get("category") or "All") or "All",
        },
        "sourcegraph": {
            "repo": _clean(fields.get("sourcegraph_repo") or _SOURCEGRAPH_REPO),
            "rev": _clean(fields.get("sourcegraph_rev") or "ganges-%s-stable" % milestone),
            "lst_root": _clean(fields.get("lst_root")).strip("/"),
        },
    }


class TeamProfileError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def validate_team_fields(fields: Dict[str, Any], existing_ok: bool = False) -> Dict[str, Any]:
    record = _record_from_fields(fields)
    if not _TEAM_ID_RE.match(record["id"]):
        raise TeamProfileError("Team id must start with a letter and use letters, numbers, _ or -")
    if not record["name"]:
        raise TeamProfileError("Team name is required")
    if not record["tcms"]["team"]:
        raise TeamProfileError("TCMS team is required")
    if record["tcms"]["type"] not in ("All", "Regression", "Feat"):
        raise TeamProfileError("Type must be All, Regression, or Feat")
    if record["tcms"]["category"] not in ("All", "FunctionalTest", "SystemTest"):
        raise TeamProfileError("Category must be All, FunctionalTest, or SystemTest")
    if record["tcms"]["time"] not in ("overall", "date"):
        raise TeamProfileError("Time must be overall or date")
    if record["tcms"]["time"] == "date" and not record["tcms"]["time_start"]:
        raise TeamProfileError("Start date is required when time is a custom date")
    current = team_record(record["id"])
    if current and not existing_ok:
        raise TeamProfileError("Team already exists", 409)
    if existing_ok and not current:
        raise TeamProfileError("Team was not found", 404)
    return record


def scaffold_team_dir(team_id: str) -> str:
    """Create data/<teamId>/ and the empty stores a new team needs."""
    team_id = _clean(team_id)
    root = os.path.join(data_root(), team_id)
    os.makedirs(os.path.join(root, "failed_analysis"), exist_ok=True)
    files = {
        "regression_config.json": {
            "input_mode": "tag",
            "default_tag": None,
            "added_tags": [],
            "tag": "",
            "task_ids": [],
            "tag_extra_task_ids": {},
        },
        "%s_Regression_Owner.json" % team_id: {"imported_from_csv": False, "entries": []},
        "run_plans.json": {"run_plans": [], "history": []},
        "handover_records.json": {"records": []},
        "deprecation_records.json": {"records": []},
        "triage_genie_jobs.json": {"jobs": []},
        "failed_analysis_saved_tags.json": {"tags": []},
        "rdm_failure_patterns.json": {"patterns": []},
        "release_dashboard_jita_tags.json": {},
    }
    for name, payload in files.items():
        path = os.path.join(root, name)
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2)
                handle.write("\n")
    thresholds = os.path.join(root, "failed_analysis", "thresholds.json")
    if not os.path.exists(thresholds):
        try:
            from intelligent_triage.thresholds import DEFAULT_THRESHOLDS
            payload = dict(DEFAULT_THRESHOLDS)
        except Exception:
            payload = {"version": "v1"}
        with open(thresholds, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
            handle.write("\n")
    return root


def create_team(fields: Dict[str, Any]) -> Dict[str, Any]:
    record = validate_team_fields(fields, existing_ok=False)
    doc = load_teams_document()
    doc.setdefault("teams", []).append(record)
    if not doc.get("default_team"):
        doc["default_team"] = record["id"]
    save_teams_document(doc)
    scaffold_team_dir(record["id"])
    try:
        from access_control import ensure_team_slot
        ensure_team_slot(record["id"])
    except Exception as exc:
        logger.warning("Could not add access slot for %s: %s", record["id"], exc)
    profile = profile_from_record(record)
    profile["tcms_url"] = build_tcms_url(profile)
    profile["data_dir"] = os.path.join(data_root(), record["id"])
    return profile


def update_team(team_id: str, fields: Dict[str, Any]) -> Dict[str, Any]:
    fields = dict(fields or {})
    fields["id"] = team_id
    record = validate_team_fields(fields, existing_ok=True)
    doc = load_teams_document()
    replaced = False
    teams = []
    for current in doc.get("teams") or []:
        if isinstance(current, dict) and _clean(current.get("id")) == record["id"]:
            teams.append(record)
            replaced = True
        else:
            teams.append(current)
    if not replaced:
        raise TeamProfileError("Team was not found", 404)
    doc["teams"] = teams
    save_teams_document(doc)
    profile = profile_from_record(record)
    profile["tcms_url"] = build_tcms_url(profile)
    return profile
