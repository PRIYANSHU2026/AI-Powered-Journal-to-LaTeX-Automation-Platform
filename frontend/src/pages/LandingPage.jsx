import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import AutoFixHighIcon from '@mui/icons-material/AutoFixHigh';
import DescriptionOutlinedIcon from '@mui/icons-material/DescriptionOutlined';
import AutoAwesomeOutlinedIcon from '@mui/icons-material/AutoAwesomeOutlined';
import SpeedOutlinedIcon from '@mui/icons-material/SpeedOutlined';
import CloudUploadOutlinedIcon from '@mui/icons-material/CloudUploadOutlined';

const features = [
  {
    icon: <DescriptionOutlinedIcon style={{ fontSize: 32, fontWeight: 300 }} />,
    title: 'Multi-Format Upload',
    description: 'Upload DOCX, PDF, Markdown, images, and scanned documents. Our AI extracts content automatically.',
  },
  {
    icon: <AutoAwesomeOutlinedIcon style={{ fontSize: 32, fontWeight: 300 }} />,
    title: 'AI-Powered Conversion',
    description: 'Advanced LLM integration detects sections, generates LaTeX, creates citations, and places figures.',
  },
  {
    icon: <SpeedOutlinedIcon style={{ fontSize: 32, fontWeight: 300 }} />,
    title: 'Journal Templates',
    description: 'Built-in templates for IEEE, Springer, ACM, Elsevier, Nature. Upload custom templates too.',
  },
  {
    icon: <CloudUploadOutlinedIcon style={{ fontSize: 32, fontWeight: 300 }} />,
    title: 'OCR & Vision AI',
    description: 'Extract text from scanned papers using Tesseract, EasyOCR, or GLM-4V vision models.',
  },
];

