import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { projectsAPI } from '../api/client';
import BookmarkIcon from '@mui/icons-material/Bookmark';
import OpenInNewIcon from '@mui/icons-material/OpenInNew';

export default function SavedProjects() {
  const [saved, setSaved] = useState([]);
  const navigate = useNavigate();

  useEffect(() => {
    projectsAPI.listSaved().then((res) => setSaved(res.data)).catch(console.error);
  }, []);

  return (
    <div className="page-container">
      <h1 style={{ marginBottom: '0.5rem' }}>Saved Projects</h1>
      <p style={{ color: 'var(--text-secondary)', marginBottom: '2rem' }}>
        Your bookmarked and saved projects
      </p>

      {saved.length === 0 ? (
        <div className="card" style={{ padding: '4rem', textAlign: 'center' }}>
          <BookmarkIcon style={{ fontSize: 48, color: 'var(--text-muted)', marginBottom: '1rem' }} />
          <h3 style={{ color: 'var(--text-secondary)' }}>No saved projects</h3>
          <p style={{ color: 'var(--text-muted)' }}>Save projects from the dashboard for quick access</p>
        </div>
      ) : (
        <div className="grid-cards">
          {saved.map((item) => (
            <div key={item.id} className="card card-glow" style={{ padding: '1.5rem' }}>
              <h4 style={{ marginBottom: '0.5rem' }}>{item.name}</h4>
              {item.description && (
                <p style={{ color: 'var(--text-muted)', fontSize: '0.875rem', marginBottom: '1rem' }}>
                  {item.description}
                </p>
              )}
              <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>
                Saved {new Date(item.saved_at).toLocaleDateString()}
              </div>
              <button
                onClick={() => navigate(`/editor?project=${item.project_id}`)}
                className="btn btn-primary"
                style={{ width: '100%', fontSize: '0.8rem' }}
              >
                <OpenInNewIcon fontSize="small" /> Open Project
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
