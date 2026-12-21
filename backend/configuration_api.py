"""Configuration routes: regression owners, access, and team onboard."""

from __future__ import annotations

import logging

from flask import g, jsonify, request

from access_control import (
    ROLE_SUPER,
    AccessError,
    assign_role,
    can_edit_configuration,
    can_manage_access,
    can_onboard,
    current_role,
    forbid,
    load_access_control,
)
from regression_owners import (
    OwnerStoreError,
    assign_owner,
    compare_name_sets,
    delete_owner_entries,
    delete_owner_entry,
    export_owners_csv,
    import_csv_once,
    list_owners,
    load_owner_mapping,
    parse_testcase_text,
)
from team_profile import (
    TeamProfileError,
    build_tcms_url,
    create_team,
    load_teams_document,
    profile_for_team,
    profile_from_record,
    update_team,
)

logger = logging.getLogger(__name__)

_REPO = "nugerrit.ntnxdpro.com/nutest-py3-tests"
_MAX_LST_FILES = 250
_COMPARE_BRANCHES = (
    "master",
    "ganges-7.7-stable",
    "ganges-7.6-stable",
    "ganges-7.5-stable",
)


def _actor():
    user = getattr(g, "current_user", None) or {}
    return user.get("sub") or user.get("username") or "", user.get("email") or "", getattr(g, "team", None)


def _json_error(exc, default_status=400):
    status = getattr(exc, "status", default_status)
    return jsonify({"error": str(exc)}), status


