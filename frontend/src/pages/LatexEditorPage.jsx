import { useState, useEffect, useRef, useCallback } from 'react';
import { useSearchParams, useNavigate } from 'react-router-dom';
import toast from 'react-hot-toast';
import { Panel, Group as PanelGroup, Separator as PanelResizeHandle } from 'react-resizable-panels';
import Editor, { DiffEditor } from '@monaco-editor/react';
import { latexAPI, projectsAPI } from '../api/client';
import { useTheme } from '../contexts/ThemeContext';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import SaveIcon from '@mui/icons-material/Save';
import CodeIcon from '@mui/icons-material/Code';
import CheckIcon from '@mui/icons-material/Check';
import ErrorBoundary from '../components/ErrorBoundary';
import DownloadIcon from '@mui/icons-material/Download';
import AutoFixHighIcon from '@mui/icons-material/AutoFixHigh';
import RefreshIcon from '@mui/icons-material/Refresh';
import SmartToyIcon from '@mui/icons-material/SmartToy';
import PictureAsPdfIcon from '@mui/icons-material/PictureAsPdf';
import ReviewClassification from './ReviewClassification';
import AIChatPanel from '../components/AIChatPanel';

export default function LatexEditorPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const projectId = searchParams.get('project');
  const [latexContent, setLatexContent] = useState('% Welcome to AutoLaTeX Editor\n% Start typing or generate LaTeX from your uploaded documents\n\n\\documentclass[conference]{IEEEtran}\n\\usepackage{graphicx}\n\\usepackage{amsmath}\n\\usepackage{booktabs}\n\\usepackage{hyperref}\n\n\\title{Your Research Paper Title}\n\\author{Author Name}\n\n\\begin{document}\n\\maketitle\n\n\\begin{abstract}\nYour abstract goes here.\n\\end{abstract}\n\n\\section{Introduction}\nStart writing your introduction...\n\n\\end{document}');
  const [compiling, setCompiling] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [compileLog, setCompileLog] = useState('');
  const [showLog, setShowLog] = useState(false);
  const [saved, setSaved] = useState(true);
  const { theme } = useTheme();
  const saveTimerRef = useRef(null);
  const [projectData, setProjectData] = useState(null);
  const [showSidebar, setShowSidebar] = useState(true);
  const [sidebarTab, setSidebarTab] = useState('review'); // 'review' | 'sources' | 'template'
  const [pdfPath, setPdfPath] = useState(null);
  const [pdfKey, setPdfKey] = useState(Date.now());
  const [activePreview, setActivePreview] = useState(null);
  const [drafts, setDrafts] = useState([]);
  const [ollamaModels, setOllamaModels] = useState(null);
  const [selectedModel, setSelectedModel] = useState('');
  const [showChat, setShowChat] = useState(false);
  const [editorSelectedText, setEditorSelectedText] = useState('');
  const [diffMode, setDiffMode] = useState(false);
  const [proposedContent, setProposedContent] = useState('');
  const editorRef = useRef(null);
  const [templateCode, setTemplateCode] = useState('');

  // Fetch initial template code from backend based on URL parameter
  useEffect(() => {
    const urlTemplate = searchParams.get('template') || 'ieee';
    latexAPI.generateTemplate({ journal_type: urlTemplate })
      .then(res => {
        if (res.data && res.data.template_code) {
          setTemplateCode(res.data.template_code);
        }
      })
      .catch(err => console.error('Failed to load template code:', err));
  }, [searchParams]);

  // Auto-save with debounce
  useEffect(() => {
    if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
    saveTimerRef.current = setTimeout(() => {
      if (!saved && projectId) {
        handleSave();
      }
    }, 5000);
    return () => clearTimeout(saveTimerRef.current);
  }, [latexContent]);

  // Fetch project data and models
  useEffect(() => {
    if (projectId) {
      const savedPdf = localStorage.getItem(`pdfPath_${projectId}`);
      if (savedPdf) {
        setPdfPath(savedPdf);
        setActivePreview({ type: 'pdf', path: savedPdf });
      }

      projectsAPI.get(projectId)
        .then(res => setProjectData(res.data))
        .catch(err => console.error('Failed to load project details:', err));
      
      latexAPI.getDrafts(projectId)
        .then(res => setDrafts(res.data))
        .catch(err => console.error('Failed to load drafts:', err));

      latexAPI.detectModels()
        .then(res => {
          setOllamaModels(res.data);
          if (res.data.llm_models && res.data.llm_models.length > 0) {
            setSelectedModel(res.data.llm_models[0].name);
          }
        })
        .catch(err => console.error('Model detection failed:', err));
    }
  }, [projectId]);

  const handleEditorChange = (value) => {
    setLatexContent(value || '');
    setSaved(false);
  };

  const handleSave = async () => {
    if (projectId) {
      try {
        setSaved(true);
      } catch (err) {
        console.error('Save failed:', err);
      }
    }
  };

  const handleGenerate = async () => {
    if (!projectId) return;
    setGenerating(true);
    setShowLog(true);
    setCompileLog('Filling template with classified content... (instant, no AI)');

    try {
      const urlTemplate = searchParams.get('template') || 'ieee';
      
      const res = await latexAPI.fillTemplate({
        project_id: projectId,
        template_type: urlTemplate,
        custom_template_code: templateCode || null,
      });

      if (res.data.latex_content) {
        setLatexContent(res.data.latex_content);
        setCompileLog('✅ Template filled successfully! Content mapped to LaTeX structure.\nYou can now edit the code and compile to PDF.');
        setSaved(false);
      } else {
        setCompileLog('❌ No LaTeX content returned. Make sure you classified the document first.');
      }
    } catch (err) {
      console.error('Template fill failed:', err);
      setCompileLog('❌ Template fill failed: ' + (err.response?.data?.detail || err.message));
    } finally {
      setGenerating(false);
    }
  };

  const handleAIGenerate = async () => {
    if (!projectId) return;
    setGenerating(true);
    setShowLog(true);
    setCompileLog(`Using Ollama (${selectedModel || 'default'}) to format sections and fill template...\n\n`);
    setLatexContent('% Generating, please wait...\n');
    setSaved(false);

    try {
      const urlTemplate = searchParams.get('template') || 'ieee';
      const token = localStorage.getItem('autolatex_token');
      
      const response = await fetch('/api/v1/latex/generate/stream', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token}`
        },
        body: JSON.stringify({
          project_id: projectId,
          model_name: selectedModel || null,
          options: {
            template_type: urlTemplate,
            custom_template_code: templateCode || null,
          }
        })
      });

      if (!response.ok) {
        throw new Error(`Server error: ${response.status}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let fullContent = '';
      let latexStarted = false;
      
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        
        const chunk = decoder.decode(value, { stream: true });
        fullContent += chunk;
        
        // Show progress comments in the log, but start editor once we see real LaTeX
        if (!latexStarted && chunk.includes('% DONE')) {
          latexStarted = true;
          setLatexContent('');
        }
        
        if (latexStarted) {
          setLatexContent(prev => prev + chunk);
        } else {
          // Show streaming progress comments in the log
          setCompileLog(prev => prev + chunk);
        }
      }
      
      setCompileLog(prev => prev + '\n\n✅ AI Generation completed! Sections formatted and assembled into template.\nYou can now compile to PDF.');
      
    } catch (err) {
      console.error('AI Generation failed:', err);
      setCompileLog(prev => prev + '\n\n❌ AI Generation failed: ' + err.message);
    } finally {
      setGenerating(false);
    }
  };

  const handleCompile = async () => {
    setCompiling(true);
    setCompileLog('');
    try {
      const res = await latexAPI.compile({
        project_id: projectId || 'temp',
        latex_content: latexContent,
      });
      if (res.data.success) {
        setCompileLog('✅ Compilation successful!\nPDF generated.');
        if (res.data.pdf_path) {
          setPdfPath(res.data.pdf_path);
          setPdfKey(Date.now());
          if (projectId) localStorage.setItem(`pdfPath_${projectId}`, res.data.pdf_path);
          setActivePreview({ type: 'pdf', path: res.data.pdf_path });
          
          if (projectId) {
            latexAPI.getDrafts(projectId)
              .then(dRes => setDrafts(dRes.data))
              .catch(err => console.error('Failed to reload drafts:', err));
          }
        }
      } else {
        setCompileLog('❌ Compilation failed:\n' + (res.data.errors?.join('\n') || 'Unknown error') + '\n\nFull Log:\n' + (res.data.log || ''));
      }
      setShowLog(true);
    } catch (err) {
      setCompileLog('❌ Error: ' + (err.response?.data?.detail || err.message));
      setShowLog(true);
    } finally {
      setCompiling(false);
    }
  };

  const handleDeleteDraft = async (draftId, e) => {
    e.stopPropagation();
    if (!window.confirm("Are you sure you want to delete this draft?")) return;
    try {
      await latexAPI.deleteDraft(draftId);
      setDrafts(prev => prev.filter(d => d.id !== draftId));
      // If active preview is this draft, close it
      const deletedDraft = drafts.find(d => d.id === draftId);
      if (deletedDraft && activePreview && activePreview.path === deletedDraft.compiled_pdf_path) {
        setActivePreview(null);
        if (pdfPath === deletedDraft.compiled_pdf_path) {
            setPdfPath(null);
            localStorage.removeItem(`pdfPath_${projectId}`);
        }
      }
    } catch (err) {
      console.error('Failed to delete draft:', err);
      alert('Failed to delete draft: ' + err.message);
    }
  };

  const handleDownload = () => {
    const blob = new Blob([latexContent], { type: 'application/x-tex' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'main.tex';
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div style={{ height: 'calc(100vh - 60px)', display: 'flex', flexDirection: 'column' }}>
    <ErrorBoundary>
      {/* Toolbar */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: '0.5rem',
          padding: '0.75rem 1.5rem',
          background: 'var(--surface-card)',
          borderBottom: '1px solid var(--surface-border)',
        }}
      >
        <button onClick={() => setShowSidebar(!showSidebar)} className="btn btn-secondary" style={{ fontSize: '0.8rem', marginRight: '0.5rem' }}>
          {showSidebar ? 'Hide Sources' : 'Show Sources'}
        </button>
        <button onClick={handleGenerate} disabled={generating || !projectId} className="btn btn-secondary" style={{ fontSize: '0.8rem' }} title="Instant, zero-AI copy-paste">
          <AutoFixHighIcon fontSize="small" />
          {generating ? 'Filling...' : 'Fill Template'}
        </button>
        <button onClick={handleAIGenerate} disabled={generating || !projectId} className="btn btn-primary" style={{ fontSize: '0.8rem' }} title="Use Ollama to generate structural LaTeX">
          <AutoFixHighIcon fontSize="small" />
          {generating ? 'Generating...' : 'AI Generate'}
        </button>
        {ollamaModels?.llm_models?.length > 0 && (
          <select
            value={selectedModel}
            onChange={(e) => setSelectedModel(e.target.value)}
            className="input"
            style={{ fontSize: '0.8rem', padding: '0.2rem 0.5rem', marginLeft: 'auto' }}
            disabled={generating}
            title="Select the Ollama language model for AI Generate"
          >
            {ollamaModels.llm_models.map(m => (
              <option key={m.name} value={m.name}>{m.name}</option>
            ))}
          </select>
        )}
        <button onClick={handleCompile} disabled={compiling} className="btn btn-accent" style={{ fontSize: '0.8rem' }}>
          <PlayArrowIcon fontSize="small" />
          {compiling ? 'Compiling...' : 'Compile PDF'}
        </button>
        <button 
          onClick={() => navigate(`/preview?project=${projectId || 'temp'}&pdf=${encodeURIComponent(pdfPath || '')}`)} 
          disabled={!pdfPath} 
          className="btn btn-primary" 
          style={{ fontSize: '0.8rem' }}
          title="Open AI Publication Review Workspace"
        >
          <PictureAsPdfIcon fontSize="small" style={{ marginRight: '4px' }} /> Review PDF
        </button>
        <button onClick={handleSave} className="btn btn-secondary" style={{ fontSize: '0.8rem' }}>
          <SaveIcon fontSize="small" />
          {saved ? 'Saved' : 'Save'}
        </button>
        <button onClick={handleDownload} className="btn btn-secondary" style={{ fontSize: '0.8rem' }}>
          <DownloadIcon fontSize="small" /> Download .tex
        </button>

        <div style={{ flex: 1 }} />

        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          <div
            style={{
              width: 8,
              height: 8,
              borderRadius: '50%',
              background: saved ? 'var(--color-success)' : 'var(--color-warning)',
            }}
          />
          <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
            {saved ? 'All changes saved' : 'Unsaved changes'}
          </span>
        </div>

        <button
          onClick={() => setShowChat(!showChat)}
          className={`btn ${showChat ? 'btn-primary' : 'btn-secondary'}`}
          style={{ fontSize: '0.8rem', display: 'flex', alignItems: 'center', gap: '0.3rem' }}
          title="Toggle AI Research Assistant"
        >
          <SmartToyIcon fontSize="small" />
          AI Chat
        </button>

        <button
          onClick={() => setShowLog(!showLog)}
          className="btn btn-icon btn-secondary"
          title="Toggle compile log"
        >
          <RefreshIcon fontSize="small" />
        </button>
      </div>

      {/* Main Content Area */}
      <div style={{ flex: 1, display: 'flex', position: 'relative', overflow: 'hidden' }}>
        
        {/* Sidebar (Sources or Classification) */}
        {showSidebar && (
          <div style={{ 
            width: sidebarTab === 'review' ? 450 : 320, 
            background: 'var(--surface-bg)', 
            borderRight: '1px solid var(--surface-border)', 
            display: 'flex', 
            flexDirection: 'column',
            transition: 'width 0.2s'
          }}>
            <div style={{ display: 'flex', borderBottom: '1px solid var(--surface-border)' }}>
              <button 
                onClick={() => setSidebarTab('review')}
                style={{
                  flex: 1, padding: '0.65rem', background: 'transparent', border: 'none',
                  borderBottom: sidebarTab === 'review' ? '2px solid var(--color-primary-500)' : '2px solid transparent',
                  color: sidebarTab === 'review' ? 'var(--color-primary-500)' : 'var(--text-muted)',
                  fontWeight: sidebarTab === 'review' ? 600 : 400,
                  cursor: 'pointer', fontSize: '0.8rem'
                }}
              >
                Sections
              </button>
              <button 
                onClick={() => setSidebarTab('template')}
                style={{
                  flex: 1, padding: '0.65rem', background: 'transparent', border: 'none',
                  borderBottom: sidebarTab === 'template' ? '2px solid var(--color-primary-500)' : '2px solid transparent',
                  color: sidebarTab === 'template' ? 'var(--color-primary-500)' : 'var(--text-muted)',
                  fontWeight: sidebarTab === 'template' ? 600 : 400,
                  cursor: 'pointer', fontSize: '0.8rem'
                }}
              >
                Template
              </button>
              <button 
                onClick={() => setSidebarTab('sources')}
                style={{
                  flex: 1, padding: '0.65rem', background: 'transparent', border: 'none',
                  borderBottom: sidebarTab === 'sources' ? '2px solid var(--color-primary-500)' : '2px solid transparent',
                  color: sidebarTab === 'sources' ? 'var(--color-primary-500)' : 'var(--text-muted)',
                  fontWeight: sidebarTab === 'sources' ? 600 : 400,
                  cursor: 'pointer', fontSize: '0.8rem'
                }}
              >
                Sources
              </button>
              <button 
                onClick={() => setSidebarTab('drafts')}
                style={{
                  flex: 1, padding: '0.65rem', background: 'transparent', border: 'none',
                  borderBottom: sidebarTab === 'drafts' ? '2px solid var(--color-primary-500)' : '2px solid transparent',
                  color: sidebarTab === 'drafts' ? 'var(--color-primary-500)' : 'var(--text-muted)',
                  fontWeight: sidebarTab === 'drafts' ? 600 : 400,
                  cursor: 'pointer', fontSize: '0.8rem'
                }}
              >
                Drafts
              </button>
            </div>

            {sidebarTab === 'review' ? (
              <div style={{ flex: 1, overflow: 'hidden' }}>
                <ReviewClassification 
                  embedded={true} 
                  projectIdProp={projectId} 
                  mode="editor"
                  initialTemplate={searchParams.get('template') || 'ieee'}
                  onSave={(classified, newTemplate) => {
                    toast.success('Classification saved');
                    if (newTemplate && newTemplate !== (searchParams.get('template') || 'ieee')) {
                      // Update URL param so editor knows about template change
                      const newParams = new URLSearchParams(searchParams);
                      newParams.set('template', newTemplate);
                      setSearchParams(newParams);
                      // We also might need to re-fetch the template code
                      latexAPI.generateTemplate({ journal_type: newTemplate })
                        .then(res => {
                          if (res.data && res.data.template_code) {
                            setTemplateCode(res.data.template_code);
                          }
                        })
                        .catch(err => console.error('Failed to load template code:', err));
                    }
                  }} 
                />
              </div>
            ) : sidebarTab === 'template' ? (
              <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
                <div style={{ padding: '0.75rem 1rem', borderBottom: '1px solid var(--surface-border)', background: 'var(--surface-card)' }}>
                  <div style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', marginBottom: '0.25rem' }}>IEEE Template Editor</div>
                  <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Edit the template structure. Placeholders: <code>{'{{TITLE}} {{AUTHORS}} {{ABSTRACT}} {{KEYWORDS}} {{BODY}} {{REFERENCES}}'}</code></div>
                </div>
                <textarea
                  value={templateCode}
                  onChange={(e) => setTemplateCode(e.target.value)}
                  style={{
                    flex: 1,
                    width: '100%',
                    background: 'var(--surface-bg)',
                    color: 'var(--text-primary)',
                    border: 'none',
                    padding: '1rem',
                    fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
                    fontSize: '0.72rem',
                    lineHeight: 1.6,
                    resize: 'none',
                    outline: 'none',
                    overflowY: 'auto',
                  }}
                  spellCheck={false}
                  placeholder="Paste your LaTeX template here with {{TITLE}}, {{AUTHORS}}, {{ABSTRACT}}, {{KEYWORDS}}, {{BODY}}, {{REFERENCES}} placeholders..."
                />
              </div>
            ) : sidebarTab === 'drafts' ? (
              <div style={{ flex: 1, overflowY: 'auto', padding: '1rem' }}>
                <h4 style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', marginBottom: '0.75rem', textTransform: 'uppercase', letterSpacing: '0.5px' }}>PDF Drafts</h4>
                {drafts.length === 0 ? (
                  <p style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>No saved drafts yet. Compile your document to create one.</p>
                ) : (
                  drafts.map(draft => (
                    <div 
                      key={draft.id} 
                      onClick={() => {
                        setActivePreview({ type: 'pdf', path: draft.compiled_pdf_path });
                        if (draft.latex_content) {
                          setLatexContent(draft.latex_content);
                        }
                      }}
                      style={{ 
                        cursor: 'pointer', marginBottom: '0.75rem', background: 'var(--surface-card)', 
                        padding: '0.75rem', borderRadius: 'var(--radius-sm)', border: '1px solid var(--surface-border)',
                        display: 'flex', justifyContent: 'space-between', alignItems: 'center', transition: 'border-color 0.2s'
                      }}
                      onMouseEnter={e => e.currentTarget.style.borderColor = 'var(--color-primary-500)'} 
                      onMouseLeave={e => e.currentTarget.style.borderColor = 'var(--surface-border)'}
                    >
                      <div>
                        <div style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-primary)', marginBottom: '0.2rem' }}>
                          Draft
                        </div>
                        <div style={{ fontSize: '0.65rem', color: 'var(--text-muted)' }}>
                          {new Date(draft.created_at).toLocaleString()}
                        </div>
                      </div>
                      <button 
                        onClick={(e) => handleDeleteDraft(draft.id, e)}
                        className="btn btn-icon" 
                        style={{ color: 'var(--color-error)', padding: '0.3rem', fontSize: '1rem', background: 'transparent', border: 'none' }}
                        title="Delete draft"
                      >
                        ✕
                      </button>
                    </div>
                  ))
                )}
              </div>
            ) : (
              <div style={{ flex: 1, overflowY: 'auto', padding: '1rem' }}>
                {!projectData && <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>Loading sources...</div>}
                
                {projectData && (
                  <>
                    <div style={{ marginBottom: '1.5rem' }}>
                      <h4 style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', marginBottom: '0.75rem', textTransform: 'uppercase', letterSpacing: '0.5px' }}>Extracted Text / OCR</h4>
                      {projectData.documents?.length === 0 ? <p style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>No text documents uploaded.</p> : null}
                      {projectData.documents?.map(doc => (
                        <div key={doc.id} onClick={() => setActivePreview({ type: 'document', title: doc.file_name, content: doc.content_text })} style={{ cursor: 'pointer', marginBottom: '1rem', background: 'var(--surface-card)', padding: '0.75rem', borderRadius: 'var(--radius-sm)', border: '1px solid var(--surface-border)', transition: 'border-color 0.2s' }} onMouseEnter={e => e.currentTarget.style.borderColor = 'var(--color-primary-500)'} onMouseLeave={e => e.currentTarget.style.borderColor = 'var(--surface-border)'}>
                          <div style={{ fontSize: '0.8rem', fontWeight: 600, marginBottom: '0.25rem', wordBreak: 'break-all', color: 'var(--color-primary-400)' }}>{doc.file_name}</div>
                          <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', marginBottom: '0.5rem' }}>{doc.is_scanned ? 'Scanned PDF (OCR)' : 'Text Extracted'}</div>
                          <pre style={{ 
                            fontSize: '0.7rem', 
                            whiteSpace: 'pre-wrap', 
                            maxHeight: 150, 
                            overflowY: 'auto', 
                            background: 'var(--surface-bg)', 
                            padding: '0.5rem',
                            borderRadius: 'var(--radius-sm)',
                            fontFamily: "'JetBrains Mono', monospace",
                            color: 'var(--text-secondary)'
                          }}>
                            {doc.content_text ? doc.content_text.substring(0, 500) + (doc.content_text.length > 500 ? '...' : '') : 'No text extracted.'}
                          </pre>
                        </div>
                      ))}
                    </div>

                    <div>
                      <h4 style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', marginBottom: '0.75rem', textTransform: 'uppercase', letterSpacing: '0.5px' }}>Image Extractions</h4>
                      {projectData.images?.length === 0 ? <p style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>No images uploaded.</p> : null}
                      {projectData.images?.map(img => (
                        <div key={img.id} style={{ marginBottom: '0.75rem', background: 'var(--surface-card)', padding: '0.75rem', borderRadius: 'var(--radius-sm)', border: '1px solid var(--surface-border)' }}>
                          <div style={{ fontSize: '0.8rem', fontWeight: 600, wordBreak: 'break-all', color: 'var(--color-accent-400)', marginBottom: '0.25rem' }}>{img.file_name}</div>
                          <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Image File • Will be embedded in PDF</div>
                        </div>
                      ))}
                    </div>
                  </>
                )}
              </div>
            )}
          </div>
        )}

        {/* Main Editor Area with 3 Sections */}
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden', position: 'relative' }}>
          <PanelGroup direction="vertical">
            <Panel defaultSize={showLog ? 70 : 100} minSize={30}>
              <PanelGroup direction="horizontal">
                
                {/* Left: Editor */}
                <Panel defaultSize={pdfPath ? 50 : 100} minSize={20}>
                  <div style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column', borderRight: pdfPath ? '1px solid var(--surface-border)' : 'none' }}>
                    <div style={{ padding: '0.5rem 1rem', background: 'var(--surface-card)', borderBottom: '1px solid var(--surface-border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--text-primary)' }}>
                        <CodeIcon sx={{ fontSize: 16, verticalAlign: 'middle', marginRight: '6px' }} />
                        LaTeX Source
                      </span>
                      {diffMode && (
                        <div style={{ display: 'flex', gap: '0.5rem' }}>
                          <button onClick={() => { setLatexContent(proposedContent); setDiffMode(false); setProposedContent(''); setSaved(false); }} className="btn btn-primary" style={{ padding: '0.2rem 0.5rem', fontSize: '0.75rem' }}>Accept</button>
                          <button onClick={() => { setDiffMode(false); setProposedContent(''); }} className="btn btn-secondary" style={{ padding: '0.2rem 0.5rem', fontSize: '0.75rem' }}>Reject</button>
                        </div>
                      )}
                    </div>
                    <div style={{ flex: 1, overflow: 'hidden' }}>
                      {diffMode ? (
                        <DiffEditor height="100%" language="latex" theme={theme === 'dark' ? 'vs-dark' : 'light'} original={latexContent} modified={proposedContent} options={{ fontSize: 14, fontFamily: "'JetBrains Mono', 'Fira Code', monospace", minimap: { enabled: false }, wordWrap: 'on', renderSideBySide: false, readOnly: true }} />
                      ) : (
                        <Editor height="100%" language="latex" theme={theme === 'dark' ? 'vs-dark' : 'light'} value={latexContent} onChange={handleEditorChange} onMount={(editor) => { editorRef.current = editor; editor.onDidChangeCursorSelection((e) => { const selection = editor.getModel().getValueInRange(e.selection); setEditorSelectedText(selection || ''); }); }} options={{ fontSize: 14, fontFamily: "'JetBrains Mono', 'Fira Code', monospace", minimap: { enabled: true }, wordWrap: 'on', lineNumbers: 'on', smoothScrolling: true, padding: { top: 16 } }} />
                      )}
                    </div>
                  </div>
                </Panel>
                
                {activePreview && (
                  <>
                    <PanelResizeHandle style={{ width: '4px', background: 'var(--surface-border)', cursor: 'col-resize', transition: 'background 0.2s' }} />
                    
                    {/* Right: Preview Pane */}
                    <Panel defaultSize={50} minSize={20}>
                      <div style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column', background: activePreview.type === 'pdf' ? '#525659' : 'var(--surface-bg)' }}>
                        <div style={{ padding: '0.5rem 1rem', background: 'var(--surface-card)', borderBottom: '1px solid var(--surface-border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                          <span style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--text-primary)' }}>
                            <CheckIcon sx={{ fontSize: 16, verticalAlign: 'middle', marginRight: '6px' }} />
                            {activePreview.type === 'pdf' ? 'PDF Preview' : 'Document Preview'}
                          </span>
                          <div style={{ display: 'flex', gap: '0.5rem' }}>
                            {activePreview.type !== 'pdf' && pdfPath && (
                              <button onClick={() => setActivePreview({ type: 'pdf', path: pdfPath })} className="btn btn-primary" style={{ padding: '0.15rem 0.5rem', fontSize: '0.75rem' }}>
                                Back to PDF
                              </button>
                            )}
                            <button onClick={() => setActivePreview(null)} className="btn btn-icon btn-secondary" style={{ fontSize: '0.75rem' }} title="Close preview">
                              ✕
                            </button>
                          </div>
                        </div>
                        <div style={{ flex: 1, overflow: 'hidden' }}>
                          {activePreview.type === 'pdf' ? (
                            <iframe key={pdfKey} src={`/api/v1/latex/pdf?path=${encodeURIComponent(activePreview.path)}`} style={{ width: '100%', height: '100%', border: 'none' }} title="PDF Preview" />
                          ) : (
                            <div style={{ width: '100%', height: '100%', padding: '1.5rem', overflowY: 'auto' }}>
                              <h2 style={{ color: 'var(--text-primary)', marginBottom: '1rem', wordBreak: 'break-all' }}>{activePreview.title}</h2>
                              <pre style={{ 
                                whiteSpace: 'pre-wrap', 
                                wordBreak: 'break-word', 
                                fontFamily: "'Inter', sans-serif", 
                                fontSize: '0.9rem', 
                                color: 'var(--text-secondary)',
                                lineHeight: 1.6
                              }}>
                                {activePreview.content || 'No text content available.'}
                              </pre>
                            </div>
                          )}
                        </div>
                      </div>
                    </Panel>
                  </>
                )}
              </PanelGroup>
            </Panel>
            
            {showLog && (
              <>
                <PanelResizeHandle style={{ height: '4px', background: 'var(--color-primary-500)', cursor: 'row-resize', transition: 'background 0.2s' }} />
                <Panel defaultSize={30} minSize={10} collapsible={true}>
                  <div style={{ width: '100%', height: '100%', background: '#1e1e1e', color: '#d4d4d4', display: 'flex', flexDirection: 'column' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '0.5rem 1rem', background: '#252526', borderBottom: '1px solid #3c3c3c' }}>
                      <span style={{ fontSize: '0.75rem', textTransform: 'uppercase', letterSpacing: '0.1em', fontWeight: 600 }}>Terminal - Compiler Log</span>
                      <button onClick={() => setShowLog(false)} style={{ background: 'none', border: 'none', color: '#ccc', cursor: 'pointer', fontSize: '0.8rem' }}>✕</button>
                    </div>
                    <pre style={{ flex: 1, padding: '1rem', overflowY: 'auto', fontSize: '0.8rem', fontFamily: "'JetBrains Mono', monospace", margin: 0, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
                      {compileLog || 'Waiting for compilation...'}
                    </pre>
                  </div>
                </Panel>
              </>
            )}
          </PanelGroup>
        </div>

        {/* AI Chat Panel */}

        {showChat && (
          <AIChatPanel
            projectId={projectId}
            latexSource={latexContent}
            selectedText={editorSelectedText}
            activeSection={null}
            selectedModel={selectedModel}
            onApplyEdit={(content) => {
              if (editorRef.current) {
                const editor = editorRef.current;
                const selection = editor.getSelection();
                const model = editor.getModel();
                let newFullContent = '';

                if (typeof content === 'object') {
                  // It's a JSON patch!
                  const oldText = content.old;
                  const newText = content.new;
                  const fullText = model.getValue();
                  
                  if (oldText && fullText.includes(oldText)) {
                      newFullContent = fullText.replace(oldText, newText);
                  } else {
                      // Fallback: If 'old' wasn't found or 'old' was not provided, just append to cursor
                      const position = editor.getPosition();
                      const before = model.getValueInRange({ startLineNumber: 1, startColumn: 1, endLineNumber: position.lineNumber, endColumn: position.column });
                      const after = model.getValueInRange({ startLineNumber: position.lineNumber, startColumn: position.column, endLineNumber: model.getLineCount(), endColumn: model.getLineMaxColumn(model.getLineCount()) });
                      newFullContent = before + `\n% AI Inserted:\n${newText}\n` + after;
                      alert("Warning: AI's 'old' text was not found exactly in the editor. The new text was inserted at your cursor position instead. Please review the diff.");
                  }
                } else {
                  // Fallback for simple string output
                  if (selection && !selection.isEmpty()) {
                    const before = model.getValueInRange({ startLineNumber: 1, startColumn: 1, endLineNumber: selection.startLineNumber, endColumn: selection.startColumn });
                    const after = model.getValueInRange({ startLineNumber: selection.endLineNumber, startColumn: selection.endColumn, endLineNumber: model.getLineCount(), endColumn: model.getLineMaxColumn(model.getLineCount()) });
                    newFullContent = before + content + after;
                  } else {
                    const position = editor.getPosition();
                    const before = model.getValueInRange({ startLineNumber: 1, startColumn: 1, endLineNumber: position.lineNumber, endColumn: position.column });
                    const after = model.getValueInRange({ startLineNumber: position.lineNumber, startColumn: position.column, endLineNumber: model.getLineCount(), endColumn: model.getLineMaxColumn(model.getLineCount()) });
                    newFullContent = before + content + after;
                  }
                }
                
                setProposedContent(newFullContent);
                setDiffMode(true);
              }
            }}
            onClose={() => setShowChat(false)}
          />
        )}
      </div>
    </ErrorBoundary>
    </div>
  );
}
