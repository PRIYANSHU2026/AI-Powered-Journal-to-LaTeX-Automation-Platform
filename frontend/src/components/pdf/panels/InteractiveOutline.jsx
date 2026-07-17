import React from 'react';
import FormatListNumberedIcon from '@mui/icons-material/FormatListNumbered';

export default function InteractiveOutline() {
  const outlineItems = [
    { title: 'Title', page: 1, level: 0 },
    { title: 'Abstract', page: 1, level: 0 },
    { title: 'Keywords', page: 1, level: 0 },
    { title: '1. Introduction', page: 1, level: 0 },
    { title: '1.1 Background', page: 1, level: 1 },
    { title: '1.2 Related Work', page: 2, level: 1 },
    { title: '2. Methodology', page: 2, level: 0 },
    { title: 'Figure 1: Architecture', page: 3, level: 1 },
    { title: '3. Results', page: 4, level: 0 },
    { title: 'Table 1: Performance', page: 4, level: 1 },
    { title: '4. Conclusion', page: 5, level: 0 },
    { title: 'References', page: 5, level: 0 },
  ];

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', background: 'var(--surface-bg)' }}>
      <div style={{ padding: '1rem', borderBottom: '1px solid var(--surface-border)', borderTop: '1px solid var(--surface-border)', background: 'var(--surface-card)' }}>
        <h3 style={{ fontSize: '0.9rem', margin: 0, display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--text-secondary)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
          <FormatListNumberedIcon fontSize="small" style={{ flexShrink: 0 }} /> Document Outline
        </h3>
      </div>
      <div style={{ flex: 1, overflowY: 'auto', padding: '0.5rem' }}>
        {outlineItems.map((item, idx) => (
          <div 
            key={idx}
            style={{
              padding: '0.4rem 0.5rem',
              paddingLeft: `${0.5 + item.level * 1.5}rem`,
              cursor: 'pointer',
              fontSize: '0.8rem',
              color: 'var(--text-primary)',
              borderRadius: '4px',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center'
            }}
            onMouseEnter={(e) => e.currentTarget.style.background = 'var(--surface-card)'}
            onMouseLeave={(e) => e.currentTarget.style.background = 'transparent'}
          >
            <span style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', flex: 1, marginRight: '0.5rem' }}>{item.title}</span>
            <span style={{ color: 'var(--text-muted)', fontSize: '0.7rem', flexShrink: 0 }}>p.{item.page}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
