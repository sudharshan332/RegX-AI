import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import api from "../api";
import { useAuth } from "../context/AuthContext";
import { canEditOwners, canManageAccess, canOnboard, roleLabel, roleOf } from "../utils/roles";
import { extractJitaTaskIds } from "../utils/jitaTaskIds";
import "./Configuration.css";

const OWNERS_API = "/mcp/regression/configuration/owners";
const ACCESS_API = "/mcp/regression/configuration/access";
const ONBOARD_API = "/mcp/regression/configuration/onboard";
const REGRESSION_CONFIG_API = "/mcp/regression/config";
const CONFIG_TAGS_API = "/mcp/regression/config/tags";
const TAG_EXTRA_API = "/mcp/regression/config/tag-extra-task-ids";
const BRANCH_SEARCH_API = "/mcp/regression/dynamic-jp/search-branches";

const EMPTY_TEAM = {
  id: "",
  name: "",
  description: "",
  milestone: "7.7",
  tcms_team: "",
  test_set_prefix: "",
  time: "overall",
  time_start: "",
  type: "All",
  category: "FunctionalTest",
  sourcegraph_rev: "ganges-7.7-stable",
  lst_root: "",
};

function errorText(err, fallback) {
  return err?.response?.data?.error || err?.message || fallback;
}

const EMPTY_BUCKET = {
  matched: "No matched testcases on this branch.",
  in_lst_no_owner: "Nothing in the LST is missing an owner.",
  in_owner_list_not_in_lst: "Every owner-list name is in the LST.",
};

function ownerForName(entries, name) {
  for (const entry of entries || []) {
    if ((entry.testcases || []).includes(name)) return entry.owner || "";
  }
  return "";
}

function compareRows(bucket, compare, entries) {
  if (!compare || !bucket) return [];
  if (bucket === "matched") {
    return (compare.matched || []).map((row) => ({
      key: `matched:${row.stored_name || row.testcase}`,
      testcase: row.testcase || "",
      storedName: row.stored_name || row.testcase || "",
      owner: row.owner || "",
    }));
  }
  if (bucket === "in_lst_no_owner") {
    return (compare.in_lst_no_owner || []).map((name) => ({
      key: `unowned:${name}`,
      testcase: name,
      storedName: name,
      owner: "",
    }));
  }
  return (compare.in_owner_list_not_in_lst || []).map((name) => {
    const owner = ownerForName(entries, name);
    return {
      key: `stale:${owner}:${name}`,
      testcase: name,
      storedName: name,
      owner,
    };
  });
}

function filterDirectory(entries, query) {
  const q = query.trim().toLowerCase();
  if (!q) return entries || [];
  return (entries || []).flatMap((entry) => {
    const owner = String(entry.owner || "");
    const tests = entry.testcases || [];
    if (owner.toLowerCase().includes(q)) return [entry];
    const matched = tests.filter((name) => String(name).toLowerCase().includes(q));
    if (!matched.length) return [];
    return [{ ...entry, testcases: matched }];
  });
}

function matchesPipeFilter(row, raw) {
  const tokens = String(raw || "")
    .split("|")
    .map((s) => s.trim().toLowerCase())
    .filter(Boolean);
  if (!tokens.length) return true;
  const testcase = String(row.testcase || "").toLowerCase();
  const owner = String(row.owner || "").toLowerCase();
  return tokens.some((t) => testcase.includes(t) || owner.includes(t));
}

function BranchSearch({ value, onChange, disabled }) {
  const [results, setResults] = useState([]);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState(false);
  const timer = useRef(null);
  const reqId = useRef(0);

  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
  }, []);

  const search = (query) => {
    if (timer.current) clearTimeout(timer.current);
    const text = (query || "").trim();
    if (text.length < 2) {
      setResults([]);
      setLoading(false);
      setOpen(false);
      return;
    }
    setLoading(true);
    setOpen(true);
    timer.current = setTimeout(async () => {
      const id = ++reqId.current;
      try {
        const response = await api.post(BRANCH_SEARCH_API, { query: text });
        if (id !== reqId.current) return;
        const branches = Array.isArray(response.data?.branches) ? response.data.branches : [];
        setResults(branches);
        setOpen(branches.length > 0);
      } catch {
        if (id !== reqId.current) return;
        setResults([]);
        setOpen(false);
      } finally {
        if (id === reqId.current) setLoading(false);
      }
    }, 300);
  };

  return (
    <div className="owners-branch">
      <label htmlFor="owners-branch-input">Branch</label>
      <div className="owners-branch-input">
        <input
          id="owners-branch-input"
          type="text"
          value={value}
          disabled={disabled}
          placeholder="Type to search (e.g., master, ganges-7.6)"
          onChange={(event) => {
            const next = event.target.value;
            onChange(next);
            search(next);
          }}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
        />
        {open && results.length > 0 && (
          <div className="owners-branch-results" role="listbox">
            {results.map((name) => (
              <button
                key={name}
                type="button"
                role="option"
                className={value === name ? "is-selected" : ""}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => {
                  onChange(name);
                  setResults([]);
                  setOpen(false);
                }}
              >
                {name}
              </button>
            ))}
          </div>
        )}
      </div>
      {loading && <small className="owners-branch-status">Searching...</small>}
    </div>
  );
}

