export default function TimelinePanel() {
  const versions = [
    { id: 'v4', label: 'Version 4 (Current)', time: 'Just now', desc: 'AI Improvements' },
    { id: 'v3', label: 'Version 3', time: '10 mins ago', desc: 'Formatting Applied' },
    { id: 'v2', label: 'Version 2', time: '1 hour ago', desc: 'Images Extracted' },
    { id: 'v1', label: 'Version 1', time: '2 hours ago', desc: 'Draft Uploaded' },
  ];

  return (
    <div style={{ padding: '1rem', height: '100%', overflowY: 'auto', background: 'var(--surface-bg)' }}>
      <h3 style={{ marginBottom: '1rem', color: 'var(--text-primary)' }}>Timeline</h3>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
        {versions.map(v => (
          <div key={v.id} style={{ display: 'flex', gap: '1rem', cursor: 'pointer' }}>
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
              <div style={{ width: '12px', height: '12px', borderRadius: '50%', background: v.id === 'v4' ? 'var(--color-primary-500)' : 'var(--text-muted)' }} />
              <div style={{ width: '2px', flex: 1, background: 'var(--surface-border)', minHeight: '30px' }} />
            </div>
            <div>
              <div style={{ fontSize: '0.9rem', fontWeight: 600, color: 'var(--text-primary)' }}>{v.label}</div>
              <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>{v.time}</div>
              <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>{v.desc}</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