export default function LandingPage() {
  const [isLogin, setIsLogin] = useState(true);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [error, setError] = useState('');
  const { login, register, loading } = useAuth();
  const navigate = useNavigate();

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');

    let result;
    if (isLogin) {
      result = await login(email, password);
    } else {
      if (!fullName.trim()) {
        setError('Full name is required');
        return;
      }
      result = await register(email, password, fullName);
    }

    if (result.success) {
      navigate('/dashboard');
    } else {
      setError(result.error);
    }
  };

  return (
    <div className="gradient-hero" style={{ display: 'flex', minHeight: '100vh', width: '100vw', overflow: 'hidden', position: 'relative', alignItems: 'center' }}>
      
      {/* Interactive AI Floating Elements */}
      <div className="animate-float" style={{ position: 'absolute', top: '5%', left: '10%', width: '40vw', height: '40vw', background: 'radial-gradient(circle, rgba(20,184,166,0.08) 0%, transparent 60%)', borderRadius: '50%', zIndex: 0 }} />
      <div className="animate-float" style={{ position: 'absolute', bottom: '-10%', right: '5%', width: '35vw', height: '35vw', background: 'radial-gradient(circle, rgba(99,102,241,0.08) 0%, transparent 60%)', borderRadius: '50%', zIndex: 0, animationDelay: '2s' }} />

      <div style={{ display: 'flex', width: '100%', maxWidth: '1400px', margin: '0 auto', zIndex: 1, position: 'relative', alignItems: 'center', justifyContent: 'space-between', padding: '2rem 4rem' }}>
        
        {/* Left Area: Hero & Features */}
        <div style={{ flex: '1.2', display: 'flex', flexDirection: 'column', paddingRight: '4rem' }}>
        <header style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', marginBottom: 'auto' }}>
          <div
            className="animate-pulse-glow"
            style={{
              width: 48,
              height: 48,
              borderRadius: 'var(--radius-lg)',
              background: 'linear-gradient(135deg, var(--color-primary-500), var(--color-primary-700))',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <AutoFixHighIcon style={{ color: 'white', fontSize: 28 }} />
          </div>
          <div>
            <span style={{ fontWeight: 900, fontSize: '1.5rem', color: 'white' }}>AutoLaTeX</span>
            <span style={{ fontSize: '0.85rem', color: 'var(--color-primary-300)', display: 'block', marginTop: -4 }}>Research Assistant</span>
          </div>
        </header>

        <div className="animate-fadeIn" style={{ marginTop: '4rem', marginBottom: 'auto', maxWidth: 700 }}>
          <div
            className="badge badge-info"
            style={{ marginBottom: '1.5rem', background: 'rgba(99, 102, 241, 0.2)', color: 'var(--color-primary-200)', fontSize: '0.9rem', padding: '0.5rem 1rem' }}
          >
            ✨ The Future of Academic Publishing
          </div>
          <h1
            style={{
              fontSize: '4.5rem',
              fontWeight: 900,
              lineHeight: 1.05,
              color: 'white',
              marginBottom: '1.5rem',
              letterSpacing: '-0.04em',
            }}
          >
            Draft to{' '}
            <span
              style={{
                color: 'var(--color-accent-500)',
              }}
            >
              Publication
            </span><br />
            in Seconds.
          </h1>
          <p
            style={{
              fontSize: '1.25rem',
              color: 'var(--color-primary-100)',
              lineHeight: 1.6,
              marginBottom: '3rem',
            }}
          >
            Transform messy DOCX, PDF, and Markdown drafts into perfect, journal-ready LaTeX documents instantly with AI.
          </p>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '2rem' }}>
            {features.map((f, i) => (
              <div key={i} style={{ display: 'flex', gap: '1rem', alignItems: 'flex-start' }}>
                <div style={{ 
                  background: 'rgba(255,255,255,0.1)', 
                  padding: '0.75rem', 
                  borderRadius: '1rem',
                  color: 'var(--color-primary-300)'
                }}>
                  {f.icon}
                </div>
                <div>
                  <h4 style={{ color: 'white', fontSize: '1.1rem', marginBottom: '0.25rem' }}>{f.title}</h4>
                  <p style={{ color: 'var(--color-primary-200)', fontSize: '0.85rem', lineHeight: 1.5 }}>
                    {f.description}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

        {/* Right Area: Floating Auth Form (Glassmorphism) */}
        <div style={{ flex: '0.8', display: 'flex', justifyContent: 'flex-end' }}>
          <div 
            style={{ 
              width: '100%', 
              maxWidth: 440, 
              background: 'rgba(15, 23, 42, 0.4)', // dark slate glass
              backdropFilter: 'blur(20px)',
              WebkitBackdropFilter: 'blur(20px)',
              border: '1px solid rgba(255,255,255,0.1)',
              borderRadius: 'var(--radius-lg)',
              padding: '2.5rem',
              boxShadow: '0 25px 50px -12px rgba(0,0,0,0.5)',
              color: 'white'
            }}
          >
            <div style={{ textAlign: 'center', marginBottom: '2.5rem' }}>
              <h2 style={{ fontSize: '2rem', fontWeight: 800, marginBottom: '0.5rem', color: 'white' }}>
                {isLogin ? 'Welcome Back' : 'Create Account'}
              </h2>
              <p style={{ color: 'rgba(255,255,255,0.7)' }}>
                {isLogin ? 'Sign in to access your projects' : 'Start converting your papers today'}
              </p>
          </div>

          {error && (
            <div style={{
              background: 'rgba(239, 68, 68, 0.1)', border: '1px solid rgba(239, 68, 68, 0.3)',
              borderRadius: 'var(--radius-md)', padding: '1rem', marginBottom: '1.5rem',
              color: 'var(--color-error)', fontSize: '0.9rem', textAlign: 'center'
            }}>
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
            {!isLogin && (
              <div>
                <label style={{ display: 'block', fontSize: '0.85rem', fontWeight: 600, color: 'rgba(255,255,255,0.8)', marginBottom: '0.5rem' }}>
                  Full Name
                </label>
                <input
                  type="text"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="John Doe"
                  className="input-field"
                  style={{ width: '100%', padding: '0.875rem 1rem', background: 'rgba(255,255,255,0.05)', color: 'white', border: '1px solid rgba(255,255,255,0.2)', borderRadius: 'var(--radius-md)' }}
                />
              </div>
            )}

            <div>
              <label style={{ display: 'block', fontSize: '0.85rem', fontWeight: 600, color: 'rgba(255,255,255,0.8)', marginBottom: '0.5rem' }}>
                Email Address
              </label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@university.edu"
                required
                className="input-field"
                style={{ width: '100%', padding: '0.875rem 1rem', background: 'rgba(255,255,255,0.05)', color: 'white', border: '1px solid rgba(255,255,255,0.2)', borderRadius: 'var(--radius-md)' }}
              />
            </div>

            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.5rem' }}>
                <label style={{ fontSize: '0.85rem', fontWeight: 600, color: 'rgba(255,255,255,0.8)' }}>
                  Password
                </label>
                {isLogin && (
                  <a href="#" style={{ fontSize: '0.85rem', color: 'var(--color-primary-500)', textDecoration: 'none' }}>
                    Forgot password?
                  </a>
                )}
              </div>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                required
                className="input-field"
                style={{ width: '100%', padding: '0.875rem 1rem', background: 'rgba(255,255,255,0.05)', color: 'white', border: '1px solid rgba(255,255,255,0.2)', borderRadius: 'var(--radius-md)' }}
              />
            </div>

            <button
              type="submit"
              disabled={loading}
              className="btn btn-primary"
              style={{ 
                width: '100%', 
                padding: '1rem', 
                marginTop: '1rem', 
                fontSize: '1rem', 
                fontWeight: 700 
              }}
            >
              {loading ? 'Processing...' : isLogin ? 'Sign In' : 'Create Account'}
            </button>
          </form>

          <div style={{ textAlign: 'center', marginTop: '2.5rem' }}>
            <span style={{ color: 'rgba(255,255,255,0.6)' }}>
              {isLogin ? "Don't have an account? " : 'Already have an account? '}
            </span>
            <button
              type="button"
              onClick={() => {
                setIsLogin(!isLogin);
                setError('');
              }}
              style={{
                background: 'none',
                border: 'none',
                color: 'var(--color-primary-500)',
                fontWeight: 600,
                cursor: 'pointer',
                fontSize: '1rem',
                padding: 0
              }}
            >
              {isLogin ? 'Sign Up' : 'Sign In'}
            </button>
          </div>
        </div>
      </div>
      </div>
    </div>
  );
}