function OwnerSelect({ ownerName, checked, indeterminate, onChange, disabled }) {
  const ref = useRef(null);
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = Boolean(indeterminate);
  }, [indeterminate]);
  return (
    <input
      ref={ref}
      type="checkbox"
      aria-label={`Select testcases for ${ownerName}`}
      checked={checked}
      disabled={disabled}
      onClick={(event) => event.stopPropagation()}
      onChange={onChange}
    />
  );
}

function SelectAll({ checked, indeterminate, onChange, disabled }) {
  const ref = useRef(null);
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = Boolean(indeterminate);
  }, [indeterminate]);
  return (
    <label className="owners-check">
      <input
        ref={ref}
        type="checkbox"
        aria-label="Select all"
        checked={checked}
        disabled={disabled}
        onChange={onChange}
      />
      Select all
    </label>
  );
}

export default function Configuration() {
  const { user } = useAuth();
  const role = roleOf(user);
  const editOwners = canEditOwners(user);
  const manageAccess = canManageAccess(user);
  const onboard = canOnboard(user);
  const sections = useMemo(() => {
    const items = [{ id: "owners", label: "Regression Owners" }];
    if (editOwners) items.push({ id: "jita-tags", label: "JITA Tag Management" });
    if (manageAccess) items.push({ id: "access", label: "Access" });
    if (onboard) items.push({ id: "onboard", label: "Onboard" });
    return items;
  }, [editOwners, manageAccess, onboard]);
  const [section, setSection] = useState("owners");

  return (
    <div className="config-page">
      <header className="config-header">
        <div>
          <h2>Configuration</h2>
          <p>Regression owners, JITA tags, access, and team onboarding. Your role is {roleLabel(role)}.</p>
        </div>
      </header>
      <div className="config-tabs">
        {sections.map((item) => (
          <button
            key={item.id}
            type="button"
            className={section === item.id ? "is-active" : ""}
            onClick={() => setSection(item.id)}
          >
            {item.label}
          </button>
        ))}
      </div>
      {section === "owners" && (
        <OwnersSection canEdit={editOwners} canRemove={manageAccess} teamId={user?.team} />
      )}
      {section === "jita-tags" && editOwners && <JitaTagSection />}
      {section === "access" && manageAccess && <AccessSection isSuper={onboard} teamId={user?.team} />}
      {section === "onboard" && onboard && <OnboardSection />}
    </div>
  );
}

