import React, { useState, useRef, useEffect, useCallback } from 'react';
import api, { syncCursorAiSkills } from '../api';
import { API_BASE_URL } from '../config';
import { readRegressionScopeFromLocalStorage } from '../utils/regressionScope';
import AiMarkdown from '../components/AiMarkdown';
import KeyManagementPanel from '../components/KeyManagementPanel';
import { NAI_CHAT_MODELS, normalizeNaiModel, publishNaiModel } from '../naiModels';
import './CursorAI.css';

const API_BASE = `${API_BASE_URL}/mcp/regression/cursor-ai`;

const MODES = [
  { id: 'agent', label: 'Agent', description: 'Full implementation mode with tool access' },
  { id: 'plan', label: 'Plan', description: 'Read-only collaborative planning' },
  { id: 'debug', label: 'Debug', description: 'Systematic troubleshooting' },
  { id: 'ask', label: 'Ask', description: 'Explore code and answer questions' },
];

const MODELS = [
  { id: 'claude-sonnet-4-5', label: 'Claude Sonnet 4.5 (Fast)' },
  { id: 'claude-haiku-4-5', label: 'Claude Haiku 4.5 (Fastest)' },
  { id: 'claude-sonnet-4-6', label: 'Claude Sonnet 4.6' },
  { id: 'auto-smart', label: 'Auto (Smartest, slower)' },
];

const MCP_SERVERS = [
  { id: 'regx-data', name: 'RegX Data', description: 'Regression data (failed testcases, details, push analysis)' },
  { id: 'atlassian', name: 'Atlassian', description: 'Jira & Confluence integration' },
  { id: 'gw-sourcegraph', name: 'Sourcegraph', description: 'Code search across all repos' },
  { id: 'gw-jita', name: 'JITA', description: 'JITA log bundle access' },
  { id: 'gw-diamond', name: 'Diamond', description: 'Remote SSH access to Diamond storage' },
  { id: 'gw-glean', name: 'Glean', description: 'Internal knowledge search' },
  { id: 'gw-supportgpt', name: 'SupportGPT', description: 'RAG-based support knowledge base' },
  { id: 'gw-nurag', name: 'NuRAG', description: 'Advanced RAG with Knowledge Graph' },
  { id: 'gw-slack', name: 'Slack', description: 'Slack workspace integration' },
  { id: 'gw-panacea', name: 'Panacea', description: 'Automated RCA and Agentic Triage' },
  { id: 'gw-live-debug', name: 'Live Debug', description: 'Live debugging sessions' },
  { id: 'auto-handoff', name: 'Auto Handoff', description: 'Automated CR creation and handoff' },
];

const SOURCE_LABELS = {
  regression_context: 'Local data',
  local: 'Local data',
  rag: 'Local retrieval',
  ai: 'RAG + AI',
  cursor: 'Cursor',
  nai: 'NAI',
};

const SYNCABLE_SKILLS = [
  { id: 'triage-rdm-deployment-failure', label: 'triage-rdm-deployment-failure' },
  { id: 'triage-cdp-test-failure', label: 'triage-cdp-test-failure' },
  { id: 'glean-search', label: 'glean-search' },
  { id: 'gerrit-comment-resolver', label: 'gerrit-comment-resolver' },
];

// Stable identity for the current run selection; used to cache the regression
// context and only re-fetch when the tag / task_ids actually change.
function scopeKeyOf(scope) {
  if (!scope) return '';
  const ids = Array.isArray(scope.taskIds) ? scope.taskIds.join(',') : '';
  return `${scope.mode || ''}|${scope.tag || ''}|${ids}`;
}

