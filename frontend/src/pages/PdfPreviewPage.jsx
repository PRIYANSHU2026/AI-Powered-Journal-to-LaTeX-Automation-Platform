import PictureAsPdfIcon from '@mui/icons-material/PictureAsPdf';

export default function PdfPreviewPage() {
  return (
    <div className="page-container">
      <h1 style={{ marginBottom: '0.5rem' }}>PDF Preview</h1>
      <p style={{ color: 'var(--text-secondary)', marginBottom: '2rem' }}>
        Preview your compiled LaTeX documents
      </p>
      <div className="card" style={{ padding: '4rem', textAlign: 'center' }}>
        <PictureAsPdfIcon style={{ fontSize: 48, color: 'var(--text-muted)', marginBottom: '1rem' }} />
        <h3 style={{ color: 'var(--text-secondary)', marginBottom: '0.5rem' }}>No PDF to Preview</h3>
        <p style={{ color: 'var(--text-muted)' }}>Compile your LaTeX in the editor to see the PDF preview here</p>
      </div>
    </div>
  );
}