def _branch_options(team_rev):
    branches = []
    seen = set()
    for name in (team_rev, *_COMPARE_BRANCHES):
        text = str(name or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        branches.append(text)
    return branches


def register_configuration_routes(app, jwt_required):
    @app.route("/mcp/regression/configuration/owners", methods=["GET"])
    @jwt_required
    def configuration_owners_list():
        team = getattr(g, "team", None)
        payload = list_owners(team)
        profile = profile_for_team(team)
        rev = profile.get("sourcegraph_rev") or ""
        payload["role"] = current_role()
        payload["can_edit"] = can_edit_configuration(payload["role"])
        payload["sourcegraph_rev"] = rev
        payload["lst_root"] = (profile.get("lst_root") or "").strip().strip("/")
        payload["branches"] = _branch_options(rev)
        return jsonify(payload)

    @app.route("/mcp/regression/configuration/owners", methods=["POST"])
    @jwt_required
    def configuration_owners_assign():
        denied = forbid(can_edit_configuration(current_role()), "Only Branch Owner, Admin, and Super admin can edit owners")
        if denied:
            return denied
        body = request.get_json(silent=True) or {}
        text = body.get("testcases_text")
        if text is None and isinstance(body.get("testcases"), list):
            text = "\n".join(str(item) for item in body.get("testcases") or [])
        try:
            result = assign_owner(getattr(g, "team", None), body.get("owner") or "", text or "")
        except OwnerStoreError as exc:
            return _json_error(exc)
        result["parsed"] = parse_testcase_text(text or "")
        return jsonify(result)

    @app.route("/mcp/regression/configuration/owners", methods=["DELETE"])
    @jwt_required
    def configuration_owners_delete():
        denied = forbid(can_manage_access(current_role()), "Only Admin and Super admin can remove owners")
        if denied:
            return denied
        body = request.get_json(silent=True) or {}
        items = body.get("items")
        try:
            if isinstance(items, list):
                result = delete_owner_entries(getattr(g, "team", None), items)
            else:
                owner = body.get("owner") or request.args.get("owner") or ""
                testcase = body.get("testcase") or request.args.get("testcase") or ""
                result = delete_owner_entry(getattr(g, "team", None), owner, testcase or None)
        except OwnerStoreError as exc:
            return _json_error(exc)
        return jsonify(result)

    @app.route("/mcp/regression/configuration/owners/import", methods=["POST"])
    @jwt_required
    def configuration_owners_import():
        denied = forbid(can_edit_configuration(current_role()), "Only Branch Owner, Admin, and Super admin can import owners")
        if denied:
            return denied
        try:
            mapping = import_csv_once(getattr(g, "team", None))
        except OwnerStoreError as exc:
            return _json_error(exc)
        load_owner_mapping(getattr(g, "team", None))
        return jsonify({"imported": len(mapping), "imported_from_csv": True})

    @app.route("/mcp/regression/configuration/owners/export", methods=["GET"])
    @jwt_required
    def configuration_owners_export():
        team = getattr(g, "team", None) or "team"
        body = export_owners_csv(team)
        filename = "%s_Regression_Owner.csv" % team
        return app.response_class(
            body,
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=%s" % filename},
        )

    @app.route("/mcp/regression/configuration/owners/compare", methods=["POST"])
    @jwt_required
    def configuration_owners_compare():
        team = getattr(g, "team", None)
        profile = profile_for_team(team)
        body = request.get_json(silent=True) or {}
        branch = str(body.get("branch") or "").strip()
        if not branch:
            return jsonify({"error": "Select a branch."}), 400
        root = (profile.get("lst_root") or "").strip().strip("/")
        if not root:
            return jsonify({"error": "This team has no Sourcegraph lst root. A Super admin can set it under Onboard."}), 400
        try:
            lst_names, errors, scanned = _collect_lst_names(
                root,
                branch,
                profile.get("sourcegraph_repo") or _REPO,
            )
        except Exception as exc:
            logger.error("LST compare failed: %s", exc, exc_info=True)
            return jsonify({"error": "Could not read Sourcegraph lst files: %s" % exc}), 502
        load_owner_mapping(team)
        owners = list_owners(team)
        owner_names = []
        for entry in owners.get("entries") or []:
            owner_names.extend(entry.get("testcases") or [])
        summary = compare_name_sets(owner_names, lst_names)
        summary["lst_root"] = root
        summary["sourcegraph_rev"] = branch
        summary["files_scanned"] = scanned
        summary["file_errors"] = errors[:20]
        summary["can_edit"] = can_edit_configuration(current_role())
        return jsonify(summary)

    @app.route("/mcp/regression/configuration/access", methods=["GET"])
    @jwt_required
    def configuration_access_get():
        role = current_role()
        denied = forbid(can_manage_access(role), "Only Admin and Super admin can view access settings")
        if denied:
            return denied
        doc = load_access_control()
        username, email, team = _actor()
        return jsonify({
            "role": role,
            "team": team,
            "super_admins": doc.get("super_admins") if role == ROLE_SUPER else [],
            "teams": doc.get("teams") if role == ROLE_SUPER else {team: (doc.get("teams") or {}).get(team)},
            "actor": username or email,
        })

    @app.route("/mcp/regression/configuration/access", methods=["POST"])
    @jwt_required
    def configuration_access_assign():
        body = request.get_json(silent=True) or {}
        username, email, team = _actor()
        target_team = (body.get("team") or team or "").strip()
        try:
            doc = assign_role(username, email, team, body.get("username") or "", body.get("role") or "", target_team)
        except AccessError as exc:
            return _json_error(exc)
        return jsonify({"ok": True, "team": target_team, "teams": doc.get("teams"), "super_admins": doc.get("super_admins")})

    @app.route("/mcp/regression/configuration/onboard", methods=["GET"])
    @jwt_required
    def configuration_onboard_get():
        role = current_role()
        denied = forbid(can_onboard(role), "Only Super admin can onboard a team")
        if denied:
            return denied
        teams = []
        for record in load_teams_document().get("teams") or []:
            if not isinstance(record, dict):
                continue
            profile = profile_from_record(record)
            profile["tcms_url"] = build_tcms_url(profile)
            teams.append(profile)
        return jsonify({"teams": teams, "role": role})

    @app.route("/mcp/regression/configuration/onboard", methods=["POST"])
    @jwt_required
    def configuration_onboard_create():
        denied = forbid(can_onboard(current_role()), "Only Super admin can onboard a team")
        if denied:
            return denied
        body = request.get_json(silent=True) or {}
        try:
            profile = create_team(body)
        except TeamProfileError as exc:
            return _json_error(exc)
        return jsonify(profile), 201

    @app.route("/mcp/regression/configuration/teams/<team_id>", methods=["PUT"])
    @jwt_required
    def configuration_team_update(team_id):
        denied = forbid(can_onboard(current_role()), "Only Super admin can edit team endpoints")
        if denied:
            return denied
        body = request.get_json(silent=True) or {}
        try:
            profile = update_team(team_id, body)
        except TeamProfileError as exc:
            return _json_error(exc)
        return jsonify(profile)


def _collect_lst_names(root, rev, repo):
    from release_dashboard import _list_entries, _sourcegraph_token

    token = _sourcegraph_token()
    if not token:
        raise OwnerStoreError(
            "Sourcegraph token missing. Add it in Settings or set SOURCEGRAPH_TOKEN.",
            400,
        )

    def list_entries(folder):
        return _list_entries(folder, rev, token)

    def read_blob(path):
        from test_flask import _query_revision_blob
        return _query_revision_blob(repo, rev, path)

    names = []
    seen = set()
    errors = []
    files = []
    stack = [root.strip("/")]
    visited = set()
    while stack and len(files) < _MAX_LST_FILES:
        folder = stack.pop()
        if not folder or folder in visited:
            continue
        visited.add(folder)
        try:
            entries = list_entries(folder) or []
        except Exception as exc:
            errors.append({"path": folder, "error": str(exc)})
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if entry.get("isDirectory"):
                child = entry.get("path") or ""
                if child:
                    stack.append(str(child).strip("/"))
                continue
            name = str(entry.get("name") or "")
            if name.lower().endswith(".lst"):
                files.append(entry.get("path") or "%s/%s" % (folder, name))
                if len(files) >= _MAX_LST_FILES:
                    break
    from gerrit_lst_cr import lst_test_names

    for path in files:
        status, content, err = read_blob(path)
        if status != "ok":
            errors.append({"path": path, "error": err or status})
            continue
        for test_name in lst_test_names(content or ""):
            if test_name not in seen:
                seen.add(test_name)
                names.append(test_name)
    return names, errors, len(files)
