import { useState } from 'react';
import { useAuth } from '../contexts/AuthContext';
import { useTheme } from '../contexts/ThemeContext';
import SaveIcon from '@mui/icons-material/Save';
import DarkModeIcon from '@mui/icons-material/DarkMode';
import LightModeIcon from '@mui/icons-material/LightMode';

export default function Settings() {
  const { user } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const [llmProvider, setLlmProvider] = useState('ollama');
  const [ollamaModel, setOllamaModel] = useState('llama3');
  const [ocrEngine, setOcrEngine] = useState('tesseract');
  const [autoSaveInterval, setAutoSaveInterval] = useState(5);

  return (
    <div className="page-container" style={{ maxWidth: 800 }}>
      <h1 style={{ marginBottom: '0.5rem' }}>Settings</h1>
      <p style={{ color: 'var(--text-secondary)', marginBottom: '2rem' }}>
        Configure your AutoLaTeX Research Assistant
      </p>

      {/* Profile */}
      <div className="card" style={{ padding: '1.5rem', marginBottom: '1.5rem' }}>
        <h3 style={{ fontSize: '1rem', marginBottom: '1rem' }}>Profile</h3>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
          <div>
            <label style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '0.375rem', fontWeight: 600 }}>Full Name</label>
            <input type="text" defaultValue={user?.full_name || ''} style={{ width: '100%', padding: '0.625rem', background: 'var(--surface-bg)', border: '1px solid var(--surface-border)', borderRadius: 'var(--radius-md)', color: 'var(--text-primary)' }} />
          </div>
          <div>
            <label style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '0.375rem', fontWeight: 600 }}>Email</label>
            <input type="email" defaultValue={user?.email || ''} disabled style={{ width: '100%', padding: '0.625rem', background: 'var(--surface-bg)', border: '1px solid var(--surface-border)', borderRadius: 'var(--radius-md)', color: 'var(--text-muted)' }} />
          </div>
        </div>
      </div>

      {/* Theme */}
      <div className="card" style={{ padding: '1.5rem', marginBottom: '1.5rem' }}>
        <h3 style={{ fontSize: '1rem', marginBottom: '1rem' }}>Appearance</h3>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div>
            <div style={{ fontWeight: 500 }}>Dark Mode</div>
            <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Toggle between light and dark themes</div>
          </div>
          <button onClick={toggleTheme} className="btn btn-secondary">
            {theme === 'dark' ? <LightModeIcon fontSize="small" /> : <DarkModeIcon fontSize="small" />}
            {theme === 'dark' ? 'Light Mode' : 'Dark Mode'}
          </button>
        </div>
      </div>

      {/* LLM Provider */}
      <div className="card" style={{ padding: '1.5rem', marginBottom: '1.5rem' }}>
        <h3 style={{ fontSize: '1rem', marginBottom: '1rem' }}>AI Configuration</h3>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
          <div>
            <label style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '0.375rem', fontWeight: 600 }}>LLM Provider</label>
            <select value={llmProvider} onChange={(e) => setLlmProvider(e.target.value)} style={{ width: '100%', padding: '0.625rem', background: 'var(--surface-bg)', border: '1px solid var(--surface-border)', borderRadius: 'var(--radius-md)', color: 'var(--text-primary)' }}>
              <option value="ollama">Ollama (Local)</option>
              <option value="openai">OpenAI</option>
              <option value="gemini">Google Gemini</option>
            </select>
          </div>
          <div>
            <label style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '0.375rem', fontWeight: 600 }}>Ollama Model</label>
            <select value={ollamaModel} onChange={(e) => setOllamaModel(e.target.value)} style={{ width: '100%', padding: '0.625rem', background: 'var(--surface-bg)', border: '1px solid var(--surface-border)', borderRadius: 'var(--radius-md)', color: 'var(--text-primary)' }}>
              <option value="llama3">Llama 3</option>
              <option value="deepseek-coder">DeepSeek</option>
              <option value="qwen2">Qwen 2</option>
              <option value="mistral">Mistral</option>
              <option value="glm4">GLM-4</option>
            </select>
          </div>
        </div>
      </div>

      {/* OCR & Processing */}
      <div className="card" style={{ padding: '1.5rem', marginBottom: '1.5rem' }}>
        <h3 style={{ fontSize: '1rem', marginBottom: '1rem' }}>Processing</h3>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
          <div>
            <label style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '0.375rem', fontWeight: 600 }}>OCR Engine</label>
            <select value={ocrEngine} onChange={(e) => setOcrEngine(e.target.value)} style={{ width: '100%', padding: '0.625rem', background: 'var(--surface-bg)', border: '1px solid var(--surface-border)', borderRadius: 'var(--radius-md)', color: 'var(--text-primary)' }}>
              <option value="tesseract">Tesseract OCR</option>
              <option value="easyocr">EasyOCR</option>
              <option value="vision">Vision AI (GLM-4V)</option>
            </select>
          </div>
          <div>
            <label style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '0.375rem', fontWeight: 600 }}>Auto-Save Interval (seconds)</label>
            <input type="number" value={autoSaveInterval} onChange={(e) => setAutoSaveInterval(Number(e.target.value))} min={1} max={60} style={{ width: '100%', padding: '0.625rem', background: 'var(--surface-bg)', border: '1px solid var(--surface-border)', borderRadius: 'var(--radius-md)', color: 'var(--text-primary)' }} />
          </div>
        </div>
      </div>

      <button className="btn btn-primary" style={{ padding: '0.75rem 2rem' }}>
        <SaveIcon fontSize="small" /> Save Settings
      </button>
    </div>
  );
}
