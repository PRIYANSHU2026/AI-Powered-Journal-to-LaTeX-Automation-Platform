import { useState, useRef, useEffect } from 'react';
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
  selectedModel,
  templateType,
  customTemplateCode,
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

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  const sendMessage = async (overrideMessage, overrideMode) => {
    const msg = overrideMessage || input.trim();
    const chatMode = overrideMode || mode;
    if (!msg || isStreaming) return;

    const userMsg = { role: 'user', content: msg, mode: chatMode };
    const newMessages = [...messages, userMsg];
    setMessages(newMessages);
    setInput('');
    setIsStreaming(true);

    // Add placeholder for assistant
    const assistantIdx = newMessages.length;
    setMessages(prev => [...prev, { role: 'assistant', content: '', mode: chatMode, streaming: true }]);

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
          selected_text: selectedText || null,
          active_section: activeSection || null,
          latex_source: latexSource || null,
          template_type: templateType || null,
          custom_template_code: customTemplateCode || null,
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
          updated[assistantIdx] = { role: 'assistant', content: fullContent, mode: chatMode, streaming: true };
          return updated;
        });
      }

      // Mark streaming complete
      setMessages(prev => {
        const updated = [...prev];
        updated[assistantIdx] = { role: 'assistant', content: fullContent, mode: chatMode, streaming: false };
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

  const handleApply = (content) => {
    if (onApplyEdit) {
      let editPayload = content;
      
      // Try to parse as JSON patch
      try {
        // Strip markdown code blocks if the AI accidentally wrapped it
        let cleanContent = content.trim();
        if (cleanContent.startsWith('```json')) {
            cleanContent = cleanContent.replace(/^```json/, '').replace(/```$/, '').trim();
        } else if (cleanContent.startsWith('```')) {
            cleanContent = cleanContent.replace(/^```/, '').replace(/```$/, '').trim();
        }
        
        const parsed = JSON.parse(cleanContent);
        if (parsed && parsed.operation && parsed.new) {
            editPayload = parsed;
        }
      } catch (e) {
          // Not a valid JSON object, fallback to extracting --- markers if present
          const match = content.match(/---\n([\s\S]*?)\n---/);
          if (match) {
              editPayload = match[1];
          }
      }
      
      onApplyEdit(editPayload);
    }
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
            {msg.content}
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

              {(msg.mode === 'edit' || msg.mode === 'generate' || msg.mode === 'fix') && (
                <button
                  onClick={() => handleApply(msg.content)}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '0.2rem',
                    fontSize: '0.65rem',
                    padding: '0.2rem 0.5rem',
                    background: 'var(--color-primary-500)',
                    border: 'none',
                    borderRadius: 'var(--radius-sm)',
                    color: '#fff',
                    cursor: 'pointer',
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
