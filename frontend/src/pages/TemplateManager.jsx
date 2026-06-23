import ConstructionIcon from '@mui/icons-material/Construction';

export default function TemplateManager() {
  return (
    <div className="page-container">
      <h1 style={{ marginBottom: '0.5rem' }}>Template Manager</h1>
      <p style={{ color: 'var(--text-secondary)', marginBottom: '2rem' }}>
        Manage your custom LaTeX templates
      </p>
      <div className="card" style={{ padding: '4rem', textAlign: 'center' }}>
        <ConstructionIcon style={{ fontSize: 48, color: 'var(--text-muted)', marginBottom: '1rem' }} />
        <h3 style={{ color: 'var(--text-secondary)', marginBottom: '0.5rem' }}>Coming Soon</h3>
        <p style={{ color: 'var(--text-muted)' }}>Upload and manage custom .tex, .cls, .sty, and ZIP template packages</p>
      </div>
    </div>
  );
}