function JitaTagSection() {
  const [tags, setTags] = useState([]);
  const [mode, setMode] = useState("existing");
  const [selectedTag, setSelectedTag] = useState("");
  const [newTag, setNewTag] = useState("");
  const [taskText, setTaskText] = useState("");
  const [extras, setExtras] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");

  const loadTags = useCallback(async () => {
    const res = await api.get(REGRESSION_CONFIG_API);
    const list = Array.isArray(res.data?.added_tags) ? res.data.added_tags : [];
    setTags(list);
    setSelectedTag((current) => (current && list.includes(current) ? current : (list[0] || "")));
    return list;
  }, []);

  const fetchExtras = useCallback(async (tagName) => {
    if (!tagName) return [];
    const res = await api.get(TAG_EXTRA_API, { params: { tag: tagName } });
    return Array.isArray(res.data?.task_ids) ? res.data.task_ids : [];
  }, []);

  useEffect(() => {
    loadTags().catch((err) => setError(errorText(err, "Could not load tags")));
  }, [loadTags]);

  useEffect(() => {
    if (mode !== "existing" || !selectedTag) {
      setExtras([]);
      return undefined;
    }
    let cancelled = false;
    fetchExtras(selectedTag)
      .then((ids) => { if (!cancelled) setExtras(ids); })
      .catch((err) => {
        if (!cancelled) setError(errorText(err, "Could not load task IDs for this tag"));
      });
    return () => { cancelled = true; };
  }, [mode, selectedTag, fetchExtras]);

  const activeTag = (mode === "existing" ? selectedTag : newTag).trim();

  const apply = async (action) => {
    setError("");
    setStatus("");
    if (!activeTag) {
      setError(mode === "existing" ? "Select a tag." : "Enter a new tag name.");
      return;
    }
    const ids = extractJitaTaskIds(taskText.replace(/[\n;]+/g, ","));
    if (!ids.length) {
      setError("Paste at least one JITA task ID or a JITA results link.");
      return;
    }
    setBusy(true);
    try {
      if (action === "add" && !tags.includes(activeTag)) {
        const created = await api.post(CONFIG_TAGS_API, { tag: activeTag });
        setTags(created.data?.added_tags || []);
      }
      const body = action === "remove"
        ? { action: "remove", tag: activeTag, task_ids: ids, remove_tag_from_jita: true }
        : { tag: activeTag, task_ids: ids, validate_tag: true, add_missing_tag: true };
      const res = await api.post(TAG_EXTRA_API, body, { timeout: 90000 });
      const data = res.data || {};
      if (action === "remove") {
        const removed = data.removed || data.untagged_now || [];
        const failed = data.untag_failed || [];
        const parts = [];
        if (removed.length) parts.push(`Removed ${removed.length} from ${activeTag}`);
        if (failed.length) parts.push(`Tag strip failed: ${failed.join(", ")}`);
        setStatus(parts.join(". ") || `Updated ${activeTag}.`);
      } else {
        const accepted = data.newly_added || [];
        const notFound = data.rejected_not_found || [];
        const tagFailed = data.rejected_wrong_tag || [];
        const parts = [];
        if (accepted.length) parts.push(`Added ${accepted.length} to ${activeTag}`);
        if (!accepted.length && data.success) parts.push(`Task IDs are already on ${activeTag}`);
        if (notFound.length) parts.push(`Not present: ${notFound.join(", ")}`);
        if (tagFailed.length) parts.push(`Tag apply failed: ${tagFailed.join(", ")}`);
        setStatus(parts.join(". ") || `Updated ${activeTag}.`);
      }
      setTaskText("");
      if (mode === "new") {
        setMode("existing");
        setSelectedTag(activeTag);
        setNewTag("");
      }
      await loadTags();
      setExtras(await fetchExtras(activeTag));
    } catch (err) {
      setError(errorText(err, action === "remove" ? "Could not remove task IDs" : "Could not add task IDs"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="config-section">
      <form className="config-form" onSubmit={(event) => event.preventDefault()}>
        <div className="config-choice">
          <label>
            <input
              type="radio"
              name="jita-tag-mode"
              checked={mode === "existing"}
              onChange={() => setMode("existing")}
            />
            Existing tag
          </label>
          <label>
            <input
              type="radio"
              name="jita-tag-mode"
              checked={mode === "new"}
              onChange={() => setMode("new")}
            />
            New tag
          </label>
        </div>
        {mode === "existing" ? (
          <label>
            Tag
            <select value={selectedTag} onChange={(e) => setSelectedTag(e.target.value)}>
              <option value="">Select a tag</option>
              {tags.map((tagName) => (
                <option key={tagName} value={tagName}>{tagName}</option>
              ))}
            </select>
          </label>
        ) : (
          <label>
            New tag name
            <input
              value={newTag}
              onChange={(e) => setNewTag(e.target.value)}
              placeholder="tester tag name"
            />
          </label>
        )}
        <label>
          Task IDs or JITA link
          <textarea
            value={taskText}
            onChange={(e) => setTaskText(e.target.value)}
            rows={4}
            placeholder="Comma-separated task IDs or a JITA results link"
          />
        </label>
        <div className="config-inline">
          <button
            type="button"
            className="is-primary"
            disabled={busy || !activeTag || !taskText.trim()}
            onClick={() => apply("add")}
          >
            {busy ? "Working..." : "Add"}
          </button>
          <button
            type="button"
            className="is-danger"
            disabled={busy || mode !== "existing" || !selectedTag || !taskText.trim()}
            onClick={() => apply("remove")}
          >
            Remove
          </button>
        </div>
        <p className="config-hint">
          Add appends the task IDs to the selected tag. A new name is created first, then the IDs are added. Remove strips the tester tag from those tasks.
        </p>
      </form>
      {error && <div className="config-error">{error}</div>}
      {status && <div className="config-status">{status}</div>}
      {mode === "existing" && selectedTag && (
        <div>
          <h3>Saved task IDs for {selectedTag}</h3>
          {extras.length === 0 ? (
            <p className="config-hint">No extra task IDs saved for this tag.</p>
          ) : (
            <ul className="config-id-list">
              {extras.map((taskId) => <li key={taskId}>{taskId}</li>)}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}

function ownerTestKey(ownerName, testcase) {
  return `${ownerName}\0${testcase}`;
}

function OwnersSection({ canEdit, canRemove, teamId }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [owner, setOwner] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [comparing, setComparing] = useState(false);
  const [compare, setCompare] = useState(null);
  const [bucket, setBucket] = useState("");
  const [branch, setBranch] = useState("");
  const [assignOwner, setAssignOwner] = useState("");
  const [selected, setSelected] = useState(() => new Set());
  const [filter, setFilter] = useState("");
  const [directoryQuery, setDirectoryQuery] = useState("");
  const [directorySelected, setDirectorySelected] = useState(() => new Set());

  const load = useCallback(async () => {
    const res = await api.get(OWNERS_API);
    setData(res.data);
    return res.data;
  }, []);

  useEffect(() => {
    load().catch((err) => setError(errorText(err, "Could not load owners")));
  }, [load]);

  useEffect(() => {
    const rev = (data?.sourcegraph_rev || "").trim();
    if (!rev) return;
    setBranch((current) => current || rev);
  }, [data]);

  useEffect(() => {
    setSelected(new Set());
    setFilter("");
  }, [bucket, compare]);

  const save = async (event) => {
    event.preventDefault();
    setBusy(true);
    setStatus("");
    setError("");
    try {
      const res = await api.post(OWNERS_API, { owner, testcases_text: text });
      const body = res.data || {};
      setStatus(`Saved ${body.parsed_count || 0} testcases. Added ${body.added || 0}, moved ${body.moved || 0}.`);
      setText("");
      await load();
    } catch (err) {
      setError(errorText(err, "Could not save owners"));
    } finally {
      setBusy(false);
    }
  };

  const importCsv = async () => {
    setBusy(true);
    setError("");
    try {
      const res = await api.post(`${OWNERS_API}/import`);
      setStatus(`Imported ${res.data?.imported || 0} testcases from CSV.`);
      await load();
    } catch (err) {
      setError(errorText(err, "Import failed"));
    } finally {
      setBusy(false);
    }
  };

  const download = async () => {
    const res = await api.get(`${OWNERS_API}/export`, { responseType: "blob" });
    const url = window.URL.createObjectURL(res.data);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${teamId || "team"}_Regression_Owner.csv`;
    link.click();
    window.URL.revokeObjectURL(url);
  };

  const runCompare = async (branchName = branch) => {
    const rev = (branchName || "").trim();
    if (!rev) return;
    setComparing(true);
    setBusy(true);
    setError("");
    try {
      const res = await api.post(`${OWNERS_API}/compare`, { branch: rev });
      setCompare(res.data);
      setBucket("matched");
    } catch (err) {
      setError(errorText(err, "Compare failed"));
    } finally {
      setComparing(false);
      setBusy(false);
    }
  };

  const rows = useMemo(
    () => compareRows(bucket, compare, data?.entries),
    [bucket, compare, data],
  );
  const filtered = useMemo(() => {
    const q = filter.trim();
    if (!q) return rows;
    if (bucket === "in_lst_no_owner" && q.includes("|")) {
      return rows.filter((row) => matchesPipeFilter(row, q));
    }
    if (bucket === "in_lst_no_owner") {
      const tokens = q.toLowerCase().split("|").map((s) => s.trim()).filter(Boolean);
      if (tokens.length > 1) {
        return rows.filter((row) => tokens.some((t) => row.testcase.toLowerCase().includes(t) || row.owner.toLowerCase().includes(t)));
      }
    }
    const lower = q.toLowerCase();
    return rows.filter((row) => (
      row.testcase.toLowerCase().includes(lower) || row.owner.toLowerCase().includes(lower)
    ));
  }, [rows, filter, bucket]);
  const selectedRows = rows.filter((row) => selected.has(row.key));
  const removable = selectedRows.filter((row) => row.owner && row.storedName);
  const allFiltered = filtered.length > 0 && filtered.every((row) => selected.has(row.key));
  const someFiltered = filtered.some((row) => selected.has(row.key));
  const directory = filterDirectory(data?.entries || [], directoryQuery);
  const ownerOptions = useMemo(() => {
    const owners = new Set((data?.entries || []).map((e) => String(e.owner || "").trim()).filter(Boolean));
    return [...owners].sort((a, b) => a.localeCompare(b));
  }, [data]);
  const counts = compare?.counts || {};
  const fileErrors = compare?.file_errors || [];

  const toggleKey = (key) => {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const toggleAll = () => {
    setSelected((current) => {
      const next = new Set(current);
      const keys = filtered.map((row) => row.key);
      const allOn = keys.length > 0 && keys.every((key) => next.has(key));
      keys.forEach((key) => (allOn ? next.delete(key) : next.add(key)));
      return next;
    });
  };

  const assignSelected = async () => {
    const names = selectedRows.map((row) => row.testcase).filter(Boolean);
    if (!assignOwner.trim() || names.length === 0) return;
    setBusy(true);
    setError("");
    try {
      await api.post(OWNERS_API, { owner: assignOwner, testcases_text: names.join("\n") });
      setStatus(`Assigned ${names.length} unmatched LST testcases to ${assignOwner.trim()}.`);
      setAssignOwner("");
      await load();
      await runCompare(branch);
    } catch (err) {
      setError(errorText(err, "Could not assign owner"));
      setBusy(false);
    }
  };

  const removeSelected = async () => {
    if (!removable.length) return;
    const count = removable.length;
    const noun = count === 1 ? "testcase" : "testcases";
    if (!window.confirm(`Remove ${count} ${noun} from their owners?`)) return;
    setBusy(true);
    setError("");
    try {
      await api.delete(OWNERS_API, {
        data: {
          items: removable.map((row) => ({ owner: row.owner, testcase: row.storedName })),
        },
      });
      setStatus(`Removed ${count} ${noun}.`);
      await load();
      await runCompare(branch);
    } catch (err) {
      setError(errorText(err, "Could not remove testcases"));
      setBusy(false);
    }
  };

  const removeOwner = async (ownerName) => {
    const label = ownerName || "this owner";
    if (!window.confirm(`Remove ${label} and every testcase mapped to them?`)) return;
    setError("");
    setBusy(true);
    try {
      await api.delete(OWNERS_API, { data: { owner: ownerName } });
      setDirectorySelected((current) => {
        const next = new Set(current);
        [...next].forEach((key) => {
          if (key.startsWith(`${ownerName}\0`)) next.delete(key);
        });
        return next;
      });
      setStatus(`Removed owner ${label}.`);
      await load();
    } catch (err) {
      setError(errorText(err, "Could not remove owner"));
    } finally {
      setBusy(false);
    }
  };

  const toggleDirectoryKey = (key) => {
    setDirectorySelected((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const toggleOwnerCases = (ownerName, names) => {
    setDirectorySelected((current) => {
      const next = new Set(current);
      const keys = names.map((name) => ownerTestKey(ownerName, name));
      const allOn = keys.length > 0 && keys.every((key) => next.has(key));
      keys.forEach((key) => (allOn ? next.delete(key) : next.add(key)));
      return next;
    });
  };

  const removeOwnerCases = async (ownerName, names) => {
    const items = names
      .filter((name) => directorySelected.has(ownerTestKey(ownerName, name)))
      .map((name) => ({ owner: ownerName, testcase: name }));
    if (!items.length) return;
    const count = items.length;
    const noun = count === 1 ? "testcase" : "testcases";
    if (!window.confirm(`Remove ${count} ${noun} from ${ownerName}?`)) return;
    setBusy(true);
    setError("");
    try {
      await api.delete(OWNERS_API, { data: { items } });
      setDirectorySelected((current) => {
        const next = new Set(current);
        items.forEach((item) => next.delete(ownerTestKey(item.owner, item.testcase)));
        return next;
      });
      setStatus(`Removed ${count} ${noun} from ${ownerName}.`);
      await load();
    } catch (err) {
      setError(errorText(err, "Could not remove testcases"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="config-section">
      {error && <div className="config-error">{error}</div>}
      {status && <div className="config-status">{status}</div>}
      <section className="owners-card">
        <div>
          <h3>Compare with LST</h3>
          <p className="config-hint">
            {data?.lst_root
              ? `Reads .lst files under ${data.lst_root} on the branch you enter.`
              : "Reads .lst files on the branch you enter."}
          </p>
        </div>
        <div className="owners-compare-bar">
          <BranchSearch value={branch} onChange={setBranch} disabled={busy} />
          <button
            type="button"
            className="is-primary"
            onClick={() => runCompare()}
            disabled={!branch || busy}
          >
            {comparing ? "Comparing..." : "Compare with LST"}
          </button>
        </div>
        {compare && (
          <>
            <p className="owners-meta">
              Compared with {compare.sourcegraph_rev}. LST root {compare.lst_root || "—"}. {compare.files_scanned || 0} files scanned.
            </p>
            {fileErrors.length > 0 && (
              <details className="owners-errors">
                <summary>{fileErrors.length} file {fileErrors.length === 1 ? "error" : "errors"}</summary>
                <ul>
                  {fileErrors.map((item, index) => (
                    <li key={`${item.path || "file"}-${index}`}>{item.path}: {item.error}</li>
                  ))}
                </ul>
              </details>
            )}
            <div className="config-summary">
              <button type="button" className={bucket === "matched" ? "is-active" : ""} onClick={() => setBucket("matched")}>
                Matched {counts.matched || 0}
              </button>
              <button type="button" className={bucket === "in_lst_no_owner" ? "is-active" : ""} onClick={() => setBucket("in_lst_no_owner")}>
                In LST, no owner {counts.in_lst_no_owner || 0}
              </button>
              <button type="button" className={bucket === "in_owner_list_not_in_lst" ? "is-active" : ""} onClick={() => setBucket("in_owner_list_not_in_lst")}>
                In owner list, not in LST {counts.in_owner_list_not_in_lst || 0}
              </button>
            </div>
            {bucket && (
              <div className="owners-results">
                <div className="owners-results-bar">
                  {((canEdit && bucket === "in_lst_no_owner") || (canRemove && bucket !== "in_lst_no_owner")) && (
                    <SelectAll
                      checked={allFiltered}
                      indeterminate={!allFiltered && someFiltered}
                      onChange={toggleAll}
                      disabled={!filtered.length || busy}
                    />
                  )}
                  <span className="owners-count">{filtered.length} testcases</span>
                  <input
                    value={filter}
                    onChange={(e) => setFilter(e.target.value)}
                    placeholder={bucket === "in_lst_no_owner" ? "Filter testcases (use | for multiple, e.g. rdma|nike)" : "Filter testcases"}
                    aria-label="Filter testcases"
                  />
                </div>
                {canRemove && bucket !== "in_lst_no_owner" && (
                  <button
                    type="button"
                    className="is-danger"
                    onClick={removeSelected}
                    disabled={busy || !removable.length}
                  >
                    Remove selected{removable.length ? ` (${removable.length})` : ""}
                  </button>
                )}
                {canEdit && bucket === "in_lst_no_owner" && (
                  <div className="config-inline">
                    <select
                      value={assignOwner}
                      onChange={(e) => setAssignOwner(e.target.value)}
                      disabled={busy}
                      aria-label="Owner for selected testcases"
                    >
                      <option value="">Select owner</option>
                      {ownerOptions.map((name) => (
                        <option key={name} value={name}>{name}</option>
                      ))}
                    </select>
                    <button
                      type="button"
                      onClick={assignSelected}
                      disabled={busy || !assignOwner.trim() || !selectedRows.length}
                    >
                      Assign owner
                    </button>
                  </div>
                )}
                {rows.length === 0 ? (
                  <p className="config-hint">{EMPTY_BUCKET[bucket]}</p>
                ) : filtered.length === 0 ? (
                  <p className="config-hint">No testcases match this filter.</p>
                ) : (
                  <ul className="owners-rows">
                    {filtered.map((row) => (
                      <li key={row.key}>
                        {((canEdit && bucket === "in_lst_no_owner") || (canRemove && bucket !== "in_lst_no_owner")) ? (
                          <label>
                            <input
                              type="checkbox"
                              aria-label={row.testcase}
                              checked={selected.has(row.key)}
                              onChange={() => toggleKey(row.key)}
                            />
                            <span className="owners-name">{row.testcase}</span>
                          </label>
                        ) : (
                          <span className="owners-name">{row.testcase}</span>
                        )}
                        {row.owner && <span className="owners-owner">{row.owner}</span>}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </>
        )}
      </section>
      {canEdit && (
        <form className="owners-card config-form" onSubmit={save}>
          <h3>Add owner</h3>
          <label>
            Regression owner
            <input value={owner} onChange={(e) => setOwner(e.target.value)} placeholder="jane.doe" required />
          </label>
          <label>
            Testcase names
            <textarea
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={6}
              placeholder="Paste names separated by commas, spaces, or new lines"
              required
            />
          </label>
          <p className="config-hint">Paste names separated by commas, spaces, or new lines.</p>
          <button type="submit" className="is-primary" disabled={busy}>Add owner</button>
        </form>
      )}
      <section className="owners-card">
        <div className="owners-card-head">
          <div>
            <h3>Regression owners</h3>
            <p className="config-hint">{data?.testcase_count || 0} testcases</p>
          </div>
          <div className="config-inline">
            <button type="button" onClick={download}>Download CSV</button>
            {canEdit && data && !data.imported_from_csv && data.csv_present && (
              <button type="button" onClick={importCsv} disabled={busy}>Import CSV once</button>
            )}
          </div>
        </div>
        <input
          value={directoryQuery}
          onChange={(e) => setDirectoryQuery(e.target.value)}
          placeholder="Search owners or testcases"
          aria-label="Search owners or testcases"
        />
        <div className="config-owner-list">
          {directory.map((entry) => {
            const names = entry.testcases || [];
            const selectedCount = names.filter((name) => directorySelected.has(ownerTestKey(entry.owner, name))).length;
            const allOn = names.length > 0 && selectedCount === names.length;
            const someOn = selectedCount > 0 && !allOn;
            return (
            <details key={entry.owner}>
              <summary>
                <span className="owners-summary-main">
                  {canRemove && (
                    <OwnerSelect
                      ownerName={entry.owner}
                      checked={allOn}
                      indeterminate={someOn}
                      disabled={busy || names.length === 0}
                      onChange={() => toggleOwnerCases(entry.owner, names)}
                    />
                  )}
                  <span>{entry.owner} ({names.length})</span>
                </span>
                {canRemove && (
                  <span className="owners-summary-actions">
                    <button
                      type="button"
                      className="is-danger"
                      disabled={busy || selectedCount === 0}
                      onClick={(event) => {
                        event.preventDefault();
                        event.stopPropagation();
                        removeOwnerCases(entry.owner, names);
                      }}
                    >
                      Remove{selectedCount ? ` (${selectedCount})` : ""}
                    </button>
                    <button
                      type="button"
                      className="is-danger"
                      disabled={busy}
                      onClick={(event) => {
                        event.preventDefault();
                        event.stopPropagation();
                        removeOwner(entry.owner);
                      }}
                    >
                      Remove owner
                    </button>
                  </span>
                )}
              </summary>
              <ul>
                {names.map((name) => {
                  const key = ownerTestKey(entry.owner, name);
                  return (
                    <li key={name}>
                      {canRemove ? (
                        <label>
                          <input
                            type="checkbox"
                            aria-label={name}
                            checked={directorySelected.has(key)}
                            onChange={() => toggleDirectoryKey(key)}
                          />
                          <span>{name}</span>
                        </label>
                      ) : (
                        <span>{name}</span>
                      )}
                    </li>
                  );
                })}
              </ul>
            </details>
            );
          })}
          {data && (data.entries || []).length === 0 && <p>No regression owners yet.</p>}
          {data && (data.entries || []).length > 0 && directory.length === 0 && (
            <p>No owners match this search.</p>
          )}
        </div>
      </section>
    </section>
  );
}

function AccessSection({ isSuper, teamId }) {
  const [data, setData] = useState(null);
  const [username, setUsername] = useState("");
  const [role, setRole] = useState("team_member");
  const [team, setTeam] = useState(teamId || "");
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");

  const load = useCallback(async () => {
    const res = await api.get(ACCESS_API);
    setData(res.data);
    if (!team && res.data?.team) setTeam(res.data.team);
  }, [team]);

  useEffect(() => {
    load().catch((err) => setError(errorText(err, "Could not load access")));
  }, [load]);

  const save = async (event) => {
    event.preventDefault();
    setError("");
    setStatus("");
    try {
      await api.post(ACCESS_API, { username, role, team: team || teamId });
      setStatus(`Updated ${username}.`);
      setUsername("");
      await load();
    } catch (err) {
      setError(errorText(err, "Could not update role"));
    }
  };

  const teamIds = Object.keys(data?.teams || {});
  const block = (data?.teams || {})[team || teamId] || {};

  return (
    <section className="config-section">
      {error && <div className="config-error">{error}</div>}
      {status && <div className="config-status">{status}</div>}
      <form className="config-form" onSubmit={save}>
        {isSuper && (
          <label>
            Team
            <select value={team} onChange={(e) => setTeam(e.target.value)}>
              {teamIds.map((id) => <option key={id} value={id}>{id}</option>)}
            </select>
          </label>
        )}
        <label>
          Username
          <input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="first.last" required />
        </label>
        <label>
          Role
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            {isSuper && <option value="admin">Admin</option>}
            {isSuper && <option value="super_admin">Super admin</option>}
            <option value="branch_owner">Branch Owner</option>
            <option value="team_member">Team member</option>
            <option value="view_member">View Member</option>
          </select>
        </label>
        <button type="submit">Save role</button>
      </form>
      {isSuper && (
        <p>Super admins: {(data?.super_admins || []).join(", ") || "none"}</p>
      )}
      <div className="config-owner-list">
        <p>Admins: {(block.admins || []).join(", ") || "none"}</p>
        <p>Branch Owners: {(block.branch_owners || []).join(", ") || "none"}</p>
        <p>Team members: {(block.team_members || []).join(", ") || "none"}</p>
      </div>
    </section>
  );
}

function OnboardSection() {
  const [form, setForm] = useState(EMPTY_TEAM);
  const [teams, setTeams] = useState([]);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [editing, setEditing] = useState("");

  const load = useCallback(async () => {
    const res = await api.get(ONBOARD_API);
    setTeams(res.data?.teams || []);
  }, []);

  useEffect(() => {
    load().catch((err) => setError(errorText(err, "Could not load teams")));
  }, [load]);

  const setField = (key, value) => setForm((prev) => ({ ...prev, [key]: value }));

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    setStatus("");
    try {
      if (editing) {
        await api.put(`/mcp/regression/configuration/teams/${editing}`, form);
        setStatus(`Updated ${editing}.`);
      } else {
        await api.post(ONBOARD_API, form);
        setStatus(`Created ${form.id}. It is now on the login page.`);
        setForm(EMPTY_TEAM);
      }
      setEditing("");
      await load();
    } catch (err) {
      setError(errorText(err, "Could not save team"));
    }
  };

  const edit = (profile) => {
    setEditing(profile.id);
    setForm({
      id: profile.id,
      name: profile.name || "",
      description: profile.description || "",
      milestone: profile.milestone || "7.7",
      tcms_team: profile.tcms_team || "",
      test_set_prefix: profile.test_set_prefix || "",
      time: profile.time || "overall",
      time_start: profile.time_start || "",
      type: profile.type || "All",
      category: profile.category || "All",
      sourcegraph_rev: profile.sourcegraph_rev || "",
      lst_root: profile.lst_root || "",
    });
  };

  return (
    <section className="config-section">
      {error && <div className="config-error">{error}</div>}
      {status && <div className="config-status">{status}</div>}
      <form className="config-form config-grid" onSubmit={submit}>
        <label>Team id<input value={form.id} onChange={(e) => setField("id", e.target.value)} required disabled={!!editing} /></label>
        <label>Display name<input value={form.name} onChange={(e) => setField("name", e.target.value)} required /></label>
        <label>TCMS milestone<input value={form.milestone} onChange={(e) => setField("milestone", e.target.value)} required /></label>
        <label>TCMS team<input value={form.tcms_team} onChange={(e) => setField("tcms_team", e.target.value)} placeholder="CPDB" required /></label>
        <label>Test-set prefix<input value={form.test_set_prefix} onChange={(e) => setField("test_set_prefix", e.target.value)} placeholder="test_sets/milestones/7.7/CPDB/" /></label>
        <label>
          Time
          <select value={form.time} onChange={(e) => setField("time", e.target.value)}>
            <option value="overall">Overall</option>
            <option value="date">Custom start date</option>
          </select>
        </label>
        {form.time === "date" && (
          <label>Start date<input type="date" value={form.time_start} onChange={(e) => setField("time_start", e.target.value)} required /></label>
        )}
        <label>
          Type
          <select value={form.type} onChange={(e) => setField("type", e.target.value)}>
            <option>All</option>
            <option>Regression</option>
            <option>Feat</option>
          </select>
        </label>
        <label>
          Category
          <select value={form.category} onChange={(e) => setField("category", e.target.value)}>
            <option>All</option>
            <option>FunctionalTest</option>
            <option>SystemTest</option>
          </select>
        </label>
        <label>Sourcegraph rev<input value={form.sourcegraph_rev} onChange={(e) => setField("sourcegraph_rev", e.target.value)} /></label>
        <label>LST root<input value={form.lst_root} onChange={(e) => setField("lst_root", e.target.value)} placeholder="test_sets/milestones/7.7/CPDB" /></label>
        <button type="submit">{editing ? "Update team" : "Create team"}</button>
      </form>
      <div className="config-owner-list">
        {teams.map((team) => (
          <article key={team.id}>
            <h3>{team.name} ({team.id})</h3>
            <p>TCMS team {team.milestone}/{team.tcms_team} · {team.type} · {team.category}</p>
            {team.tcms_url && <p><a href={team.tcms_url} target="_blank" rel="noreferrer">Open in TCMS</a></p>}
            <button type="button" onClick={() => edit(team)}>Edit endpoints</button>
          </article>
        ))}
      </div>
    </section>
  );
}
