export default function AISuggestionsPanel({ onApply, onReject }) {
  const suggestions = [
    { id: 1, title: 'Improve Abstract', desc: 'Reduce abstract to 250 words and fix passive voice.' },
    { id: 2, title: 'Format Fix', desc: 'Convert tables to IEEE format.' }
  ];

  return (
    <div style={{ padding: '1rem', height: '100%', overflowY: 'auto', background: 'var(--surface-bg)' }}>
      <h3 style={{ marginBottom: '1rem', color: 'var(--text-primary)' }}>AI Suggestions</h3>
      {suggestions.map(s => (
        <div key={s.id} style={{ background: 'var(--surface-card)', padding: '1rem', borderRadius: '8px', marginBottom: '1rem', border: '1px solid var(--surface-border)' }}>
          <h4 style={{ color: 'var(--color-primary-500)', marginBottom: '0.5rem' }}>{s.title}</h4>
          <p style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', marginBottom: '1rem' }}>{s.desc}</p>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <button className="btn btn-primary" onClick={() => onApply(s)} style={{ flex: 1, fontSize: '0.8rem', padding: '0.4rem' }}>Apply</button>
            <button className="btn btn-secondary" onClick={() => onReject(s)} style={{ flex: 1, fontSize: '0.8rem', padding: '0.4rem' }}>Reject</button>
          </div>
        </div>
      ))}
    </div>
  );
}
