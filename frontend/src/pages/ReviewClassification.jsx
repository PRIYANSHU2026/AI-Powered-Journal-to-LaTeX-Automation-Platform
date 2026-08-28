import { useState, useEffect, useRef } from 'react';
import { useSearchParams, useNavigate } from 'react-router-dom';
import { latexAPI, projectsAPI, templatesAPI, uploadAPI } from '../api/client';
import CheckCircleIcon from '@mui/icons-material/CheckCircle';
import EditIcon from '@mui/icons-material/Edit';
import AddIcon from '@mui/icons-material/Add';
import DeleteIcon from '@mui/icons-material/Delete';
import ArrowForwardIcon from '@mui/icons-material/ArrowForward';
import ImageIcon from '@mui/icons-material/Image';
import TextFieldsIcon from '@mui/icons-material/TextFields';
import AutoFixHighIcon from '@mui/icons-material/AutoFixHigh';
import SmartToyIcon from '@mui/icons-material/SmartToy';
import TableChartIcon from '@mui/icons-material/TableChart';
import FormatListBulletedIcon from '@mui/icons-material/FormatListBulleted';
import FunctionsIcon from '@mui/icons-material/Functions';
import AccountTreeIcon from '@mui/icons-material/AccountTree';
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import ExpandLessIcon from '@mui/icons-material/ExpandLess';

const SECTION_TYPES = [
  { value: 'abstract', label: 'Abstract' },
  { value: 'keywords', label: 'Keywords' },
  { value: 'introduction', label: 'Introduction' },
  { value: 'literature_review', label: 'Literature Review' },
  { value: 'methodology', label: 'Methodology' },
  { value: 'experimental_setup', label: 'Experimental Setup' },
  { value: 'results', label: 'Results' },
  { value: 'discussion', label: 'Discussion' },
  { value: 'conclusion', label: 'Conclusion' },
  { value: 'future_work', label: 'Future Work' },
  { value: 'acknowledgments', label: 'Acknowledgments' },
  { value: 'references', label: 'References' },
  { value: 'other', label: 'Other' },
];

const SECTION_COLORS = {
  abstract: '#8b5cf6',
  keywords: '#06b6d4',
  introduction: '#3b82f6',
  literature_review: '#6366f1',
  methodology: '#10b981',
  experimental_setup: '#f59e0b',
  results: '#ef4444',
  discussion: '#ec4899',
  conclusion: '#14b8a6',
  future_work: '#a855f7',
  acknowledgments: '#64748b',
  references: '#78716c',
  other: '#94a3b8',
};

