import { useState } from 'react';

export default function EquationInspector({ annotation, onClose }) {
  const [latex, setLatex] = useState('\\begin{equation}\n  E = mc^2\n\\end{equation}');
  const [saved, setSaved] = useState(true);

  if (!annotation) return null;

  return (
    <div style={{ padding: '1rem', background: 'var(--surface-card)', border: '1px solid var(--surface-border)', borderRadius: '8px', width: '350px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '1rem' }}>
        <h4 style={{ margin: 0 }}>Equation Inspector</h4>
        <button onClick={onClose} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-muted)' }}>✕</button>
      </div>
      
      <div style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', marginBottom: '1rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.25rem' }}>
          <span><strong>Status:</strong> <span style={{ color: 'var(--color-warning)' }}>{annotation.status}</span></span>
          <span><strong>Referenced:</strong> No</span>
        </div>
        <p style={{ margin: '0.5rem 0' }}><strong>Issue:</strong> {annotation.message}</p>
      </div>

      <div style={{ marginBottom: '1rem' }}>
        <div style={{ fontSize: '0.75rem', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '0.25rem' }}>LaTeX Source</div>
        <textarea
          value={latex}
          onChange={(e) => { setLatex(e.target.value); setSaved(false); }}
          style={{
            width: '100%',
            height: '80px',
            background: 'var(--surface-bg)',
            color: 'var(--text-primary)',
            border: '1px solid var(--surface-border)',
            borderRadius: '4px',
            padding: '0.5rem',
            fontFamily: 'monospace',
            fontSize: '0.75rem',
            resize: 'vertical'
          }}
        />
        {!saved && <div style={{ fontSize: '0.7rem', color: 'var(--color-warning)', marginTop: '0.25rem' }}>Unsaved changes</div>}
      </div>

      <div style={{ display: 'flex', gap: '0.5rem' }}>
        <button className="btn btn-secondary" style={{ flex: 1, fontSize: '0.8rem' }} onClick={() => setSaved(true)}>Save Edit</button>
        <button className="btn btn-primary" style={{ flex: 1, fontSize: '0.8rem' }}>Fix Numbering</button>
      </div>
    </div>
  );
}
