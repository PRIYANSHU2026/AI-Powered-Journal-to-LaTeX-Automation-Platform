import { useState, useRef, useEffect } from 'react';
import toast from 'react-hot-toast';
import Draggable from 'react-draggable';
import SendIcon from '@mui/icons-material/Send';
import SmartToyIcon from '@mui/icons-material/SmartToy';
import PersonIcon from '@mui/icons-material/Person';
import EditIcon from '@mui/icons-material/Edit';
import AddIcon from '@mui/icons-material/Add';
import BuildIcon from '@mui/icons-material/Build';
import HelpIcon from '@mui/icons-material/Help';
import ContentCopyIcon from '@mui/icons-material/ContentCopy';
import CheckIcon from '@mui/icons-material/Check';
import StopIcon from '@mui/icons-material/Stop';

const MODE_CONFIG = {
  chat: { label: 'Chat', icon: <HelpIcon sx={{ fontSize: 14 }} />, color: 'var(--color-primary-500)' },
  edit: { label: 'Edit', icon: <EditIcon sx={{ fontSize: 14 }} />, color: 'var(--color-accent-400)' },
  generate: { label: 'Generate', icon: <AddIcon sx={{ fontSize: 14 }} />, color: 'var(--color-success)' },
  fix: { label: 'Fix', icon: <BuildIcon sx={{ fontSize: 14 }} />, color: 'var(--color-warning)' },
  explain: { label: 'Explain', icon: <HelpIcon sx={{ fontSize: 14 }} />, color: '#a78bfa' },
};

/**
 * Find and return the first complete top-level {...} JSON object in `text`,
 * via brace-depth scanning that skips braces inside string literals. A weak
 * local model asked for edit/fix mode can emit several concatenated JSON
 * objects instead of the required one (invalid JSON overall) — this
 * recovers the first, legitimate one instead of failing entirely.
 */
function extractFirstJsonObject(text) {
  const start = text.indexOf('{');
  if (start === -1) return null;
  let depth = 0;
  let inString = false;
  let escapeNext = false;
  for (let i = start; i < text.length; i++) {
    const ch = text[i];
    if (escapeNext) { escapeNext = false; continue; }
    if (ch === '\\') { escapeNext = true; continue; }
    if (ch === '"') { inString = !inString; continue; }
    if (inString) continue;
    if (ch === '{') depth++;
    else if (ch === '}') {
      depth--;
      if (depth === 0) return text.slice(start, i + 1);
    }
  }
  return null; // unterminated
}

/**
 * Double any backslash that is NOT already a valid JSON escape (\" \\ \/ \b
 * \f \n \r \t \uXXXX) — this is exactly the failure mode a local model hits
 * writing LaTeX-heavy JSON: it writes \textit or \and without doubling the
 * backslash for JSON, which either breaks parsing outright or (for \t/\n)
 * silently means a tab/newline instead of the intended LaTeX command. Only
 * touches escapes that are DEFINITELY broken, leaving ambiguous-but-valid
 * ones untouched.
 */
function repairJsonEscapes(text) {
  return text.replace(/\\(.)/g, (match, next) => (
    '"\\/bfnrtu'.includes(next) ? match : '\\\\' + next
  ));
}

/**
 * \t, \b, \f, \r are all VALID JSON escapes (tab/backspace/form-feed/CR),
 * so repairJsonEscapes above correctly leaves them alone — but a model
 * that forgot to double-escape \textit or \begin produces exactly these
 * sequences, and JSON.parse silently turns them into the literal control
 * character instead of throwing. None of these control characters have any
 * legitimate reason to appear in LaTeX source, so restore each one to the
 * backslash + letter it almost certainly meant. \n is deliberately
 * excluded — a real embedded newline (e.g. between two
 * \IEEEauthorblockA{} lines) is common and legitimate here, so it's too
 * ambiguous to "fix" automatically.
 */
function unescapeStrayControlChars(str) {
  const letterFor = { '\t': 't', '\b': 'b', '\f': 'f', '\r': 'r' };
  return str.replace(/[\t\b\f\r]/g, (ch) => '\\' + letterFor[ch]);
}

/**
 * Repeatedly extract the next complete JSON object after each one found —
 * the agent loop can legitimately return several proposals back-to-back
 * (one per queued edit/insert), unlike the old single-patch protocol.
 */
function extractAllJsonObjects(text) {
  const objects = [];
  let offset = 0;
  while (offset < text.length) {
    const obj = extractFirstJsonObject(text.slice(offset));
    if (!obj) break;
    const idx = text.indexOf(obj, offset);
    objects.push(obj);
    offset = idx + obj.length;
  }
  return objects;
}