export default function ReviewClassification({ projectIdProp = null, embedded = false, onSave = null, initialTemplate = 'ieee', mode = 'page' }) {
  const [searchParams] = useSearchParams();
  const projectId = projectIdProp || searchParams.get('project');
  const navigate = useNavigate();

  const [loading, setLoading] = useState(true);
  const [classified, setClassified] = useState(null);
  const [images, setImages] = useState([]);
  const [editingIdx, setEditingIdx] = useState(null);
  const [saving, setSaving] = useState(false);
  const [templateType, setTemplateType] = useState(initialTemplate);
  const [ollamaModels, setOllamaModels] = useState(null);
  const [selectedModel, setSelectedModel] = useState('');
  const [enhancingIdx, setEnhancingIdx] = useState(null);
  const [templatesList, setTemplatesList] = useState([]);
  const [docUrl, setDocUrl] = useState(null);
  const [showDocPreview, setShowDocPreview] = useState(false);
  const [documentId, setDocumentId] = useState(null);
  const [reextracting, setReextracting] = useState(false);
  const [showBlueprint, setShowBlueprint] = useState(true);
  const titleRef = useRef(null);
  const authorsRef = useRef(null);



  const detectModels = async () => {
    try {
      const res = await latexAPI.detectModels();
      setOllamaModels(res.data);
      if (res.data.llm_models && res.data.llm_models.length > 0) {
        setSelectedModel(res.data.llm_models[0].name);
      }
    } catch (err) {
      console.error('Model detection failed:', err);
    }
  };

  const runClassification = async () => {
    setLoading(true);
    try {
      const res = await latexAPI.classify(projectId);
      setClassified(res.data.classified);
      setImages(res.data.images || []);
    } catch (err) {
      console.error('Classification failed:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!projectId) return;
    runClassification();
    detectModels();
    
    // Fetch templates for the dropdown
    templatesAPI.list()
      .then(res => {
        setTemplatesList(res.data);
      })
      .catch(err => console.error('Failed to load templates:', err));

    // Fetch project to get document URL
    projectsAPI.get(projectId)
      .then(res => {
        if (res.data.documents && res.data.documents.length > 0) {
          const doc = res.data.documents[0];
          setDocumentId(doc.id);
          if (doc.file_path) {
            setDocUrl(`http://localhost:8000/${doc.file_path.replace('./', '')}`);
          }
        }
      })
      .catch(err => console.error('Failed to load project details:', err));
  }, [projectId]);

  const handleReextract = async () => {
    if (!documentId) return;
    if (!window.confirm('Re-extract from the original PDF? This replaces the current figures, tables, equations and detected sections with a fresh parse.')) return;
    setReextracting(true);
    try {
      await uploadAPI.reextractDocument(documentId, projectId);
      await runClassification();
    } catch (err) {
      console.error('Re-extraction failed:', err);
      alert('Re-extraction failed: ' + (err.response?.data?.detail || err.message));
    } finally {
      setReextracting(false);
    }
  };

  useEffect(() => {
    if (initialTemplate) {
      setTemplateType(initialTemplate);
    }
  }, [initialTemplate]);

  const handleSectionChange = (idx, field, value) => {
    setClassified(prev => {
      const updated = { ...prev };
      updated.sections = [...updated.sections];
      updated.sections[idx] = { ...updated.sections[idx], [field]: value };
      return updated;
    });
  };

  const handleTitleChange = (value) => {
    setClassified(prev => ({ ...prev, title: value }));
  };

  const handleAuthorsChange = (value) => {
    setClassified(prev => ({ ...prev, authors: value }));
  };

  // Grow the Title/Authors boxes to fit their actual content instead of
  // clipping it inside a fixed-height box — a fixed rows={3} textarea cut
  // off the last author on any paper with more than 3 authors. Height is
  // capped so a genuinely huge author list still scrolls instead of taking
  // over the page.
  const autoResize = (el, maxHeight) => {
    if (!el) return;
    el.style.height = 'auto';
    const needed = el.scrollHeight;
    if (needed > maxHeight) {
      el.style.height = `${maxHeight}px`;
      el.style.overflowY = 'auto';
    } else {
      el.style.height = `${needed}px`;
      el.style.overflowY = 'hidden';
    }
  };

  useEffect(() => {
    autoResize(titleRef.current, 150);
  }, [classified?.title]);

  useEffect(() => {
    autoResize(authorsRef.current, 260);
  }, [classified?.authors]);

  const addSection = () => {
    setClassified(prev => ({
      ...prev,
      sections: [...prev.sections, { type: 'other', heading: 'New Section', content: '' }]
    }));
    setEditingIdx(classified.sections.length);
  };

  const removeSection = (idx) => {
    setClassified(prev => ({
      ...prev,
      sections: prev.sections.filter((_, i) => i !== idx)
    }));
    if (editingIdx === idx) setEditingIdx(null);
  };

  const handleAIEnhance = async (idx, enhanceType) => {
    const sec = classified.sections[idx];
    if (!sec.content) return;

    setEnhancingIdx(idx);
    try {
      const res = await latexAPI.aiEnhance({
        project_id: projectId,
        section_type: sec.type,
        content: sec.content,
        enhance_type: enhanceType,
        model_name: selectedModel || undefined,
      });
      if (res.data.enhanced_content) {
        handleSectionChange(idx, 'content', res.data.enhanced_content);
        setEditingIdx(idx); // Open editor to show result
      }
    } catch (err) {
      console.error('AI enhance failed:', err);
      alert('AI enhance failed: ' + (err.response?.data?.detail || err.message));
    } finally {
      setEnhancingIdx(null);
    }
  };

  const handleSaveAndContinue = async () => {
    setSaving(true);
    try {
      await latexAPI.updateClassification({ project_id: projectId, classified });
      if (onSave) {
        onSave(classified, templateType);
      }
      if (!embedded || mode === 'upload') {
        navigate(`/editor?project=${projectId}&template=${templateType}`);
      }
    } catch (err) {
      console.error('Save failed:', err);
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="page-container" style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '60vh' }}>
        <div style={{ textAlign: 'center' }}>
          <div style={{ fontSize: '2rem', marginBottom: '1rem' }}>⚡</div>
          <h2 style={{ marginBottom: '0.5rem' }}>Classifying Sections...</h2>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.875rem' }}>Local regex detection — no AI, instant processing</p>
        </div>
      </div>
    );
  }

  if (!classified) {
    return (
      <div className="page-container">
        <h2>No classification data</h2>
        <p style={{ color: 'var(--text-muted)' }}>Upload a document first, then come back here.</p>
      </div>
    );
  }

  return (
    <div className={embedded ? "" : "page-container"} style={{ 
      maxWidth: embedded ? 'none' : 1000, 
      margin: embedded ? '0' : '0 auto',
      padding: embedded ? '0' : undefined,
      height: embedded ? '100%' : undefined,
      display: embedded ? 'flex' : undefined,
      flexDirection: embedded ? 'column' : undefined,
    }}>
      {/* Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '1.5rem', flexWrap: 'wrap', gap: '1rem', padding: embedded ? '1rem' : undefined }}>
        <div>
          <h1 style={{ marginBottom: '0.25rem' }}>Review Classification</h1>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.875rem' }}>
            {classified.sections.length} sections detected • Edit any section below before generating LaTeX
          </p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center' }}>
          <select
          value={templateType}
          onChange={(e) => {
            setTemplateType(e.target.value);
            if (mode === 'editor' && onSave) {
              onSave(classified, e.target.value); // Trigger template change in editor
            }
          }}
          style={{
            padding: '0.5rem 1rem',
            background: 'var(--surface-bg)',
            border: '1px solid var(--surface-border)',
            borderRadius: 'var(--radius-md)',
            color: 'var(--text-primary)',
            fontSize: '0.8rem',
          }}
        >
          {templatesList.length > 0 ? (
            <>
              <optgroup label="Built-in Templates">
                {templatesList.filter(t => t.is_builtin).map(t => (
                  <option key={t.id || t.name} value={t.journal_type || t.id}>{t.name}</option>
                ))}
              </optgroup>
              {templatesList.filter(t => !t.is_builtin).length > 0 && (
                <optgroup label="Custom Templates">
                  {templatesList.filter(t => !t.is_builtin).map(t => (
                    <option key={t.id} value={t.id}>{t.name}</option>
                  ))}
                </optgroup>
              )}
            </>
          ) : (
            <>
              <option value="ieee">IEEE</option>
              <option value="springer">Springer</option>
              <option value="acm">ACM</option>
              <option value="elsevier">Elsevier</option>
              <option value="nature">Nature</option>
            </>
          )}
        </select>
        
        {docUrl && (
          <button 
            onClick={() => setShowDocPreview(!showDocPreview)}
            className="btn btn-secondary"
            style={{ padding: '0.4rem 0.75rem', marginLeft: '0.5rem', whiteSpace: 'nowrap' }}
          >
            {showDocPreview ? 'Hide Doc Preview' : 'Show Doc Preview'}
          </button>
        )}
        </div>
      </div>

      <div style={{ display: 'flex', gap: '1rem', flex: 1, overflow: 'hidden' }}>
        {showDocPreview && (
          <div style={{ flex: 1, border: '1px solid var(--surface-border)', borderRadius: '8px', overflow: 'hidden', background: '#fff' }}>
            <iframe 
              src={docUrl} 
              style={{ width: '100%', height: '100%', border: 'none' }}
              title="Document Preview"
            />
          </div>
        )}

      {/* Content Area (Scrollable if embedded) */}
      <div style={{ 
        flex: showDocPreview ? 1 : '1 1 auto', 
        overflowY: embedded ? 'auto' : 'visible',
        padding: embedded ? '0 1rem 1rem 1rem' : undefined
      }}>
        {/* Ollama Model Detection Card */}
        <div className="card" style={{
          padding: '1rem', marginBottom: '1.5rem',
          background: ollamaModels?.available 
            ? 'rgba(16, 185, 129, 0.08)' 
            : 'rgba(239, 68, 68, 0.08)',
          border: `1px solid ${ollamaModels?.available ? 'rgba(16, 185, 129, 0.3)' : 'rgba(239, 68, 68, 0.3)'}`,
        }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap' }}>
          <SmartToyIcon style={{ color: ollamaModels?.available ? 'var(--color-success)' : 'var(--color-error)' }} />
          <div style={{ flex: 1 }}>
            <div style={{ fontWeight: 600, fontSize: '0.875rem', marginBottom: '0.25rem' }}>
              Local Ollama {ollamaModels?.available ? '● Connected' : '○ Not Running'}
            </div>
            {ollamaModels?.available ? (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', fontSize: '0.75rem', alignItems: 'center' }}>
                {ollamaModels.llm_models?.length > 0 && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                    <span style={{ padding: '0.2rem 0.5rem', background: 'rgba(59, 130, 246, 0.15)', border: '1px solid rgba(59, 130, 246, 0.3)', borderRadius: 'var(--radius-sm)', color: '#60a5fa' }}>
                      LLM Models:
                    </span>
                    <select
                      value={selectedModel}
                      onChange={(e) => setSelectedModel(e.target.value)}
                      style={{
                        padding: '0.2rem 0.5rem',
                        background: 'var(--surface-bg)',
                        border: '1px solid var(--surface-border)',
                        borderRadius: 'var(--radius-sm)',
                        color: 'var(--text-primary)',
                        fontSize: '0.75rem',
                      }}
                    >
                      {ollamaModels.llm_models.map(m => (
                        <option key={m.name} value={m.name}>{m.name}</option>
                      ))}
                    </select>
                  </div>
                )}
                {ollamaModels.vision_models?.length > 0 && (
                  <span style={{ padding: '0.2rem 0.5rem', background: 'rgba(168, 85, 247, 0.15)', border: '1px solid rgba(168, 85, 247, 0.3)', borderRadius: 'var(--radius-sm)', color: '#c084fc' }}>
                    OCR/Vision: {ollamaModels.vision_models.map(m => m.name).join(', ')}
                  </span>
                )}
              </div>
            ) : (
              <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                Run <code style={{ background: 'var(--surface-bg)', padding: '0.1rem 0.3rem', borderRadius: 3 }}>ollama serve</code> to enable AI-enhanced formatting (tables, lists, rewrites)
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Title & Authors */}
      <div className="card" style={{ padding: '1.25rem', marginBottom: '1rem', borderLeft: '4px solid var(--color-primary-500)' }}>
        <label style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--color-primary-400)', textTransform: 'uppercase', letterSpacing: '0.5px', display: 'block', marginBottom: '0.5rem' }}>
          Paper Title
        </label>
        <textarea
          ref={titleRef}
          value={classified.title}
          onChange={(e) => handleTitleChange(e.target.value)}
          rows={1}
          style={{
            width: '100%',
            padding: '0.625rem 0.75rem',
            background: 'var(--surface-bg)',
            border: '1px solid var(--surface-border)',
            borderRadius: 'var(--radius-sm)',
            color: 'var(--text-primary)',
            fontSize: '1rem',
            fontWeight: 600,
            resize: 'vertical',
            fontFamily: 'inherit',
            lineHeight: 1.4,
          }}
        />
      </div>

      <div className="card" style={{ padding: '1.25rem', marginBottom: '1.5rem', borderLeft: '4px solid var(--color-accent-500)' }}>
        <label style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--color-accent-400)', textTransform: 'uppercase', letterSpacing: '0.5px', display: 'block', marginBottom: '0.5rem' }}>
          Authors
        </label>
        <textarea
          ref={authorsRef}
          value={classified.authors}
          onChange={(e) => handleAuthorsChange(e.target.value)}
          rows={3}
          style={{
            width: '100%',
            padding: '0.625rem 0.75rem',
            background: 'var(--surface-bg)',
            border: '1px solid var(--surface-border)',
            borderRadius: 'var(--radius-sm)',
            color: 'var(--text-primary)',
            fontSize: '0.875rem',
            resize: 'vertical',
            fontFamily: 'inherit',
          }}
        />
      </div>

      {/* Document Blueprint: full hierarchical sequence as extracted from the
          source (numbering-derived level + inherited/original category) —
          the same structural blueprint fed to high-end reasoning models
          (Qwen, DeepSeek, etc.) so they preserve nesting instead of
          flattening it during full-paper generation. */}
      <div style={{ marginBottom: '1.5rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem' }}>
          <h3 style={{ fontSize: '1rem' }}>
            <AccountTreeIcon fontSize="small" style={{ verticalAlign: 'middle', marginRight: '0.5rem' }} />
            Document Blueprint ({classified.sections.length})
          </h3>
          <button
            onClick={() => setShowBlueprint(v => !v)}
            className="btn btn-secondary"
            style={{ fontSize: '0.75rem', display: 'flex', alignItems: 'center', gap: '0.25rem' }}
          >
            {showBlueprint ? <ExpandLessIcon style={{ fontSize: 16 }} /> : <ExpandMoreIcon style={{ fontSize: 16 }} />}
            {showBlueprint ? 'Collapse' : 'Expand'}
          </button>
        </div>
        {showBlueprint && (
          <div className="card" style={{ padding: '1rem' }}>
            <p style={{ fontSize: '0.7rem', color: 'var(--text-muted)', marginBottom: '0.75rem' }}>
              Full structural sequence in reading order — indentation reflects the source document's own heading numbering, never flattened. This is what a high-end reasoning model sees when planning a full-paper draft.
            </p>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.15rem', maxHeight: 360, overflowY: 'auto' }}>
              {classified.sections.map((sec, idx) => {
                const level = sec.level || 1;
                const color = SECTION_COLORS[sec.type] || '#94a3b8';
                const typeLabel = SECTION_TYPES.find(t => t.value === sec.type)?.label || sec.type;
                return (
                  <div
                    key={sec.id || idx}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: '0.5rem',
                      paddingLeft: `${(level - 1) * 1.25}rem`,
                      padding: '0.3rem 0.4rem',
                      borderRadius: 'var(--radius-sm)',
                      fontSize: '0.78rem',
                    }}
                  >
                    <span style={{ width: 6, height: 6, borderRadius: '50%', background: color, flexShrink: 0 }} />
                    {sec.numbering && (
                      <span style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.68rem', color: 'var(--text-muted)', flexShrink: 0 }}>
                        {sec.numbering}
                      </span>
                    )}
                    <span
                      style={{
                        color: 'var(--text-primary)',
                        fontWeight: level === 1 ? 600 : 400,
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {sec.heading || '(untitled)'}
                    </span>
                    <span
                      style={{
                        marginLeft: 'auto',
                        fontSize: '0.62rem',
                        padding: '0.1rem 0.4rem',
                        borderRadius: 999,
                        background: `${color}22`,
                        border: `1px solid ${color}55`,
                        color,
                        whiteSpace: 'nowrap',
                        flexShrink: 0,
                      }}
                    >
                      {typeLabel}
                    </span>
                    {sec.category_source === 'inherited' && (
                      <span title="Category inherited from the nearest classified ancestor section" style={{ fontSize: '0.6rem', color: 'var(--text-muted)', flexShrink: 0 }}>
                        ↳ inherited
                      </span>
                    )}
                    {(sec.category_source === 'uncategorized' || (!sec.category_source && sec.type === 'other')) && (
                      <span title="Could not be classified automatically — review manually" style={{ fontSize: '0.6rem', color: 'var(--color-warning)', flexShrink: 0 }}>
                        ⚠ uncategorized
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>

      {/* Sections */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h3 style={{ fontSize: '1rem' }}>
          <TextFieldsIcon fontSize="small" style={{ verticalAlign: 'middle', marginRight: '0.5rem' }} />
          Detected Sections
        </h3>
        <button onClick={addSection} className="btn btn-secondary" style={{ fontSize: '0.8rem' }}>
          <AddIcon fontSize="small" /> Add Section
        </button>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem', marginBottom: '1.5rem' }}>
        {classified.sections.map((sec, idx) => (
          <div
            key={idx}
            className="card"
            style={{
              padding: '1rem',
              borderLeft: `4px solid ${SECTION_COLORS[sec.type] || '#94a3b8'}`,
              transition: 'all 0.2s',
              opacity: enhancingIdx === idx ? 0.7 : 1,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: editingIdx === idx ? '0.75rem' : 0, flexWrap: 'wrap' }}>
              {/* Section Type Selector */}
              <select
                value={sec.type}
                onChange={(e) => handleSectionChange(idx, 'type', e.target.value)}
                style={{
                  padding: '0.3rem 0.4rem',
                  background: `${SECTION_COLORS[sec.type] || '#94a3b8'}22`,
                  border: `1px solid ${SECTION_COLORS[sec.type] || '#94a3b8'}55`,
                  borderRadius: 'var(--radius-sm)',
                  color: SECTION_COLORS[sec.type] || '#94a3b8',
                  fontSize: '0.7rem',
                  fontWeight: 600,
                  minWidth: 120,
                }}
              >
                {SECTION_TYPES.map(st => (
                  <option key={st.value} value={st.value}>{st.label}</option>
                ))}
              </select>

              {/* Heading */}
              <span style={{ flex: 1, fontSize: '0.85rem', fontWeight: 500, color: 'var(--text-primary)' }}>
                {sec.heading}
              </span>

              {/* Content Length */}
              <span style={{ fontSize: '0.65rem', color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>
                {sec.content?.length || 0} chars
              </span>

              {/* AI Enhance buttons (only if Ollama available) */}
              {ollamaModels?.available && (
                <>
                  <button
                    onClick={() => handleAIEnhance(idx, 'tabular')}
                    disabled={enhancingIdx !== null}
                    className="btn btn-icon btn-secondary"
                    style={{ fontSize: '0.65rem', padding: '0.2rem 0.4rem' }}
                    title="AI: Convert to Table"
                  >
                    <TableChartIcon style={{ fontSize: 16 }} />
                  </button>
                  <button
                    onClick={() => handleAIEnhance(idx, 'itemize')}
                    disabled={enhancingIdx !== null}
                    className="btn btn-icon btn-secondary"
                    style={{ fontSize: '0.65rem', padding: '0.2rem 0.4rem' }}
                    title="AI: Convert to List"
                  >
                    <FormatListBulletedIcon style={{ fontSize: 16 }} />
                  </button>
                  <button
                    onClick={() => handleAIEnhance(idx, 'format')}
                    disabled={enhancingIdx !== null}
                    className="btn btn-icon btn-secondary"
                    style={{ fontSize: '0.65rem', padding: '0.2rem 0.4rem' }}
                    title="AI: Format LaTeX"
                  >
                    <AutoFixHighIcon style={{ fontSize: 16 }} />
                  </button>
                </>
              )}

              {/* Edit Toggle */}
              <button
                onClick={() => setEditingIdx(editingIdx === idx ? null : idx)}
                className="btn btn-icon btn-secondary"
                style={{ fontSize: '0.7rem', padding: '0.2rem 0.4rem' }}
                title="Edit content"
              >
                <EditIcon style={{ fontSize: 16 }} />
              </button>

              {/* Delete */}
              <button
                onClick={() => removeSection(idx)}
                className="btn btn-icon btn-secondary"
                style={{ fontSize: '0.7rem', padding: '0.2rem 0.4rem', color: 'var(--color-error)' }}
                title="Remove section"
              >
                <DeleteIcon style={{ fontSize: 16 }} />
              </button>
            </div>

            {/* Enhancing indicator */}
            {enhancingIdx === idx && (
              <div style={{ padding: '0.5rem', fontSize: '0.75rem', color: 'var(--color-primary-400)', fontWeight: 500 }}>
                ⚡ AI enhancing via Ollama... (processing single section)
              </div>
            )}

            {/* Expanded editor */}
            {editingIdx === idx && (
              <textarea
                value={sec.content}
                onChange={(e) => handleSectionChange(idx, 'content', e.target.value)}
                rows={12}
                style={{
                  width: '100%',
                  padding: '0.75rem',
                  background: 'var(--surface-bg)',
                  border: '1px solid var(--surface-border)',
                  borderRadius: 'var(--radius-sm)',
                  color: 'var(--text-primary)',
                  fontSize: '0.8rem',
                  fontFamily: "'JetBrains Mono', monospace",
                  resize: 'vertical',
                  lineHeight: 1.5,
                }}
              />
            )}

            {/* Collapsed preview */}
            {editingIdx !== idx && enhancingIdx !== idx && sec.content && (
              <div
                style={{
                  marginTop: '0.5rem',
                  fontSize: '0.75rem',
                  color: 'var(--text-muted)',
                  maxHeight: 60,
                  overflow: 'hidden',
                  lineHeight: 1.4,
                }}
              >
                {sec.content.substring(0, 200)}{sec.content.length > 200 ? '...' : ''}
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Tables */}
      {(classified.tables || []).length > 0 && (
        <div style={{ marginBottom: '1.5rem' }}>
          <h3 style={{ fontSize: '1rem', marginBottom: '0.75rem' }}>
            <TableChartIcon fontSize="small" style={{ verticalAlign: 'middle', marginRight: '0.5rem' }} />
            Detected Tables ({classified.tables.length})
          </h3>
          <div className="card" style={{ padding: '1rem' }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
              {classified.tables.map((tbl, idx) => (
                <div key={tbl.id || idx} style={{
                  padding: '0.5rem 0.75rem',
                  background: 'var(--surface-bg)',
                  border: '1px solid var(--surface-border)',
                  borderRadius: 'var(--radius-sm)',
                  fontSize: '0.8rem',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '0.5rem',
                  color: 'var(--color-accent-400)',
                }}>
                  <TableChartIcon fontSize="small" />
                  <span>{tbl.caption || `Table ${idx + 1}`}{tbl.page ? ` (page ${tbl.page})` : ''}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Equations */}
      {(classified.equations || []).length > 0 && (
        <div style={{ marginBottom: '1.5rem' }}>
          <h3 style={{ fontSize: '1rem', marginBottom: '0.75rem' }}>
            <FunctionsIcon fontSize="small" style={{ verticalAlign: 'middle', marginRight: '0.5rem' }} />
            Detected Equations ({classified.equations.length})
          </h3>
          <div className="card" style={{ padding: '1rem' }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
              {classified.equations.map((eq, idx) => {
                const preview = (eq.latex || '').replace(/\s+/g, ' ').trim();
                return (
                  <div key={eq.id || idx} style={{
                    padding: '0.5rem 0.75rem',
                    background: 'var(--surface-bg)',
                    border: '1px solid var(--surface-border)',
                    borderRadius: 'var(--radius-sm)',
                    fontSize: '0.8rem',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '0.5rem',
                    color: 'var(--color-accent-400)',
                  }}>
                    <FunctionsIcon fontSize="small" />
                    <span style={{ fontFamily: 'monospace', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {preview.length > 80 ? preview.slice(0, 80) + '…' : preview || `Equation ${idx + 1}`}
                    </span>
                    {eq.page ? <span style={{ color: 'var(--text-muted)', flexShrink: 0 }}>page {eq.page}</span> : null}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {/* Images */}
      {images.length > 0 && (
        <div style={{ marginBottom: '1.5rem' }}>
          <h3 style={{ fontSize: '1rem', marginBottom: '0.75rem' }}>
            <ImageIcon fontSize="small" style={{ verticalAlign: 'middle', marginRight: '0.5rem' }} />
            Uploaded Images ({images.length})
          </h3>
          <div className="card" style={{ padding: '1rem' }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem' }}>
              {images.map((img, idx) => (
                <div key={idx} style={{
                  padding: '0.5rem 0.75rem',
                  background: 'var(--surface-bg)',
                  border: '1px solid var(--surface-border)',
                  borderRadius: 'var(--radius-sm)',
                  fontSize: '0.8rem',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '0.5rem',
                  color: 'var(--color-accent-400)',
                }}>
                  <ImageIcon fontSize="small" />
                  {img}
                </div>
              ))}
            </div>
            <p style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.75rem' }}>
              These images will be automatically included as \includegraphics in your LaTeX document.
            </p>
          </div>
        </div>
      )}

      </div> {/* End Content Area */}
      </div>

      {/* Confirm Button */}
      <div style={{ 
        position: 'sticky', 
        bottom: 0, 
        padding: embedded ? '1rem' : '1rem 0', 
        background: 'var(--page-bg)',
        borderTop: '1px solid var(--surface-border)',
        display: 'flex',
        gap: '1rem',
        justifyContent: 'flex-end',
      }}>
        {documentId && (
          <button
            onClick={handleReextract}
            disabled={reextracting}
            className="btn btn-secondary"
            style={{ padding: '0.75rem 1.5rem' }}
            title="Re-run extraction on the original PDF — picks up parsing fixes, unlike Re-classify which only re-groups already-cached data"
          >
            {reextracting ? 'Re-extracting...' : 'Re-extract from PDF'}
          </button>
        )}
        <button
          onClick={runClassification}
          className="btn btn-secondary"
          style={{ padding: '0.75rem 1.5rem' }}
        >
          Re-classify
        </button>
        <button
          onClick={handleSaveAndContinue}
          disabled={saving}
          className="btn btn-primary"
          style={{ padding: '0.75rem 2rem', fontSize: '0.9rem' }}
        >
          <CheckCircleIcon fontSize="small" style={{ marginRight: '0.5rem' }} />
          {saving ? 'Saving...' : (mode === 'editor' ? 'Save Classification' : 'Save & Continue to Editor')}
          {mode !== 'editor' && <ArrowForwardIcon fontSize="small" style={{ marginLeft: '0.5rem' }} />}
        </button>
      </div>
    </div>
  );
}
