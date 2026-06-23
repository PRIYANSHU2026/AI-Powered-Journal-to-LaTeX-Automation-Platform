import { useNavigate } from 'react-router-dom';
import { JOURNAL_TEMPLATES } from '../utils/constants';
import { latexAPI } from '../api/client';
import DownloadIcon from '@mui/icons-material/Download';
import OpenInNewIcon from '@mui/icons-material/OpenInNew';

export default function JournalTemplateLibrary() {
  const navigate = useNavigate();

  const handleUseTemplate = (templateId) => {
    navigate(`/upload?template=${templateId}`);
  };

  const handleDownloadTemplate = async (templateId) => {
    try {
      const res = await latexAPI.generateTemplate({ journal_type: templateId });
      // Download as .tex file
      const blob = new Blob([res.data.template_code], { type: 'application/x-tex' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${templateId}_template.tex`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      console.error('Failed to download template:', err);
    }
  };

  return (
    <div className="page-container">
      <h1 style={{ marginBottom: '0.5rem' }}>Journal Template Library</h1>
      <p style={{ color: 'var(--text-secondary)', marginBottom: '2rem' }}>
        Choose a journal template for your paper — all major publishers supported
      </p>

      <div className="grid-cards">
        {JOURNAL_TEMPLATES.map((template) => (
          <div
            key={template.id}
            className="card card-glow"
            style={{ padding: '1.75rem', position: 'relative', overflow: 'hidden' }}
          >
            {/* Accent bar */}
            <div
              style={{
                position: 'absolute',
                top: 0,
                left: 0,
                right: 0,
                height: 4,
                background: `linear-gradient(90deg, ${template.color}, ${template.color}88)`,
              }}
            />

            <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', marginBottom: '1rem' }}>
              <span style={{ fontSize: '2rem' }}>{template.icon}</span>
              <div>
                <h4 style={{ marginBottom: 0 }}>{template.name}</h4>
                <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>{template.publisher}</span>
              </div>
            </div>

            <p style={{ color: 'var(--text-secondary)', fontSize: '0.875rem', marginBottom: '1.5rem', lineHeight: 1.6 }}>
              {template.description}
            </p>

            <div style={{ display: 'flex', gap: '0.75rem' }}>
              <button
                onClick={() => handleUseTemplate(template.id)}
                className="btn btn-primary"
                style={{ flex: 1, fontSize: '0.8rem' }}
              >
                <OpenInNewIcon fontSize="small" /> Use Template
              </button>
              <button
                onClick={() => handleDownloadTemplate(template.id)}
                className="btn btn-secondary"
                style={{ fontSize: '0.8rem' }}
              >
                <DownloadIcon fontSize="small" />
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