/** Parse+repair chain for ONE proposal object — same recovery used for the
 * single-patch protocol, generalized to run per-object. */
function tryParseProposal(jsonText) {
  let parsed;
  try {
    parsed = JSON.parse(jsonText);
  } catch {
    try {
      parsed = JSON.parse(repairJsonEscapes(jsonText));
    } catch {
      return null;
    }
  }
  if (!parsed || !parsed.operation) return null;
  if (parsed.operation === 'replace' && typeof parsed.new !== 'string') return null;
  if (parsed.operation === 'insert' && typeof parsed.content !== 'string') return null;
  for (const key of ['old', 'new', 'anchor', 'content']) {
    if (typeof parsed[key] === 'string') parsed[key] = unescapeStrayControlChars(parsed[key]);
  }
  return parsed;
}

// Marks the end of the agent's "thinking/acting" trace and the start of its
// final answer (+ any proposals) in the plain-text stream — see chat.py.
const AGENT_SENTINEL = '---AGENT-RESULT---';

/**
 * Split a completed agent response into its three parts: the human-readable
 * trace of what it investigated, the final plain-text answer, and zero or
 * more proposed edits/inserts. Also handles the two shapes that DON'T go
 * through the agent loop at all and never emit the sentinel — the
 * deterministic front-matter shortcut (a single bare JSON object) and the
 * "no real content to edit" refusal (plain prose) — so every response shape
 * the backend can produce renders correctly.
 */
function parseAgentResponse(fullContent, mode) {
  if (mode === 'chat' || mode === 'explain') {
    return { trace: '', display: fullContent, proposals: [] };
  }

  const sentinelIdx = fullContent.indexOf(AGENT_SENTINEL);
  if (sentinelIdx === -1) {
    if (mode === 'generate') {
      let display = fullContent;
      const match = fullContent.match(/---\n([\s\S]*?)\n---/);
      if (match) display = match[1];
      return { trace: '', display, proposals: [] };
    }
    // Legacy bare-single-object shape (deterministic shortcut) or plain
    // prose (the "no content" refusal, or a model that ignored the protocol).
    const candidate = extractFirstJsonObject(fullContent);
    const proposal = candidate ? tryParseProposal(candidate) : null;
    if (proposal) return { trace: '', display: '', proposals: [proposal] };
    return { trace: '', display: fullContent, proposals: [] };
  }

  const trace = fullContent.slice(0, sentinelIdx).trim();
  const afterSentinel = fullContent.slice(sentinelIdx + AGENT_SENTINEL.length);
  const firstBrace = afterSentinel.indexOf('{');
  let display = (firstBrace === -1 ? afterSentinel : afterSentinel.slice(0, firstBrace)).trim();
  const jsonPortion = firstBrace === -1 ? '' : afterSentinel.slice(firstBrace);
  const proposals = extractAllJsonObjects(jsonPortion).map(tryParseProposal).filter(Boolean);

  if (!display && proposals.length > 0) {
    display = `I've prepared ${proposals.length} change${proposals.length !== 1 ? 's' : ''} for your review below.`;
  }

  return { trace, display, proposals };
}

const QUICK_ACTIONS = [
  { label: 'Rewrite abstract', mode: 'edit', message: 'Rewrite the abstract to be more concise and impactful.' },
  { label: 'Improve introduction', mode: 'edit', message: 'Improve the introduction section with better academic writing.' },
  { label: 'Add Related Work', mode: 'generate', message: 'Generate a Related Work section based on the references.' },
  { label: 'Fix LaTeX errors', mode: 'fix', message: 'Analyze the LaTeX source and fix any compilation errors.' },
  { label: 'Generate comparison table', mode: 'generate', message: 'Create a comparison table for the methods discussed.' },
  { label: 'Explain methodology', mode: 'explain', message: 'Explain the methodology section in simple terms.' },
  { label: 'Shorten conclusion', mode: 'edit', message: 'Shorten the conclusion to approximately 200 words.' },
  { label: 'IEEE style check', mode: 'chat', message: 'Check if this paper follows IEEE formatting guidelines and suggest improvements.' },
];

