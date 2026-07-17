export default function FigureInspector({ annotation, onClose }) {
  if (!annotation) return null;

  return (
    <div style={{ padding: '1rem', background: 'var(--surface-card)', border: '1px solid var(--surface-border)', borderRadius: '8px', width: '300px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '1rem' }}>
        <h4 style={{ margin: 0 }}>Figure Inspector</h4>
        <button onClick={onClose} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-muted)' }}>✕</button>
      </div>
      <div style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', marginBottom: '1rem' }}>
        <p><strong>Status:</strong> {annotation.status}</p>
        <p><strong>Resolution:</strong> 300 DPI</p>
        <p><strong>Caption:</strong> Good</p>
        <p><strong>Issue:</strong> {annotation.message}</p>
      </div>
      <button className="btn btn-primary" style={{ width: '100%', fontSize: '0.8rem' }}>Apply Fix (Move to top)</button>
    </div>
  );
}
