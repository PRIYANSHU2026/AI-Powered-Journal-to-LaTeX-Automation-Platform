export default function ReadinessScoreModal({ onClose }) {
  return (
    <div style={{
      position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, 
      backgroundColor: 'rgba(0,0,0,0.5)', zIndex: 1000,
      display: 'flex', alignItems: 'center', justifyContent: 'center'
    }}>
      <div style={{ background: 'var(--surface-bg)', padding: '2rem', borderRadius: '12px', width: '400px', boxShadow: '0 10px 25px rgba(0,0,0,0.5)' }}>
        <h2 style={{ marginBottom: '1.5rem', textAlign: 'center' }}>Publication Score: <span style={{ color: 'var(--color-success)' }}>94%</span></h2>
        
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem', marginBottom: '2rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between' }}><span>Formatting</span><span style={{ color: 'var(--color-success)' }}>100%</span></div>
          <div style={{ display: 'flex', justifyContent: 'space-between' }}><span>References</span><span style={{ color: 'var(--color-warning)' }}>92%</span></div>
          <div style={{ display: 'flex', justifyContent: 'space-between' }}><span>Figures</span><span style={{ color: 'var(--color-success)' }}>95%</span></div>
          <div style={{ display: 'flex', justifyContent: 'space-between' }}><span>Grammar</span><span style={{ color: 'var(--color-warning)' }}>90%</span></div>
          <div style={{ display: 'flex', justifyContent: 'space-between' }}><span>Template Compliance</span><span style={{ color: 'var(--color-success)' }}>100%</span></div>
        </div>

        <div style={{ display: 'flex', gap: '1rem' }}>
          <button className="btn btn-secondary" onClick={onClose} style={{ flex: 1 }}>Close</button>
          <button className="btn btn-primary" style={{ flex: 1 }}>Auto-Fix Issues</button>
        </div>
      </div>
    </div>
  );
}