export default function AIChatPanel({
  projectId,
  latexSource,
  selectedText,
  activeSection,
  activeEnvironment,
  modelProfile,
  selectedModel,
  templateType,
  customTemplateCode,
  pendingAction,
  diffPending,
  onApplyEdit,
  onClose,
}) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [mode, setMode] = useState('chat');
  const [isStreaming, setIsStreaming] = useState(false);
  const [copiedIdx, setCopiedIdx] = useState(null);
  const messagesEndRef = useRef(null);
  const inputRef = useRef(null);
  const nodeRef = useRef(null);
  const abortControllerRef = useRef(null);
  const lastActionNonceRef = useRef(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  // A right-click "Explain/Fix/Improve Selection" action fires a scoped
  // request straight away; "Edit.../Generate..." (open-ended — the user
  // needs to say what) just switches mode and focuses the input, leaving
  // the selection visible in the empty-state preview below.
  useEffect(() => {
    if (!pendingAction || pendingAction.nonce === lastActionNonceRef.current) return;
    lastActionNonceRef.current = pendingAction.nonce;
    setMode(pendingAction.mode);
    if (pendingAction.autoSend) {
      sendMessage(pendingAction.message, pendingAction.mode, {
        strictScope: true,
        scopedText: pendingAction.text,
        scopedSection: pendingAction.section,
        scopedEnvironment: pendingAction.environment,
      });
    } else {
      inputRef.current?.focus();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingAction]);

  const sendMessage = async (overrideMessage, overrideMode, options = {}) => {
    const msg = overrideMessage || input.trim();
    const chatMode = overrideMode || mode;
    if (!msg || isStreaming) return;

    const strictScope = !!options.strictScope;
    // For a scoped right-click action, use the text captured AT THE TIME OF
    // the right-click (options.scopedText) rather than the live selection —
    // the user's cursor may have moved by the time the response streams
    // back, and the boundary this request (and any resulting edit) is
    // constrained to must stay fixed to what was actually right-clicked.
    // Same reasoning for section/environment — a scoped action uses the
    // values captured at click time, falling back to the live prop only if
    // the click handler didn't compute one.
    const effectiveSelectedText = strictScope ? options.scopedText : selectedText;
    const effectiveSection = strictScope ? (options.scopedSection ?? activeSection) : activeSection;
    const effectiveEnvironment = strictScope ? (options.scopedEnvironment ?? activeEnvironment) : activeEnvironment;

    // Snapshot of the live document at send-time — lets the editor later
    // detect that a proposal has gone stale (the user edited the document
    // after this request was made but before accepting the resulting diff)
    // by re-checking the anchor against this exact text.
    const latexSnapshot = latexSource || '';

    const userMsg = { role: 'user', content: msg, mode: chatMode, scopedSelection: strictScope ? options.scopedText : null, latexSnapshot };
    const newMessages = [...messages, userMsg];
    setMessages(newMessages);
    setInput('');
    setIsStreaming(true);

    // Add placeholder for assistant
    const assistantIdx = newMessages.length;
    setMessages(prev => [...prev, { role: 'assistant', content: '', mode: chatMode, streaming: true, scopedSelection: userMsg.scopedSelection, latexSnapshot }]);

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const token = localStorage.getItem('autolatex_token');
      const response = await fetch('/api/v1/chat/message', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token}`,
        },
        body: JSON.stringify({
          project_id: projectId,
          message: msg,
          history: newMessages.slice(-10).map(m => ({ role: m.role, content: m.content })),
          model_name: selectedModel || null,
          mode: chatMode,
          selected_text: effectiveSelectedText || null,
          active_section: effectiveSection || null,
          active_environment: effectiveEnvironment || null,
          latex_source: latexSource || null,
          template_type: templateType || null,
          custom_template_code: customTemplateCode || null,
          strict_scope: strictScope,
        }),
        signal: controller.signal,
      });

      if (!response.ok) {
        throw new Error(`Server error: ${response.status}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let fullContent = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        const chunk = decoder.decode(value, { stream: true });
        fullContent += chunk;
        setMessages(prev => {
          const updated = [...prev];
          updated[assistantIdx] = { role: 'assistant', content: fullContent, mode: chatMode, streaming: true, scopedSelection: userMsg.scopedSelection, latexSnapshot };
          return updated;
        });
      }

      // Mark streaming complete — parse the trace/final-answer/proposals
      // split ONCE here (not on every render, since fullContent no longer
      // changes) and cache it on the message.
      setMessages(prev => {
        const updated = [...prev];
        const { trace, display, proposals } = parseAgentResponse(fullContent, chatMode);
        updated[assistantIdx] = {
          role: 'assistant', content: fullContent, mode: chatMode, streaming: false,
          scopedSelection: userMsg.scopedSelection, latexSnapshot, trace, display, proposals,
        };
        return updated;
      });
    } catch (err) {
      const wasStopped = err.name === 'AbortError';
      setMessages(prev => {
        const updated = [...prev];
        const priorContent = updated[assistantIdx]?.content || '';
        updated[assistantIdx] = {
          role: 'assistant',
          content: wasStopped
            ? (priorContent + (priorContent ? '\n\n' : '') + '⏹ Stopped by user.')
            : `❌ Error: ${err.message}`,
          mode: chatMode,
          streaming: false,
          isError: !wasStopped,
          scopedSelection: userMsg.scopedSelection,
          latexSnapshot,
        };
        return updated;
      });
    } finally {
      setIsStreaming(false);
      abortControllerRef.current = null;
    }
  };

  const stopStreaming = () => {
    abortControllerRef.current?.abort();
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  };

  const handleCopy = (content, idx) => {
    navigator.clipboard.writeText(content);
    setCopiedIdx(idx);
    setTimeout(() => setCopiedIdx(null), 2000);
  };

  // Accept/Reject per proposal now (the agent loop can queue several), same
  // pairing Cursor/Trae show per suggestion instead of one blanket "Apply".
  // Parsing/repair already happened once in parseAgentResponse when
  // streaming completed, so Accept just forwards the already-validated
  // proposal — scopedSelection (set only for a right-click scoped action)
  // tells the editor to bound the search/replace to within that selection,
  // never anywhere else in the document. Reject never touches the document
  // at all — it just dismisses that one card.
  const markProposalStatus = (msgIdx, pIdx, status) => {
    setMessages(prev => {
      const updated = [...prev];
      const msg = { ...updated[msgIdx] };
      const proposals = [...(msg.proposals || [])];
      proposals[pIdx] = { ...proposals[pIdx], status };
      msg.proposals = proposals;
      updated[msgIdx] = msg;
      return updated;
    });
  };

  const handleAcceptProposal = (msgIdx, pIdx, proposal, scopedSelection, latexSnapshot) => {
    if (!onApplyEdit) return;
    if (diffPending) {
      toast.error('Accept or reject the current diff in the editor first.');
      return;
    }
    onApplyEdit(proposal, scopedSelection || null, latexSnapshot || null);
    markProposalStatus(msgIdx, pIdx, 'accepted');
  };

  const handleRejectProposal = (msgIdx, pIdx) => {
    markProposalStatus(msgIdx, pIdx, 'rejected');
  };

  // generate mode with no structured proposal (plain text/LaTeX is the
  // correct, expected output for that mode) — insert at cursor/selection.
  const handleApplyGenerateText = (msg) => {
    if (!onApplyEdit) return;
    if (diffPending) {
      toast.error('Accept or reject the current proposal first.');
      return;
    }
    onApplyEdit(msg.display ?? msg.content, msg.scopedSelection || null, msg.latexSnapshot || null);
  };

  const renderMessage = (msg, idx) => {
    const isUser = msg.role === 'user';
    const modeConf = MODE_CONFIG[msg.mode] || MODE_CONFIG.chat;

    return (
      <div
        key={idx}
        style={{
          display: 'flex',
          gap: '0.5rem',
          padding: '0.75rem',
          alignItems: 'flex-start',
          background: isUser ? 'transparent' : 'var(--surface-card)',
          borderRadius: 'var(--radius-sm)',
          marginBottom: '0.25rem',
        }}
      >
        {/* Avatar */}
        <div
          style={{
            width: 26,
            height: 26,
            borderRadius: '50%',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            background: isUser ? 'var(--color-primary-500)' : 'linear-gradient(135deg, #667eea, #764ba2)',
            flexShrink: 0,
            marginTop: '2px',
          }}
        >
          {isUser ? (
            <PersonIcon sx={{ fontSize: 14, color: '#fff' }} />
          ) : (
            <SmartToyIcon sx={{ fontSize: 14, color: '#fff' }} />
          )}
        </div>

        {/* Message body */}
        <div style={{ flex: 1, minWidth: 0 }}>
          {/* Mode badge */}
          {!isUser && msg.mode && msg.mode !== 'chat' && (
            <span
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: '0.2rem',
                fontSize: '0.6rem',
                padding: '0.1rem 0.4rem',
                borderRadius: '9999px',
                background: `${modeConf.color}22`,
                color: modeConf.color,
                fontWeight: 600,
                marginBottom: '0.25rem',
                textTransform: 'uppercase',
                letterSpacing: '0.5px',
              }}
            >
              {modeConf.icon} {modeConf.label}
            </span>
          )}

          {/* Trace: what the agent investigated before answering — only
              shown once streaming completes and there's something to show. */}
          {!isUser && !msg.streaming && msg.trace && (
            <div
              style={{
                fontSize: '0.68rem',
                lineHeight: 1.6,
                color: 'var(--text-muted)',
                fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
                background: 'var(--surface-bg)',
                border: '1px solid var(--surface-border)',
                borderRadius: 'var(--radius-sm)',
                padding: '0.4rem 0.5rem',
                marginBottom: '0.5rem',
              }}
            >
              {msg.trace}
            </div>
          )}

          {/* Content */}
          <div
            style={{
              fontSize: '0.8rem',
              lineHeight: 1.65,
              color: msg.isError ? 'var(--color-error)' : 'var(--text-primary)',
              whiteSpace: 'pre-wrap',
              wordBreak: 'break-word',
              fontFamily: isUser ? 'inherit' : "'JetBrains Mono', 'Fira Code', monospace",
            }}
          >
            {msg.streaming ? msg.content : (msg.display ?? msg.content)}
            {msg.streaming && (
              <span
                style={{
                  display: 'inline-block',
                  width: 6,
                  height: 14,
                  background: 'var(--color-primary-500)',
                  marginLeft: 2,
                  animation: 'blink 1s infinite',
                  verticalAlign: 'text-bottom',
                }}
              />
            )}
          </div>

          {/* Proposed edits/inserts — one card per proposal, each with its
              own Accept/Reject pair and compile-verify badge (the same
              per-suggestion pairing Cursor/Trae use, rather than one
              blanket "Apply"). The agent loop can queue several in one
              response, unlike the old single-patch protocol. */}
          {!isUser && !msg.streaming && (msg.proposals || []).map((proposal, pIdx) => {
            const isInsert = proposal.operation === 'insert';
            const oldText = isInsert ? '' : (proposal.old || '');
            const newText = isInsert ? (proposal.content || '') : (proposal.new || '');
            const verify = proposal.verify;
            const verifyConf = verify ? ({
              ok: { color: 'var(--color-success)', icon: '✅', label: 'Compiles cleanly' },
              compile_failed: { color: 'var(--color-error)', icon: '⚠️', label: 'May not compile' },
              skipped: { color: 'var(--text-muted)', icon: 'ℹ️', label: 'Not verified' },
            }[verify.status] || { color: 'var(--text-muted)', icon: 'ℹ️', label: verify.status }) : null;
            const decided = proposal.status === 'accepted' || proposal.status === 'rejected';

            return (
              <div
                key={pIdx}
                style={{
                  marginTop: '0.5rem',
                  padding: '0.5rem 0.6rem',
                  background: 'var(--surface-bg)',
                  border: '1px solid var(--surface-border)',
                  borderRadius: 'var(--radius-sm)',
                  opacity: decided ? 0.6 : 1,
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', fontSize: '0.65rem', color: 'var(--text-muted)', marginBottom: '0.3rem' }}>
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {isInsert ? '➕ Insert' : '✏️ Replace'}{proposal.reason ? ` — ${proposal.reason}` : ''}
                  </span>
                  {verifyConf && (
                    <span title={verify.detail} style={{ flexShrink: 0, display: 'inline-flex', alignItems: 'center', gap: '0.2rem', color: verifyConf.color }}>
                      {verifyConf.icon} {verifyConf.label}
                    </span>
                  )}
                </div>

                {/* Diff preview: removed (old) in red-tinted strike, added
                    (new/content) in green-tinted — so the decision can be
                    made from the card itself, not just a truncated "new". */}
                {oldText && (
                  <pre
                    style={{
                      fontSize: '0.68rem',
                      fontFamily: "'JetBrains Mono', monospace",
                      margin: '0 0 0.3rem 0',
                      whiteSpace: 'pre-wrap',
                      wordBreak: 'break-word',
                      color: '#f87171',
                      background: 'rgba(248, 113, 113, 0.1)',
                      borderRadius: 'var(--radius-sm)',
                      padding: '0.3rem 0.4rem',
                      maxHeight: 80,
                      overflow: 'auto',
                      textDecoration: 'line-through',
                      textDecorationColor: 'rgba(248, 113, 113, 0.5)',
                    }}
                  >
                    − {oldText.slice(0, 240)}{oldText.length > 240 ? '...' : ''}
                  </pre>
                )}
                <pre
                  style={{
                    fontSize: '0.68rem',
                    fontFamily: "'JetBrains Mono', monospace",
                    margin: 0,
                    whiteSpace: 'pre-wrap',
                    wordBreak: 'break-word',
                    color: '#4ade80',
                    background: 'rgba(74, 222, 128, 0.1)',
                    borderRadius: 'var(--radius-sm)',
                    padding: '0.3rem 0.4rem',
                    maxHeight: 100,
                    overflow: 'auto',
                  }}
                >
                  + {newText.slice(0, 300)}{newText.length > 300 ? '...' : ''}
                </pre>

                {!decided && verify?.status === 'compile_failed' && (
                  <div style={{ marginTop: '0.4rem', fontSize: '0.65rem', color: 'var(--color-error)' }}>
                    ⚠️ Proposed change failed validation — Accept is disabled. Ask for a regenerated suggestion, or Reject.
                  </div>
                )}
                {proposal.status === 'accepted' && (
                  <div style={{ marginTop: '0.4rem', fontSize: '0.65rem', color: 'var(--color-success)', display: 'flex', alignItems: 'center', gap: '0.2rem' }}>
                    <CheckIcon sx={{ fontSize: 11 }} /> Accepted — review the diff in the editor
                  </div>
                )}
                {proposal.status === 'rejected' && (
                  <div style={{ marginTop: '0.4rem', fontSize: '0.65rem', color: 'var(--text-muted)' }}>
                    ✕ Rejected
                  </div>
                )}
                {!decided && (
                  <div style={{ marginTop: '0.4rem', display: 'flex', gap: '0.35rem' }}>
                    <button
                      onClick={() => handleAcceptProposal(idx, pIdx, proposal, msg.scopedSelection, msg.latexSnapshot)}
                      disabled={diffPending || verify?.status === 'compile_failed'}
                      title={verify?.status === 'compile_failed' ? 'This change failed compile verification — regenerate the suggestion instead.' : undefined}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: '0.2rem',
                        fontSize: '0.65rem',
                        padding: '0.2rem 0.5rem',
                        background: (diffPending || verify?.status === 'compile_failed') ? 'var(--surface-border)' : 'var(--color-success)',
                        border: 'none',
                        borderRadius: 'var(--radius-sm)',
                        color: '#fff',
                        cursor: (diffPending || verify?.status === 'compile_failed') ? 'not-allowed' : 'pointer',
                        fontWeight: 600,
                      }}
                    >
                      <CheckIcon sx={{ fontSize: 11 }} />
                      Accept
                    </button>
                    <button
                      onClick={() => handleRejectProposal(idx, pIdx)}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: '0.2rem',
                        fontSize: '0.65rem',
                        padding: '0.2rem 0.5rem',
                        background: 'transparent',
                        border: '1px solid var(--surface-border)',
                        borderRadius: 'var(--radius-sm)',
                        color: 'var(--text-muted)',
                        cursor: 'pointer',
                        fontWeight: 600,
                      }}
                    >
                      ✕ Reject
                    </button>
                  </div>
                )}
              </div>
            );
          })}

          {/* Action buttons for assistant messages */}
          {!isUser && !msg.streaming && !msg.isError && (
            <div style={{ display: 'flex', gap: '0.35rem', marginTop: '0.5rem' }}>
              <button
                onClick={() => handleCopy(msg.content, idx)}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '0.2rem',
                  fontSize: '0.65rem',
                  padding: '0.2rem 0.5rem',
                  background: 'var(--surface-bg)',
                  border: '1px solid var(--surface-border)',
                  borderRadius: 'var(--radius-sm)',
                  color: 'var(--text-muted)',
                  cursor: 'pointer',
                }}
              >
                {copiedIdx === idx ? <CheckIcon sx={{ fontSize: 11 }} /> : <ContentCopyIcon sx={{ fontSize: 11 }} />}
                {copiedIdx === idx ? 'Copied' : 'Copy'}
              </button>

              {msg.mode === 'generate' && (msg.proposals || []).length === 0 && (msg.display ?? msg.content)?.trim() && (
                <button
                  onClick={() => handleApplyGenerateText(msg)}
                  disabled={diffPending}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '0.2rem',
                    fontSize: '0.65rem',
                    padding: '0.2rem 0.5rem',
                    background: diffPending ? 'var(--surface-border)' : 'var(--color-primary-500)',
                    border: 'none',
                    borderRadius: 'var(--radius-sm)',
                    color: '#fff',
                    cursor: diffPending ? 'not-allowed' : 'pointer',
                    fontWeight: 600,
                  }}
                >
                  <CheckIcon sx={{ fontSize: 11 }} />
                  Apply to Editor
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    );
  };

  return (
    <Draggable nodeRef={nodeRef} handle=".chat-drag-handle" bounds="parent">
    <div
      ref={nodeRef}
      style={{
        width: 400,
        height: '80vh',
        display: 'flex',
        flexDirection: 'column',
        background: 'var(--surface-bg)',
        border: '1px solid var(--surface-border)',
        borderRadius: 'var(--radius-lg)',
        boxShadow: '0 10px 40px rgba(0,0,0,0.3)',
        position: 'absolute',
        top: 20,
        right: 20,
        zIndex: 1000,
        overflow: 'hidden'
      }}
    >
      {/* Header */}
      <div
        className="chat-drag-handle"
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '0.6rem 0.75rem',
          borderBottom: '1px solid var(--surface-border)',
          background: 'var(--surface-card)',
          cursor: 'grab'
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
          <SmartToyIcon sx={{ fontSize: 18, color: 'var(--color-primary-500)' }} />
          <span style={{ fontSize: '0.85rem', fontWeight: 700, color: 'var(--text-primary)' }}>
            AI Research Assistant
          </span>
        </div>
        <button
          onClick={onClose}
          style={{
            background: 'transparent',
            border: 'none',
            color: 'var(--text-muted)',
            cursor: 'pointer',
            fontSize: '1rem',
            padding: '0.15rem 0.4rem',
            borderRadius: 'var(--radius-sm)',
          }}
        >
          ✕
        </button>
      </div>

      {/* Mode Selector */}
      <div
        style={{
          display: 'flex',
          gap: '0.2rem',
          padding: '0.4rem 0.5rem',
          borderBottom: '1px solid var(--surface-border)',
          background: 'var(--surface-card)',
          flexWrap: 'wrap',
        }}
      >
        {Object.entries(MODE_CONFIG).map(([key, conf]) => (
          <button
            key={key}
            onClick={() => setMode(key)}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '0.2rem',
              fontSize: '0.68rem',
              padding: '0.25rem 0.5rem',
              borderRadius: '9999px',
              border: mode === key ? `1.5px solid ${conf.color}` : '1.5px solid transparent',
              background: mode === key ? `${conf.color}18` : 'transparent',
              color: mode === key ? conf.color : 'var(--text-muted)',
              cursor: 'pointer',
              fontWeight: mode === key ? 600 : 400,
              transition: 'all 0.15s',
            }}
          >
            {conf.icon} {conf.label}
          </button>
        ))}
      </div>

      {/* Selection/model info bar — keeps the boundary and routing this
          request will actually use visible, rather than implicit. */}
      {(selectedText || selectedModel) && (
        <div
          style={{
            padding: '0.35rem 0.6rem',
            borderBottom: '1px solid var(--surface-border)',
            background: 'var(--surface-bg)',
            fontSize: '0.62rem',
            color: 'var(--text-muted)',
            display: 'flex',
            flexDirection: 'column',
            gap: '0.15rem',
          }}
        >
          {selectedText && (
            <div>
              Selected: {selectedText.split('\n').length} line{selectedText.split('\n').length !== 1 ? 's' : ''}
              {activeSection && <> · Section: {activeSection}</>}
              {activeEnvironment && <> · Environment: {activeEnvironment}</>}
              {templateType && <> · Template: {templateType.toUpperCase()}</>}
            </div>
          )}
          {selectedModel && (
            <div>
              Model: {selectedModel}
              {modelProfile && ` · Mode: ${modelProfile.reasoning_capable ? 'Deep Context' : 'Lightweight'}`}
              {' · Scope: '}{selectedText ? 'Selection' : 'Document'}
            </div>
          )}
        </div>
      )}

      {/* Messages area */}
      <div
        style={{
          flex: 1,
          overflowY: 'auto',
          padding: '0.5rem',
        }}
      >
        {messages.length === 0 && (
          <div style={{ padding: '1rem 0.5rem' }}>
            <div
              style={{
                fontSize: '0.8rem',
                color: 'var(--text-muted)',
                marginBottom: '1rem',
                lineHeight: 1.5,
              }}
            >
              👋 Hi! I'm your AI research co-author. I have full awareness of your paper's structure, sections, and LaTeX source.
            </div>

            <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', marginBottom: '0.5rem', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.5px' }}>
              Quick Actions
            </div>

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.3rem' }}>
              {QUICK_ACTIONS.map((action, i) => (
                <button
                  key={i}
                  onClick={() => {
                    setMode(action.mode);
                    sendMessage(action.message, action.mode);
                  }}
                  style={{
                    fontSize: '0.68rem',
                    padding: '0.3rem 0.6rem',
                    borderRadius: 'var(--radius-sm)',
                    border: '1px solid var(--surface-border)',
                    background: 'var(--surface-card)',
                    color: 'var(--text-secondary)',
                    cursor: 'pointer',
                    transition: 'all 0.15s',
                    whiteSpace: 'nowrap',
                  }}
                  onMouseEnter={e => {
                    e.currentTarget.style.borderColor = 'var(--color-primary-500)';
                    e.currentTarget.style.color = 'var(--color-primary-500)';
                  }}
                  onMouseLeave={e => {
                    e.currentTarget.style.borderColor = 'var(--surface-border)';
                    e.currentTarget.style.color = 'var(--text-secondary)';
                  }}
                >
                  {action.label}
                </button>
              ))}
            </div>

            {selectedText && (
              <div
                style={{
                  marginTop: '1rem',
                  padding: '0.5rem 0.75rem',
                  background: 'var(--surface-card)',
                  border: '1px solid var(--color-primary-500)',
                  borderRadius: 'var(--radius-sm)',
                  fontSize: '0.7rem',
                }}
              >
                <div style={{ color: 'var(--color-primary-500)', fontWeight: 600, marginBottom: '0.25rem', fontSize: '0.65rem', textTransform: 'uppercase' }}>
                  Selected Text
                </div>
                <div style={{ color: 'var(--text-secondary)', fontFamily: "'JetBrains Mono', monospace", fontSize: '0.68rem', maxHeight: 80, overflow: 'auto' }}>
                  {selectedText.substring(0, 200)}{selectedText.length > 200 ? '...' : ''}
                </div>
              </div>
            )}
          </div>
        )}

        {messages.map((msg, idx) => renderMessage(msg, idx))}
        <div ref={messagesEndRef} />
      </div>

      {/* Input area */}
      <div
        style={{
          borderTop: '1px solid var(--surface-border)',
          padding: '0.5rem',
          background: 'var(--surface-card)',
        }}
      >
        <div
          style={{
            display: 'flex',
            gap: '0.35rem',
            alignItems: 'flex-end',
          }}
        >
          <textarea
            ref={inputRef}
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={
              mode === 'edit'
                ? 'Describe what to edit...'
                : mode === 'generate'
                ? 'Describe what to generate...'
                : mode === 'fix'
                ? 'Paste error or describe the issue...'
                : mode === 'explain'
                ? 'What should I explain?'
                : 'Ask about your paper...'
            }
            rows={2}
            disabled={isStreaming}
            style={{
              flex: 1,
              resize: 'none',
              fontSize: '0.78rem',
              padding: '0.5rem 0.6rem',
              borderRadius: 'var(--radius-sm)',
              border: '1px solid var(--surface-border)',
              background: 'var(--surface-bg)',
              color: 'var(--text-primary)',
              fontFamily: 'inherit',
              outline: 'none',
              lineHeight: 1.4,
            }}
          />
          <button
            onClick={isStreaming ? stopStreaming : () => sendMessage()}
            disabled={!isStreaming && !input.trim()}
            title={isStreaming ? 'Stop generating' : 'Send'}
            style={{
              width: 36,
              height: 36,
              borderRadius: 'var(--radius-sm)',
              border: 'none',
              background: isStreaming ? 'var(--color-error)' : (!input.trim() ? 'var(--surface-border)' : 'var(--color-primary-500)'),
              color: '#fff',
              cursor: isStreaming || input.trim() ? 'pointer' : 'not-allowed',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              flexShrink: 0,
              transition: 'all 0.15s',
            }}
          >
            {isStreaming ? <StopIcon sx={{ fontSize: 16 }} /> : <SendIcon sx={{ fontSize: 16 }} />}
          </button>
        </div>
        <div style={{ fontSize: '0.6rem', color: 'var(--text-muted)', marginTop: '0.3rem', textAlign: 'center' }}>
          {selectedModel || 'Auto-detect'} • Mode: {MODE_CONFIG[mode]?.label || 'Chat'} • Enter to send, Shift+Enter for new line
        </div>
      </div>

      {/* Cursor blink animation */}
      <style>{`
        @keyframes blink {
          0%, 100% { opacity: 1; }
          50% { opacity: 0; }
        }
      `}</style>
    </div>
    </Draggable>
  );
}
