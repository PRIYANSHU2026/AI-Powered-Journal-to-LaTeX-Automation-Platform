import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { projectsAPI } from '../api/client';
import HistoryIcon from '@mui/icons-material/History';

export default function ProjectHistory() {
  const [projects, setProjects] = useState([]);
  const navigate = useNavigate();

  useEffect(() => {
    projectsAPI.list(0, 100).then((res) => setProjects(res.data)).catch(console.error);
  }, []);

  return (
    <div className="page-container">
      <h1 style={{ marginBottom: '0.5rem' }}>Project History</h1>
      <p style={{ color: 'var(--text-secondary)', marginBottom: '2rem' }}>
        View all your past projects and their version history
      </p>

      {projects.length === 0 ? (
        <div className="card" style={{ padding: '4rem', textAlign: 'center' }}>
          <HistoryIcon style={{ fontSize: 48, color: 'var(--text-muted)', marginBottom: '1rem' }} />
          <h3 style={{ color: 'var(--text-secondary)' }}>No history yet</h3>
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
          {projects.map((project) => (
            <div
              key={project.id}
              className="card"
              style={{ padding: '1.25rem', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '1rem' }}
              onClick={() => navigate(`/editor?project=${project.id}`)}
            >
              <HistoryIcon style={{ color: 'var(--color-primary-500)' }} />
              <div style={{ flex: 1 }}>
                <div style={{ fontWeight: 600 }}>{project.title}</div>
                <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                  {new Date(project.updated_at).toLocaleString()} • {project.status}
                </div>
              </div>
              <span className={`badge badge-${project.status === 'compiled' ? 'success' : 'info'}`}>
                {project.status}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