export default function CursorAI() {
  const [mode, setMode] = useState('ask');
  const [model, setModel] = useState('claude-sonnet-4-5');
  const [naiModel, setNaiModel] = useState(
    () => normalizeNaiModel(localStorage.getItem('regx_nai_model'))
  );
  const [aiProvider, setAiProvider] = useState(
    () => localStorage.getItem('regx_ai_provider') || 'cursor'
  );
  const [streaming, setStreaming] = useState(false);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [showMcpPanel, setShowMcpPanel] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [mcpStatus, setMcpStatus] = useState(null);
  const [mcpStatusLoading, setMcpStatusLoading] = useState(false);
  const [mcpStatusError, setMcpStatusError] = useState('');
  const [syncingSkills, setSyncingSkills] = useState(false);
  const [syncResult, setSyncResult] = useState(null);
  const [chatAgentId, setChatAgentId] = useState(null);
  const [chatSessionId, setChatSessionId] = useState(null);
  const [warming, setWarming] = useState(false);
  const [providerSaving, setProviderSaving] = useState(false);
  const [regressionCtx, setRegressionCtx] = useState(null);
  // Default MCP off — enabling all servers made every chat cold-start slow.
  const [enabledServers, setEnabledServers] = useState(
    MCP_SERVERS.reduce((acc, s) => ({ ...acc, [s.id]: false }), {})
  );
  const messagesEndRef = useRef(null);
  const inputRef = useRef(null);
  const activeModels = aiProvider === 'nai' ? NAI_CHAT_MODELS : MODELS;
  const selectedModel = aiProvider === 'nai' ? naiModel : model;

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  // Pre-warm a chat agent so the first message resumes (~6s) not cold-starts (~16s).
  // Skip for NAI — Cursor Bridge warm is only used by the Cursor SDK path.
  const warmAgent = useCallback(async () => {
    if (aiProvider === 'nai') {
      setWarming(false);
      return;
    }
    setWarming(true);
    try {
      const { data } = await api.post(`${API_BASE}/chat-warm`, { model });
      if (data?.agent_id) {
        setChatAgentId(data.agent_id);
        setChatSessionId(data.session_id || null);
      }
    } catch (_) {
      // warm is best-effort; chat still works (just slower first message)
    } finally {
      setWarming(false);
    }
  }, [model, aiProvider]);

  // Load the active regression run summary so data questions ("success count")
  // are answered instantly from real numbers (no slow MCP round-trips).
  const loadRegressionContext = useCallback(async () => {
    try {
      const scope = readRegressionScopeFromLocalStorage();
      const hasScope = scope.tag || (scope.taskIds && scope.taskIds.length);
      const scopeKey = scopeKeyOf(scope);
      if (!hasScope) {
        setRegressionCtx(null);
        return null;
      }
      const params = { include_failed_names: 'true', failed_limit: 80 };
      if (scope.taskIds && scope.taskIds.length) params.task_ids = scope.taskIds.join(',');
      else if (scope.tag) params.tag = scope.tag;
      const { data } = await api.get(`${API_BASE_URL}/mcp/regression/qi-summary`, {
        params,
        timeout: 180000,
      });
      const ts = data.test_summary || {};
      const ss = data.status_summary || {};
      const branches = data.branch_summary || {};
      const failed = Array.isArray(data.failed_tests) ? data.failed_tests : [];
      const label = scope.tag || `${(scope.taskIds || []).length} task(s)`;
      // Prefer tag line; never dump hundreds of task IDs into chat context.
      const scopeLine = scope.tag
        ? `Scope — tag: ${scope.tag}`
        : `Scope — task_ids (${(scope.taskIds || []).length}) [ids omitted]`;

      const branchLines = Object.entries(branches)
        .map(([b, s]) => `  - ${b}: tasks=${s.total_tasks || 0}, tests=${s.total_tests || 0}, failed=${s.failed_tests || 0}`)
        .join('\n');

      const failedLines = failed
        .map((f) => `  - ${f.name}${f.branch ? ` [${f.branch}]` : ''}`)
        .join('\n');
      const failedTotal = ts.failed || 0;
      const failedHeader = `Failed testcases (showing ${failed.length} of ${failedTotal}):`;
      const failedMore = data.failed_tests_truncated && failedTotal > failed.length
        ? `\n  ...and ${failedTotal - failed.length} more not listed here.`
        : '';

      const ctxStr =
        `Regression run: ${label}\n` +
        `${scopeLine}\n` +
        `Total tasks: ${data.total_tasks || 0}\n` +
        `Task status — testing: ${ss.testing || 0}, completed: ${ss.completed || 0}, ` +
        `pending: ${ss.pending || 0}, with-failures: ${ss.failed || 0}\n` +
        `Test counts — total: ${ts.total || 0}, succeeded: ${ts.succeeded || 0}, ` +
        `failed: ${ts.failed || 0}, pending: ${ts.pending || 0}, running: ${ts.running || 0}, ` +
        `warning: ${ts.warning || 0}, skipped: ${ts.skipped || 0}, killed: ${ts.killed || 0}\n` +
        (branchLines ? `Per-branch:\n${branchLines}\n` : '') +
        (failed.length ? `${failedHeader}\n${failedLines}${failedMore}` : (failedTotal ? `${failedHeader}` : 'No failed testcases.'));

      const ctx = {
        label,
        ctxStr,
        scopeKey,
        tag: scope.tag || null,
        taskIds: scope.taskIds || [],
      };
      setRegressionCtx(ctx);
      return ctx;
    } catch (_) {
      setRegressionCtx(null);
      return null;
    }
  }, []);

  useEffect(() => {
    warmAgent();
    loadRegressionContext();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const loadMcpStatus = useCallback(async () => {
    setMcpStatusLoading(true);
    setMcpStatusError('');
    try {
      const { data } = await api.get(`${API_BASE}/mcp-servers`, { timeout: 60000 });
      setMcpStatus(data);
    } catch (err) {
      setMcpStatus(null);
      setMcpStatusError(err.response?.data?.error || 'Could not check MCP servers');
    } finally {
      setMcpStatusLoading(false);
    }
  }, []);

  useEffect(() => {
    if (showSettings) loadMcpStatus();
  }, [showSettings, loadMcpStatus]);

  useEffect(() => {
    const handleOpenSettings = () => {
      setShowSettings(true);
    };
    const handleProviderChanged = (evt) => {
      const next = evt?.detail || localStorage.getItem('regx_ai_provider') || 'cursor';
      setAiProvider(next);
    };
    const handleNaiModelChanged = (evt) => {
      setNaiModel(normalizeNaiModel(evt?.detail || localStorage.getItem('regx_nai_model')));
    };
    window.addEventListener('openCursorAiSettings', handleOpenSettings);
    window.addEventListener('regxAiProviderChanged', handleProviderChanged);
    window.addEventListener('regxNaiModelChanged', handleNaiModelChanged);
    return () => {
      window.removeEventListener('openCursorAiSettings', handleOpenSettings);
      window.removeEventListener('regxAiProviderChanged', handleProviderChanged);
      window.removeEventListener('regxNaiModelChanged', handleNaiModelChanged);
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const { data } = await api.get('/mcp/regression/user-keys');
        if (cancelled) return;
        const provider = data?.ai_provider === 'nai' ? 'nai' : 'cursor';
        const savedModel = publishNaiModel(data?.nai_model);
        setAiProvider(provider);
        setNaiModel(savedModel);
        localStorage.setItem('regx_ai_provider', provider);
      } catch (_) {
        /* keep local default */
      }
    })();
    return () => { cancelled = true; };
  }, []);

  const saveNaiModel = async (nextRaw) => {
    const next = normalizeNaiModel(nextRaw);
    if (!next || next === naiModel || providerSaving) return;
    setProviderSaving(true);
    try {
      await api.put('/mcp/regression/user-keys', { nai_model: next });
      setNaiModel(publishNaiModel(next));
    } catch (err) {
      alert(err.response?.data?.error || err.message || 'Failed to save NAI model');
    } finally {
      setProviderSaving(false);
    }
  };

  const switchAiProvider = async (next) => {
    if (!next || next === aiProvider || providerSaving) return;
    setProviderSaving(true);
    try {
      await api.put('/mcp/regression/user-keys', { ai_provider: next });
      setAiProvider(next);
      localStorage.setItem('regx_ai_provider', next);
      window.dispatchEvent(new CustomEvent('regxAiProviderChanged', { detail: next }));
      if (next === 'nai') {
        setChatAgentId(null);
        setChatSessionId(null);
      } else if (!MODELS.some((item) => item.id === model)) {
        setModel('claude-sonnet-4-5');
      }
    } catch (err) {
      alert(err.response?.data?.error || err.message || 'Failed to switch AI provider');
    } finally {
      setProviderSaving(false);
    }
  };

  const handleSend = async () => {
    const trimmed = input.trim();
    if (!trimmed || loading) return;

    const userMsg = { role: 'user', content: trimmed, timestamp: Date.now() };
    const outgoing = [...messages, userMsg];
    setMessages(prev => [...prev, userMsg]);
    setInput('');
    setLoading(true);
    setStreaming(false);

    const activeServers = Object.entries(enabledServers)
      .filter(([, v]) => v)
      .map(([k]) => k);

    // Replace the last (assistant/error) message so we can stream into it.
    const patchLast = (patch) =>
      setMessages(prev => prev.map((m, i) => (i === prev.length - 1 ? { ...m, ...patch } : m)));

    let assistantAdded = false;
    let acc = '';

    // Use the cached context for the selected run; only re-fetch when the
    // tag / task_ids changed since it was last loaded (avoids per-message latency).
    let ctx = regressionCtx;
    const currentScopeKey = scopeKeyOf(readRegressionScopeFromLocalStorage());
    if (!ctx || ctx.scopeKey !== currentScopeKey) {
      ctx = await loadRegressionContext();
    }
    const contextStr = ctx?.ctxStr || '';

    try {
      const token = localStorage.getItem('regx_auth_token');
      const response = await fetch(`${API_BASE}/chat-stream`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({
          messages: outgoing.map(m => ({ role: m.role, content: m.content })),
          mode,
          model: selectedModel,
          ai_provider: aiProvider,
          mcp_servers: activeServers,
          agent_id: chatAgentId || '',
          session_id: chatSessionId || '',
          regression_context: contextStr,
          tag: ctx?.tag || readRegressionScopeFromLocalStorage().tag || '',
          task_ids: ctx?.taskIds || readRegressionScopeFromLocalStorage().taskIds || [],
        }),
      });

      if (!response.ok || !response.body) {
        const errData = await response.json().catch(() => ({}));
        setMessages(prev => [...prev, {
          role: 'error',
          content: errData.error || `Request failed: ${response.status}`,
          timestamp: Date.now(),
        }]);
        setLoading(false);
        return;
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      const ensureAssistant = () => {
        if (!assistantAdded) {
          assistantAdded = true;
          setStreaming(true);
          setLoading(false);
          setMessages(prev => [...prev, {
            role: 'assistant',
            content: '',
            timestamp: Date.now(),
            mode,
            model: selectedModel,
            tools_used: [],
            source: '',
          }]);
        }
      };

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          let event;
          try { event = JSON.parse(line.slice(6)); } catch { continue; }

          if (event.type === 'delta') {
            ensureAssistant();
            acc += event.text || '';
            patchLast({ content: acc });
          } else if (event.type === 'done') {
            if (event.agent_id) setChatAgentId(event.agent_id);
            if (event.session_id) setChatSessionId(event.session_id);
            ensureAssistant();
            const finalReply = (event.reply && event.reply.trim()) || acc;
            patchLast({
              content: finalReply,
              ...(event.source ? { source: event.source } : {}),
            });
          } else if (event.type === 'error') {
            if (assistantAdded) {
              patchLast({ role: 'error', content: event.message || 'Chat failed' });
            } else {
              setMessages(prev => [...prev, {
                role: 'error',
                content: event.message || 'Chat failed',
                timestamp: Date.now(),
              }]);
            }
          }
        }
      }
    } catch (err) {
      if (assistantAdded) {
        patchLast({ role: 'error', content: err.message || 'Request failed' });
      } else {
        setMessages(prev => [...prev, {
          role: 'error',
          content: err.message || 'Request failed',
          timestamp: Date.now(),
        }]);
      }
    } finally {
      setLoading(false);
      setStreaming(false);
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (!loading && !streaming) handleSend();
    }
  };

  const clearChat = () => {
    setMessages([]);
    setChatAgentId(null);
    setChatSessionId(null);
    warmAgent();
    loadRegressionContext();
  };

  const handleSyncSkills = async () => {
    if (syncingSkills) return;
    setSyncingSkills(true);
    setSyncResult(null);
    try {
      const response = await syncCursorAiSkills(SYNCABLE_SKILLS.map(skill => skill.id));
      if (response.data.success) {
        setSyncResult({
          status: 'success',
          message: `Synced ${response.data.summary?.success_count || 0} skill(s).`,
          details: response.data.results || [],
        });
      } else {
        setSyncResult({
          status: 'error',
          message: response.data.error || 'Skill sync failed.',
          details: [],
        });
      }
    } catch (err) {
      setSyncResult({
        status: 'error',
        message: err.response?.data?.error || err.message || 'Skill sync failed.',
        details: [],
      });
    } finally {
      setSyncingSkills(false);
    }
  };

  const toggleServer = (serverId) => {
    setEnabledServers(prev => ({ ...prev, [serverId]: !prev[serverId] }));
  };

  const activeServerCount = Object.values(enabledServers).filter(Boolean).length;

  return (
    <div className="cursor-ai-container">
      {/* Header Controls */}
      <div className="cursor-ai-header">
        <div className="cursor-ai-title-row">
          <h1 className="cursor-ai-title">Cursor AI</h1>
          <div className="cursor-ai-controls">
            <div className="control-group">
              <label className="control-label">AI</label>
              <div className="mode-selector ai-provider-selector" role="group" aria-label="AI Provider">
                <button
                  className={`mode-btn ${aiProvider === 'cursor' ? 'active' : ''}`}
                  onClick={() => switchAiProvider('cursor')}
                  disabled={providerSaving}
                  title="Use Cursor SDK for AI operations"
                >
                  Cursor SDK
                </button>
                <button
                  className={`mode-btn ${aiProvider === 'nai' ? 'active' : ''}`}
                  onClick={() => switchAiProvider('nai')}
                  disabled={providerSaving}
                  title="Use Nutanix Enterprise AI (NAI) for AI operations"
                >
                  NAI
                </button>
              </div>
            </div>
            <div className="control-group">
              <label className="control-label">Mode</label>
              <div className="mode-selector">
                {MODES.map(m => (
                  <button
                    key={m.id}
                    className={`mode-btn ${mode === m.id ? 'active' : ''}`}
                    onClick={() => setMode(m.id)}
                    title={m.description}
                  >
                    {m.label}
                  </button>
                ))}
              </div>
            </div>
            <div className="control-group">
              <label className="control-label">Model</label>
              <select
                className="model-select"
                value={selectedModel}
                onChange={(e) => {
                  if (aiProvider === 'nai') saveNaiModel(e.target.value);
                  else setModel(e.target.value);
                }}
                disabled={aiProvider === 'nai' && providerSaving}
              >
                {activeModels.map(m => (
                  <option key={m.id} value={m.id}>{m.label}</option>
                ))}
              </select>
            </div>
            <button
              className={`mcp-toggle-btn ${showMcpPanel ? 'active' : ''}`}
              onClick={() => setShowMcpPanel(!showMcpPanel)}
              title="Toggle MCP Servers panel"
            >
              MCP ({activeServerCount}/{MCP_SERVERS.length})
            </button>
            <button className="clear-chat-btn" onClick={clearChat} title="Clear chat">
              Clear
            </button>
            <button
              className="settings-btn"
              onClick={() => setShowSettings(true)}
              title="Open user settings"
            >
              Settings
            </button>
          </div>
        </div>
      </div>

      <div className="cursor-ai-body">
        {/* MCP Servers Panel */}
        {showMcpPanel && (
          <div className="mcp-panel">
            <div className="mcp-panel-header">
              <h3>MCP Servers</h3>
              <span className="mcp-panel-count">{activeServerCount} active</span>
            </div>
            <div className="mcp-server-list">
              {MCP_SERVERS.map(server => (
                <label key={server.id} className="mcp-server-item">
                  <input
                    type="checkbox"
                    checked={enabledServers[server.id]}
                    onChange={() => toggleServer(server.id)}
                  />
                  <div className="mcp-server-info">
                    <span className="mcp-server-name">{server.name}</span>
                    <span className="mcp-server-desc">{server.description}</span>
                  </div>
                </label>
              ))}
            </div>
          </div>
        )}

        {/* Chat Messages */}
        <div className="cursor-ai-messages">
          {messages.length === 0 && (
            <div className="chat-empty-state">
              <div className="empty-icon">AI</div>
              <h2>Cursor AI Assistant</h2>
              <p>Ask questions, debug issues, plan implementations, or get help with regression analysis.</p>
              <div className="empty-hints">
                <div className="hint-item" onClick={() => setInput('Analyze the latest regression failures and suggest root causes')}>
                  Analyze regression failures
                </div>
                <div className="hint-item" onClick={() => setInput('Search Sourcegraph for recent changes to CDP test infrastructure')}>
                  Search code changes
                </div>
                <div className="hint-item" onClick={() => setInput('Check JITA logs for task ID and identify the failure pattern')}>
                  Check JITA logs
                </div>
                <div className="hint-item" onClick={() => setInput('Create a triage summary for the current regression run')}>
                  Create triage summary
                </div>
                <div className="hint-item" onClick={() => setInput('Who owns ENG-977205?')}>
                  Look up a ticket owner
                </div>
                <div className="hint-item" onClick={() => setInput('Was this test handed over?')}>
                  Check handover records
                </div>
              </div>
            </div>
          )}

          {messages.map((msg, idx) => (
            <div key={idx} className={`chat-message ${msg.role}`}>
              <div className="message-avatar">
                {msg.role === 'user' ? 'U' : msg.role === 'error' ? '!' : 'AI'}
              </div>
              <div className="message-body">
                {msg.role === 'assistant' && msg.tools_used?.length > 0 && (
                  <div className="message-tools">
                    {msg.tools_used.map((tool, i) => (
                      <span key={i} className="tool-badge">{tool}</span>
                    ))}
                  </div>
                )}
                <div className="message-content">
                  {msg.role === 'assistant' ? (
                    <AiMarkdown content={msg.content} />
                  ) : (
                    <pre className="user-message-text">{msg.content}</pre>
                  )}
                </div>
                {msg.role === 'assistant' && (
                  <div className="message-meta">
                    <span className="meta-mode">{msg.mode}</span>
                    <span className="meta-model">{msg.model}</span>
                    {msg.source && SOURCE_LABELS[msg.source] && (
                      <span className="meta-source">{SOURCE_LABELS[msg.source]}</span>
                    )}
                  </div>
                )}
              </div>
            </div>
          ))}

          {loading && (
            <div className="chat-message assistant loading">
              <div className="message-avatar">AI</div>
              <div className="message-body">
                <div className="typing-indicator">
                  <span></span><span></span><span></span>
                </div>
              </div>
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>
      </div>

      {/* Input Area */}
      <div className="cursor-ai-input-area">
        <div className="input-wrapper">
          <textarea
            ref={inputRef}
            className="chat-input"
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={`Ask Cursor AI (${MODES.find(m => m.id === mode)?.label} mode)...`}
            rows={1}
            disabled={loading || streaming}
          />
          <button
            className="send-btn"
            onClick={handleSend}
            disabled={!input.trim() || loading || streaming}
            title="Send message (Enter)"
          >
            {loading || streaming ? '...' : 'Send'}
          </button>
        </div>
        <div className="input-footer">
          <span className="input-hint">Enter to send, Shift+Enter for new line</span>
          <span className="active-context">
            {warming
              ? 'Warming up…'
              : regressionCtx
                ? `Context: ${regressionCtx.label}`
                : 'No run context'}
            {` · ${activeServerCount} MCP`}
          </span>
        </div>
      </div>

      {showSettings && (
        <div className="settings-modal-overlay" onClick={() => setShowSettings(false)}>
          <div className="settings-modal-content" onClick={e => e.stopPropagation()}>
            <div className="settings-modal-header">
              <h3>User Settings</h3>
              <button
                type="button"
                className="settings-modal-close"
                onClick={() => setShowSettings(false)}
              >
                ×
              </button>
            </div>
            <div className="settings-modal-body">
              <section className="settings-section">
                <h4>API Keys</h4>
                <KeyManagementPanel onClose={() => setShowSettings(false)} />
              </section>

              <section className="settings-section">
                <h4>MCP Servers</h4>
                <p>
                  Checks whether each MCP server is reachable. Servers that need a
                  personal token stay unusable until that key is saved under API Keys.
                </p>
                <button
                  type="button"
                  className="sync-skills-btn"
                  onClick={loadMcpStatus}
                  disabled={mcpStatusLoading}
                >
                  {mcpStatusLoading ? 'Testing…' : 'Test MCP servers'}
                </button>
                {mcpStatusError && (
                  <div className="sync-status error">{mcpStatusError}</div>
                )}
                {mcpStatus?.servers && (
                  <div className="mcp-status-summary">
                    {mcpStatus.active || 0} active · {mcpStatus.inactive || 0} inactive
                  </div>
                )}
                <ul className="mcp-status-list">
                  {(mcpStatus?.servers || []).map(server => (
                    <li key={server.id} className="mcp-status-item">
                      <div className="mcp-status-row">
                        <span className="mcp-server-name">{server.name || server.id}</span>
                        <span className={`mcp-status-badge ${server.status === 'active' ? 'active' : 'inactive'}`}>
                          {server.status === 'active' ? 'Active' : 'Inactive'}
                        </span>
                      </div>
                      <div className="mcp-server-desc">{server.description}</div>
                      {server.key_message && (
                        <div className="mcp-key-note">{server.key_message}</div>
                      )}
                    </li>
                  ))}
                </ul>
              </section>

              <section className="settings-section">
                <h4>Skill Sync</h4>
                <p>Sync predefined analysis skills from Sourcegraph into RegX local skills.</p>
                <div className="settings-skill-list">
                  {SYNCABLE_SKILLS.map(skill => (
                    <span key={skill.id} className="settings-skill-chip">
                      {skill.label}
                    </span>
                  ))}
                </div>
                <button
                  className="sync-skills-btn"
                  onClick={handleSyncSkills}
                  disabled={syncingSkills}
                >
                  {syncingSkills ? 'Syncing...' : 'Sync Skills'}
                </button>
                {syncResult && (
                  <div className={`sync-status ${syncResult.status}`}>
                    <div className="sync-status-message">{syncResult.message}</div>
                    {syncResult.details?.length > 0 && (
                      <ul className="sync-status-list">
                        {syncResult.details.map(detail => (
                          <li key={detail.skill_id || detail.target_file}>
                            {detail.skill_id}: {detail.success ? 'synced' : `failed (${detail.error || 'unknown error'})`}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </section>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
