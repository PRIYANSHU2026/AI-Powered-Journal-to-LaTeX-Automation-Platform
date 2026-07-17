import { useState } from 'react';
import SmartToyIcon from '@mui/icons-material/SmartToy';

export default function PdfChatPanel() {
  const [messages, setMessages] = useState([{ role: 'ai', text: 'Hi! Ask me to modify the PDF, e.g. "Move Figure 6 after Methodology".' }]);
  const [input, setInput] = useState('');

  const handleSend = () => {
    if (!input.trim()) return;
    setMessages([...messages, { role: 'user', text: input }]);
    setInput('');
    setTimeout(() => {
      setMessages(prev => [...prev, { role: 'ai', text: 'Simulated response: Processing your request and updating LaTeX...' }]);
    }, 1000);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', background: 'var(--surface-bg)' }}>
      <div style={{ padding: '1rem', borderBottom: '1px solid var(--surface-border)' }}>
        <h3 style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}><SmartToyIcon /> Chat with PDF</h3>
      </div>
      <div style={{ flex: 1, padding: '1rem', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '1rem' }}>
        {messages.map((m, i) => (
          <div key={i} style={{ alignSelf: m.role === 'user' ? 'flex-end' : 'flex-start', background: m.role === 'user' ? 'var(--color-primary-500)' : 'var(--surface-card)', color: m.role === 'user' ? 'white' : 'var(--text-primary)', padding: '0.75rem', borderRadius: '8px', maxWidth: '85%' }}>
            <span style={{ fontSize: '0.85rem' }}>{m.text}</span>
          </div>
        ))}
      </div>
      <div style={{ padding: '1rem', borderTop: '1px solid var(--surface-border)' }}>
        <div style={{ display: 'flex', gap: '0.5rem' }}>
          <input type="text" value={input} onChange={e => setInput(e.target.value)} onKeyPress={e => e.key === 'Enter' && handleSend()} className="input" placeholder="Ask AI..." style={{ flex: 1 }} />
          <button className="btn btn-primary" onClick={handleSend}>Send</button>
        </div>
      </div>
    </div>
  );
}
