import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { projectsAPI } from '../api/client';
import { useAuth } from '../contexts/AuthContext';
import AddIcon from '@mui/icons-material/Add';
import CloudUploadIcon from '@mui/icons-material/CloudUpload';
import DescriptionIcon from '@mui/icons-material/Description';
import FolderIcon from '@mui/icons-material/Folder';
import TrendingUpIcon from '@mui/icons-material/TrendingUp';
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome';
import SettingsSuggestIcon from '@mui/icons-material/SettingsSuggest';
import MenuBookIcon from '@mui/icons-material/MenuBook';

export default function Dashboard() {
  const [projects, setProjects] = useState([]);
  const [loading, setLoading] = useState(true);
  const { user } = useAuth();
  const navigate = useNavigate();



  const loadProjects = async () => {
    try {
      const res = await projectsAPI.list();
      setProjects(res.data);
    } catch (err) {
      console.error('Failed to load projects:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadProjects();
  }, []);

  const createProject = async () => {
    try {
      const res = await projectsAPI.create({ title: 'New Research Paper' });
      navigate(`/upload?project=${res.data.id}`);
    } catch (err) {
      console.error('Failed to create project:', err);
    }
  };

  const stats = [
    { label: 'Total Projects', value: projects.length, icon: <FolderIcon />, color: 'var(--color-primary-500)' },
    { label: 'Compiled Drafts', value: projects.filter((p) => p.status === 'compiled').length, icon: <TrendingUpIcon />, color: 'var(--color-success)' },
    { label: 'In Progress', value: projects.filter((p) => ['processing', 'analyzed', 'generated'].includes(p.status)).length, icon: <DescriptionIcon />, color: 'var(--color-warning)' },
  ];

  const features = [
    {
      title: "1. Upload Your Draft",
      description: "Support for DOCX, Markdown, PDF, and Scanned images. Drag & drop files directly into the Upload Center.",
      icon: <CloudUploadIcon fontSize="large" />,
      color: "#6366f1",
      action: () => navigate('/upload'),
      btnText: "Go to Upload"
    },
    {
      title: "2. AI Content Extraction",
      description: "Our vision models and LLMs extract structure, equations, and tables automatically with extreme precision.",
      icon: <AutoAwesomeIcon fontSize="large" />,
      color: "#ec4899",
      action: null,
      btnText: null
    },
    {
      title: "3. Choose Journal Template",
      description: "Pick from IEEE, Springer, ACM, Elsevier, Nature, or upload your own custom template for publication.",
      icon: <MenuBookIcon fontSize="large" />,
      color: "#8b5cf6",
      action: () => navigate('/journal-library'),
      btnText: "Browse Library"
    },
    {
      title: "4. Live LaTeX Editing",
      description: "Compile dynamically, adjust the AI output, and export to PDF or Zip when you are ready to publish.",
      icon: <SettingsSuggestIcon fontSize="large" />,
      color: "#10b981",
      action: null,
      btnText: null
    }
  ];

  return (
    <div className="page-container animate-fadeIn">
      {/* Welcome */}
      <div style={{ marginBottom: '2.5rem', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <h1 style={{ marginBottom: '0.5rem', fontSize: '2.25rem', fontWeight: 800 }}>
            Welcome back, {user?.full_name?.split(' ')[0] || 'Researcher'} 👋
          </h1>
          <p style={{ color: 'var(--text-secondary)', fontSize: '1.1rem' }}>
            Manage your research papers and accelerate your publication workflow.
          </p>
        </div>
        <button onClick={createProject} className="btn btn-primary animate-pulse-glow" style={{ padding: '0.75rem 1.5rem', fontWeight: 600 }}>
          <AddIcon fontSize="small" /> New LaTeX Project
        </button>
      </div>

      {/* Stats */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '1.5rem', marginBottom: '3rem' }}>
        {stats.map((stat) => (
          <div key={stat.label} className="card card-glow" style={{ padding: '1.5rem', borderLeft: `4px solid ${stat.color}` }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <div>
                <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)', marginBottom: '0.5rem', textTransform: 'uppercase', letterSpacing: '0.05em', fontWeight: 600 }}>
                  {stat.label}
                </div>
                <div style={{ fontSize: '2.5rem', fontWeight: 800, color: 'var(--text-primary)', lineHeight: 1 }}>
                  {stat.value}
                </div>
              </div>
              <div
                style={{
                  width: 56,
                  height: 56,
                  borderRadius: '50%',
                  background: `${stat.color}15`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  color: stat.color,
                }}
              >
                {stat.icon}
              </div>
            </div>
          </div>
        ))}
      </div>

      {/* Interactive Platform Guide */}
      <div style={{ marginBottom: '2rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem' }}>
          <h3 style={{ fontSize: '1.5rem', fontWeight: 700 }}>How AutoLaTeX Works</h3>
          <span className="badge badge-info" style={{ cursor: 'pointer' }} onClick={() => navigate('/upload')}>
            View Recent Projects in Upload Center →
          </span>
        </div>
        
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))', gap: '1.5rem' }}>
          {features.map((feat, i) => (
            <div key={i} className="card" style={{ 
              padding: '2rem 1.5rem', 
              display: 'flex', 
              flexDirection: 'column', 
              alignItems: 'center', 
              textAlign: 'center',
              transition: 'transform 0.2s, box-shadow 0.2s',
              cursor: feat.action ? 'pointer' : 'default'
            }}
            onMouseOver={(e) => { e.currentTarget.style.transform = 'translateY(-5px)'; e.currentTarget.style.boxShadow = '0 10px 25px rgba(0,0,0,0.1)'; }}
            onMouseOut={(e) => { e.currentTarget.style.transform = 'translateY(0)'; e.currentTarget.style.boxShadow = 'var(--shadow-md)'; }}
            onClick={feat.action}
            >
              <div style={{ 
                width: 64, height: 64, borderRadius: '1rem', 
                background: `${feat.color}20`, color: feat.color, 
                display: 'flex', alignItems: 'center', justifyContent: 'center', 
                marginBottom: '1.5rem' 
              }}>
                {feat.icon}
              </div>
              <h4 style={{ fontSize: '1.1rem', marginBottom: '0.75rem', fontWeight: 600 }}>{feat.title}</h4>
              <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem', lineHeight: 1.6, flex: 1 }}>
                {feat.description}
              </p>
              {feat.btnText && (
                <button 
                  className="btn btn-secondary" 
                  style={{ marginTop: '1.5rem', width: '100%', borderRadius: 'var(--radius-full)' }}
                >
                  {feat.btnText}
                </button>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
