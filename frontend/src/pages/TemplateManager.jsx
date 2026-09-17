import { useState, useEffect, useCallback } from 'react';
import { templatesAPI } from '../api/client';

// MUI Icons
import CloudUploadIcon from '@mui/icons-material/CloudUpload';
import DescriptionIcon from '@mui/icons-material/Description';
import DeleteIcon from '@mui/icons-material/Delete';
import EditIcon from '@mui/icons-material/Edit';
import CheckCircleIcon from '@mui/icons-material/CheckCircle';
import ErrorIcon from '@mui/icons-material/Error';
import AccountTreeIcon from '@mui/icons-material/AccountTree';
import CloseIcon from '@mui/icons-material/Close';
import FolderZipIcon from '@mui/icons-material/FolderZip';
import SchemaIcon from '@mui/icons-material/Schema';
import InventoryIcon from '@mui/icons-material/Inventory';
import SearchIcon from '@mui/icons-material/Search';
import FilterListIcon from '@mui/icons-material/FilterList';
import InsertDriveFileIcon from '@mui/icons-material/InsertDriveFile';

// ─── Workflow Steps ────────────────────────────────────────────
const STEPS = [
  { label: 'Upload', icon: <CloudUploadIcon fontSize="small" /> },
  { label: 'Extract', icon: <FolderZipIcon fontSize="small" /> },
  { label: 'Analyze', icon: <SchemaIcon fontSize="small" /> },
  { label: 'Knowledge Graph', icon: <AccountTreeIcon fontSize="small" /> },
  { label: 'Stored', icon: <InventoryIcon fontSize="small" /> },
];

export default function TemplateManager() {
  // ─── State ─────────────────────────────────────────────
  const [templates, setTemplates] = useState([]);
  const [loading, setLoading] = useState(true);

  // Upload state
  const [dragActive, setDragActive] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [currentStep, setCurrentStep] = useState(-1); // -1 = idle
  const [uploadError, setUploadError] = useState('');
  const [uploadResult, setUploadResult] = useState(null);
  const [customName, setCustomName] = useState('');

  // Library state
  const [searchQuery, setSearchQuery] = useState('');
  const [filterType, setFilterType] = useState('all'); // all, builtin, custom
  const [selectedTemplate, setSelectedTemplate] = useState(null);
  const [showKnowledgeGraph, setShowKnowledgeGraph] = useState(false);
  const [renameId, setRenameId] = useState(null);
  const [renameValue, setRenameValue] = useState('');

  // ─── Load templates ────────────────────────────────────
  const fetchTemplates = useCallback(async () => {
    try {
      setLoading(true);
      const res = await templatesAPI.list();
      setTemplates(res.data);
    } catch (err) {
      console.error('Failed to load templates', err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchTemplates();
  }, [fetchTemplates]);

  // ─── Upload handler ────────────────────────────────────
  const handleUpload = async (file) => {
    if (!file) return;
    const ext = file.name.split('.').pop().toLowerCase();
    if (!['zip', 'tex', 'cls', 'sty', 'bst', 'bib'].includes(ext)) {
      setUploadError('Unsupported file type. Please upload .zip, .tex, .cls, .sty, .bst, or .bib files.');
      return;
    }

    setUploading(true);
    setUploadError('');
    setUploadResult(null);
    setCurrentStep(0); // Upload

    try {
      // Simulate step progression
      const stepDelay = (ms) => new Promise((r) => setTimeout(r, ms));

      setCurrentStep(1); // Extract
      await stepDelay(400);

      setCurrentStep(2); // Analyze

      const res = await templatesAPI.upload(file, customName || null, (evt) => {
        const pct = Math.round((evt.loaded * 100) / evt.total);
        setUploadProgress(pct);
      });

      setCurrentStep(3); // Knowledge Graph
      await stepDelay(600);

      setCurrentStep(4); // Stored
      setUploadResult(res.data);
      setCustomName('');
      await fetchTemplates();
    } catch (err) {
      setUploadError(err.response?.data?.detail || 'Upload failed. Please try again.');
      setCurrentStep(-1);
    } finally {
      setUploading(false);
      setUploadProgress(0);
    }
  };

  // ─── Drag & drop ───────────────────────────────────────
  const onDragOver = (e) => { e.preventDefault(); setDragActive(true); };
  const onDragLeave = () => setDragActive(false);
  const onDrop = (e) => {
    e.preventDefault();
    setDragActive(false);
    const file = e.dataTransfer.files[0];
    if (file) handleUpload(file);
  };
  const onFileSelect = (e) => {
    const file = e.target.files[0];
    if (file) handleUpload(file);
  };

  // ─── Delete template ──────────────────────────────────
  const handleDelete = async (id) => {
    if (!window.confirm('Are you sure you want to delete this template?')) return;
    try {
      await templatesAPI.delete(id);
      setTemplates((prev) => prev.filter((t) => t.id !== id));
      if (selectedTemplate?.id === id) {
        setSelectedTemplate(null);
        setShowKnowledgeGraph(false);
      }
    } catch (err) {
      alert(err.response?.data?.detail || 'Failed to delete template.');
    }
  };

  // ─── Rename template ──────────────────────────────────
  const handleRename = async (id) => {
    if (!renameValue.trim()) return;
    try {
      const res = await templatesAPI.rename(id, renameValue.trim());
      setTemplates((prev) => prev.map((t) => (t.id === id ? { ...t, name: res.data.name } : t)));
      setRenameId(null);
      setRenameValue('');
    } catch (err) {
      alert(err.response?.data?.detail || 'Failed to rename template.');
    }
  };

  // ─── Filtering ─────────────────────────────────────────
  const filtered = templates.filter((t) => {
    const matchesSearch =
      t.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      (t.publisher || '').toLowerCase().includes(searchQuery.toLowerCase()) ||
      t.documentclass.toLowerCase().includes(searchQuery.toLowerCase());
    const matchesFilter =
      filterType === 'all' ||
      (filterType === 'builtin' && t.is_builtin) ||
      (filterType === 'custom' && !t.is_builtin);
    return matchesSearch && matchesFilter;
  });

  // ─── Render ────────────────────────────────────────────
  return (
    <div className="page-container" style={{ maxWidth: 1400 }}>
      {/* Page Header */}
      <div style={{ marginBottom: '2rem' }}>
        <h1 style={{ marginBottom: '0.5rem', color: 'var(--text-primary)' }}>
          Template Manager
        </h1>
        <p style={{ color: 'var(--text-secondary)', fontSize: '1rem', maxWidth: 700 }}>
          Manage, analyze, and reuse custom LaTeX journal and conference templates.
          Upload complete template packages and the system automatically builds a structured Knowledge Graph.
        </p>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '2rem', alignItems: 'start' }}>
        {/* ══════════════ LEFT: Upload Area ══════════════ */}
        <div>
          {/* Upload Card */}
          <div
            className="card"
            style={{ padding: '2rem', marginBottom: '1.5rem' }}
          >
            <h3 style={{ marginBottom: '1rem', display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--text-primary)' }}>
              <CloudUploadIcon style={{ color: 'var(--color-primary-500)' }} />
              Upload Template
            </h3>

            {/* Custom Name Input */}
            <div style={{ marginBottom: '1rem' }}>
              <label style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--text-primary)', display: 'block', marginBottom: '0.4rem' }}>
                Template Name (optional)
              </label>
              <input
                type="text"
                value={customName}
                onChange={(e) => setCustomName(e.target.value)}
                placeholder="e.g. IEEE Conference 2025"
                disabled={uploading}
                style={{
                  width: '100%',
                  padding: '0.7rem 1rem',
                  border: '1px solid var(--surface-border)',
                  borderRadius: 'var(--radius-md)',
                  background: 'var(--surface-bg)',
                  color: 'var(--text-primary)',
                  fontSize: '0.9rem',
                }}
              />
            </div>

            {/* Drop Zone */}
            <div
              className={`dropzone ${dragActive ? 'dropzone-active' : ''}`}
              onDragOver={onDragOver}
              onDragLeave={onDragLeave}
              onDrop={onDrop}
              onClick={() => !uploading && document.getElementById('template-file-input').click()}
              style={{
                padding: '2.5rem 2rem',
                cursor: uploading ? 'not-allowed' : 'pointer',
                opacity: uploading ? 0.6 : 1,
              }}
            >
              <input
                id="template-file-input"
                type="file"
                accept=".zip,.tex,.cls,.sty,.bst,.bib"
                onChange={onFileSelect}
                style={{ display: 'none' }}
                disabled={uploading}
              />
              <CloudUploadIcon style={{ fontSize: 48, color: 'var(--color-primary-400)', marginBottom: '0.75rem' }} />
              <div style={{ fontWeight: 600, fontSize: '1rem', color: 'var(--text-primary)', marginBottom: '0.25rem' }}>
                Drag & Drop your template here
              </div>
              <div style={{ color: 'var(--text-muted)', fontSize: '0.85rem' }}>
                Supports .zip, .tex, .cls, .sty, .bst, .bib
              </div>
            </div>

            {/* Error */}
            {uploadError && (
              <div style={{
                marginTop: '1rem',
                padding: '0.75rem 1rem',
                background: 'rgba(239, 68, 68, 0.08)',
                border: '1px solid rgba(239, 68, 68, 0.25)',
                borderRadius: 'var(--radius-md)',
                color: 'var(--color-error)',
                fontSize: '0.85rem',
                display: 'flex',
                alignItems: 'center',
                gap: '0.5rem',
              }}>
                <ErrorIcon fontSize="small" />
                {uploadError}
              </div>
            )}
          </div>

          {/* ── Processing Stepper ── */}
          {currentStep >= 0 && (
            <div className="card animate-fadeIn" style={{ padding: '1.5rem' }}>
              <h4 style={{ marginBottom: '1.25rem', color: 'var(--text-primary)' }}>
                Processing Template
              </h4>
              <div style={{ display: 'flex', gap: '0.25rem', alignItems: 'center' }}>
                {STEPS.map((step, i) => {
                  const isActive = i === currentStep;
                  const isDone = i < currentStep;
                  return (
                    <div key={i} style={{ display: 'flex', alignItems: 'center', flex: 1 }}>
                      <div style={{
                        display: 'flex',
                        flexDirection: 'column',
                        alignItems: 'center',
                        flex: 1,
                      }}>
                        <div style={{
                          width: 36,
                          height: 36,
                          borderRadius: '50%',
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          background: isDone
                            ? 'var(--color-success)'
                            : isActive
                              ? 'var(--color-primary-500)'
                              : 'var(--surface-border)',
                          color: isDone || isActive ? 'white' : 'var(--text-muted)',
                          transition: 'all 0.3s ease',
                          boxShadow: isActive ? '0 0 12px rgba(13,94,168,0.3)' : 'none',
                        }}>
                          {isDone ? <CheckCircleIcon fontSize="small" /> : step.icon}
                        </div>
                        <span style={{
                          fontSize: '0.7rem',
                          marginTop: '0.35rem',
                          fontWeight: isActive ? 700 : 400,
                          color: isDone ? 'var(--color-success)' : isActive ? 'var(--color-primary-500)' : 'var(--text-muted)',
                        }}>
                          {step.label}
                        </span>
                      </div>
                      {i < STEPS.length - 1 && (
                        <div style={{
                          height: 2,
                          flex: 1,
                          background: isDone ? 'var(--color-success)' : 'var(--surface-border)',
                          transition: 'background 0.3s ease',
                          margin: '0 0.25rem',
                          marginBottom: '1.25rem',
                        }} />
                      )}
                    </div>
                  );
                })}
              </div>

              {/* Upload Result Preview */}
              {uploadResult && (
                <div style={{
                  marginTop: '1.25rem',
                  padding: '1rem',
                  background: 'rgba(16, 185, 129, 0.06)',
                  border: '1px solid rgba(16, 185, 129, 0.2)',
                  borderRadius: 'var(--radius-md)',
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.75rem' }}>
                    <CheckCircleIcon style={{ color: 'var(--color-success)' }} fontSize="small" />
                    <span style={{ fontWeight: 700, color: 'var(--color-success)', fontSize: '0.9rem' }}>
                      Template analyzed and stored successfully!
                    </span>
                  </div>
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.4rem', fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                    <div><strong>Name:</strong> {uploadResult.name}</div>
                    <div><strong>Document Class:</strong> {uploadResult.documentclass}</div>
                    <div><strong>Publisher:</strong> {uploadResult.publisher || 'Custom'}</div>
                    <div><strong>Packages:</strong> {uploadResult.packages?.length || 0}</div>
                  </div>
                  {uploadResult.knowledge_graph?.readiness && (() => {
                    const r = uploadResult.knowledge_graph.readiness;
                    const smoke = r.smoke_test || {};
                    const ok = r.ready && smoke.passed !== false;
                    const line = (color, label, text, key) => (
                      <div key={key} style={{ color, fontSize: '0.75rem', marginTop: '0.2rem' }}>
                        <strong>{label}</strong> {text}
                      </div>
                    );
                    return (
                      <div style={{
                        marginTop: '0.75rem', padding: '0.6rem 0.75rem', borderRadius: 'var(--radius-md)',
                        background: 'var(--surface-bg)',
                        borderLeft: `3px solid ${ok ? 'var(--success, #2e7d32)' : 'var(--danger, #c62828)'}`,
                      }}>
                        <div style={{ fontWeight: 600, fontSize: '0.8rem', marginBottom: '0.3rem' }}>
                          {ok ? 'Template ready to use' : 'Template needs attention'}
                          {smoke.passed === true && ' — test compile passed'}
                          {smoke.passed === false && ' — test compile failed'}
                        </div>
                        {(r.repairs_applied || []).map((x, i) => line('var(--text-secondary)', 'Repaired:', x, `rep${i}`))}
                        {(r.errors || []).map((x, i) => line('var(--danger, #c62828)', 'Error:', x, `err${i}`))}
                        {(smoke.errors || []).slice(0, 3).map((x, i) => line('var(--danger, #c62828)', 'Compile:', x, `sm${i}`))}
                        {(r.warnings || []).map((x, i) => line('var(--warning, #ef6c00)', 'Warning:', x, `warn${i}`))}
                        {(r.notes || []).map((x, i) => line('var(--text-muted)', '', x, `note${i}`))}
                      </div>
                    );
                  })()}
                  <button
                    onClick={() => {
                      setSelectedTemplate(uploadResult);
                      setShowKnowledgeGraph(true);
                      setCurrentStep(-1);
                      setUploadResult(null);
                    }}
                    className="btn btn-primary"
                    style={{ marginTop: '0.75rem', fontSize: '0.8rem', padding: '0.5rem 1rem' }}
                  >
                    <AccountTreeIcon fontSize="small" />
                    View Knowledge Graph
                  </button>
                </div>
              )}
            </div>
          )}

          {/* ── Workflow Diagram ── */}
          {currentStep < 0 && !uploadResult && (
            <div className="card" style={{ padding: '1.5rem' }}>
              <h4 style={{ marginBottom: '1rem', display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--text-primary)' }}>
                <AccountTreeIcon style={{ color: 'var(--color-primary-500)' }} fontSize="small" />
                Processing Workflow
              </h4>
              <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', lineHeight: 1.8 }}>
                {[
                  'Upload Template (.zip / .tex / .cls / .sty)',
                  'Extract Template Package',
                  'Identify Main .tex File',
                  'Resolve \\input{} and \\include{} Dependencies',
                  'Analyze Document Structure',
                  'Generate Template Knowledge Graph',
                  'Validate Template Integrity',
                  'Store in Personal Template Library',
                ].map((step, i) => (
                  <div key={i} style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
                    <div style={{
                      width: 20, height: 20, borderRadius: '50%',
                      background: 'var(--color-primary-50)',
                      color: 'var(--color-primary-500)',
                      display: 'flex', alignItems: 'center', justifyContent: 'center',
                      fontSize: '0.65rem', fontWeight: 700, flexShrink: 0,
                    }}>{i + 1}</div>
                    <span>{step}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* ══════════════ RIGHT: Template Library ══════════════ */}
        <div>
          <div className="card" style={{ padding: '1.5rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '1rem', flexWrap: 'wrap', gap: '0.75rem' }}>
              <h3 style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--text-primary)', margin: 0 }}>
                <DescriptionIcon style={{ color: 'var(--color-primary-500)' }} />
                Template Library
                <span style={{
                  fontSize: '0.75rem',
                  background: 'var(--color-primary-50)',
                  color: 'var(--color-primary-500)',
                  padding: '0.2rem 0.6rem',
                  borderRadius: '9999px',
                  fontWeight: 600,
                }}>
                  {filtered.length}
                </span>
              </h3>
              {/* Filter Buttons */}
              <div style={{ display: 'flex', gap: '0.4rem' }}>
                {[
                  { value: 'all', label: 'All' },
                  { value: 'builtin', label: 'Built-in' },
                  { value: 'custom', label: 'Custom' },
                ].map((f) => (
                  <button
                    key={f.value}
                    onClick={() => setFilterType(f.value)}
                    style={{
                      padding: '0.35rem 0.8rem',
                      fontSize: '0.75rem',
                      fontWeight: 600,
                      borderRadius: '9999px',
                      border: '1px solid',
                      cursor: 'pointer',
                      transition: 'all 0.15s ease',
                      borderColor: filterType === f.value ? 'var(--color-primary-500)' : 'var(--surface-border)',
                      background: filterType === f.value ? 'var(--color-primary-500)' : 'var(--surface-card)',
                      color: filterType === f.value ? 'white' : 'var(--text-secondary)',
                    }}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Search */}
            <div style={{ position: 'relative', marginBottom: '1rem' }}>
              <SearchIcon style={{
                position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)',
                fontSize: 18, color: 'var(--text-muted)',
              }} />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search templates by name, publisher, or class..."
                style={{
                  width: '100%',
                  padding: '0.65rem 1rem 0.65rem 2.5rem',
                  border: '1px solid var(--surface-border)',
                  borderRadius: 'var(--radius-md)',
                  background: 'var(--surface-bg)',
                  color: 'var(--text-primary)',
                  fontSize: '0.85rem',
                }}
              />
            </div>

            {/* Template List */}
            <div style={{ maxHeight: 520, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
              {loading ? (
                <div style={{ textAlign: 'center', padding: '3rem', color: 'var(--text-muted)' }}>
                  Loading templates...
                </div>
              ) : filtered.length === 0 ? (
                <div style={{ textAlign: 'center', padding: '3rem', color: 'var(--text-muted)' }}>
                  No templates found.
                </div>
              ) : (
                filtered.map((t) => (
                  <div
                    key={t.id}
                    style={{
                      padding: '1rem',
                      borderRadius: 'var(--radius-md)',
                      border: `1px solid ${selectedTemplate?.id === t.id ? 'var(--color-primary-400)' : 'var(--surface-border)'}`,
                      background: selectedTemplate?.id === t.id ? 'var(--color-primary-50)' : 'var(--surface-card)',
                      cursor: 'pointer',
                      transition: 'all 0.15s ease',
                    }}
                    onClick={() => setSelectedTemplate(t)}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', flex: 1, minWidth: 0 }}>
                        <InsertDriveFileIcon style={{
                          fontSize: 20,
                          color: t.is_builtin ? 'var(--color-primary-500)' : 'var(--color-accent-500)',
                          flexShrink: 0,
                        }} />
                        <div style={{ flex: 1, minWidth: 0 }}>
                          {renameId === t.id ? (
                            <div style={{ display: 'flex', gap: '0.3rem' }}>
                              <input
                                value={renameValue}
                                onChange={(e) => setRenameValue(e.target.value)}
                                onKeyDown={(e) => { if (e.key === 'Enter') handleRename(t.id); if (e.key === 'Escape') setRenameId(null); }}
                                onClick={(e) => e.stopPropagation()}
                                autoFocus
                                style={{
                                  flex: 1,
                                  padding: '0.3rem 0.5rem',
                                  border: '1px solid var(--color-primary-400)',
                                  borderRadius: 'var(--radius-sm)',
                                  fontSize: '0.85rem',
                                  background: 'var(--surface-card)',
                                  color: 'var(--text-primary)',
                                }}
                              />
                              <button
                                onClick={(e) => { e.stopPropagation(); handleRename(t.id); }}
                                style={{
                                  padding: '0.3rem 0.6rem', border: 'none', borderRadius: 'var(--radius-sm)',
                                  background: 'var(--color-primary-500)', color: 'white', cursor: 'pointer', fontSize: '0.75rem',
                                }}
                              >Save</button>
                            </div>
                          ) : (
                            <div style={{ fontWeight: 600, fontSize: '0.9rem', color: 'var(--text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                              {t.name}
                            </div>
                          )}
                          <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', display: 'flex', gap: '0.75rem', marginTop: '0.15rem' }}>
                            <span>{t.documentclass}</span>
                            <span>{t.publisher || t.journal_type}</span>
                            {t.is_builtin && (
                              <span style={{
                                background: 'rgba(13,94,168,0.1)',
                                color: 'var(--color-primary-500)',
                                padding: '0 0.4rem',
                                borderRadius: '4px',
                                fontWeight: 600,
                              }}>
                                Built-in
                              </span>
                            )}
                          </div>
                        </div>
                      </div>
                      {/* Actions */}
                      {!t.is_builtin && (
                        <div style={{ display: 'flex', gap: '0.25rem', flexShrink: 0 }}>
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              setRenameId(t.id);
                              setRenameValue(t.name);
                            }}
                            title="Rename"
                            style={{
                              padding: '0.35rem', border: 'none', borderRadius: 'var(--radius-sm)',
                              background: 'transparent', cursor: 'pointer', color: 'var(--text-muted)',
                            }}
                          >
                            <EditIcon style={{ fontSize: 16 }} />
                          </button>
                          <button
                            onClick={(e) => { e.stopPropagation(); handleDelete(t.id); }}
                            title="Delete"
                            style={{
                              padding: '0.35rem', border: 'none', borderRadius: 'var(--radius-sm)',
                              background: 'transparent', cursor: 'pointer', color: 'var(--color-error)',
                            }}
                          >
                            <DeleteIcon style={{ fontSize: 16 }} />
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* ── Knowledge Graph Viewer (when template selected) ── */}
          {selectedTemplate?.knowledge_graph && (
            <button
              className="btn btn-primary"
              onClick={() => setShowKnowledgeGraph(true)}
              style={{ marginTop: '1rem', width: '100%' }}
            >
              <AccountTreeIcon fontSize="small" />
              View Knowledge Graph for "{selectedTemplate.name}"
            </button>
          )}
        </div>
      </div>

      {/* ══════════════ Knowledge Graph Modal ══════════════ */}
      {showKnowledgeGraph && selectedTemplate?.knowledge_graph && (
        <div
          style={{
            position: 'fixed', inset: 0, zIndex: 1000,
            background: 'rgba(0,0,0,0.5)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            padding: '2rem',
          }}
          onClick={() => setShowKnowledgeGraph(false)}
        >
          <div
            className="card animate-fadeIn"
            style={{
              width: '100%', maxWidth: 800, maxHeight: '85vh', overflow: 'auto',
              padding: '2rem', position: 'relative',
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <button
              onClick={() => setShowKnowledgeGraph(false)}
              style={{
                position: 'absolute', top: 16, right: 16,
                border: 'none', background: 'transparent',
                cursor: 'pointer', color: 'var(--text-muted)',
              }}
            >
              <CloseIcon />
            </button>

            <h2 style={{ marginBottom: '0.25rem', color: 'var(--text-primary)', fontSize: '1.5rem' }}>
              Knowledge Graph
            </h2>
            <p style={{ color: 'var(--text-secondary)', marginBottom: '1.5rem', fontSize: '0.9rem' }}>
              {selectedTemplate.name} — {selectedTemplate.documentclass}
            </p>

            {(() => {
              const kg = selectedTemplate.knowledge_graph;
              return (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
                  {/* Overview */}
                  <KGSection title="Overview">
                    <KGGrid>
                      <KGItem label="Document Class" value={kg.document_class} />
                      <KGItem label="Publisher" value={kg.publisher || 'Custom'} />
                      <KGItem label="Bibliography Style" value={kg.bibliography_style || 'N/A'} />
                      <KGItem label="Citation Style" value={kg.citation_style || 'N/A'} />
                    </KGGrid>
                  </KGSection>

                  {/* Features */}
                  {kg.features && (
                    <KGSection title="Detected Features">
                      <KGGrid>
                        {Object.entries(kg.features).map(([key, val]) => (
                          <KGItem key={key} label={key.replace('has_', '').replace('_', ' ')} value={val ? '✅ Yes' : '❌ No'} />
                        ))}
                      </KGGrid>
                    </KGSection>
                  )}

                  {/* Packages */}
                  {kg.packages?.length > 0 && (
                    <KGSection title={`Packages (${kg.packages.length})`}>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem' }}>
                        {kg.packages.map((p) => (
                          <span key={p} style={{
                            padding: '0.2rem 0.6rem',
                            background: 'var(--color-primary-50)',
                            color: 'var(--color-primary-600)',
                            borderRadius: '4px',
                            fontSize: '0.75rem',
                            fontWeight: 500,
                            fontFamily: 'monospace',
                          }}>{p}</span>
                        ))}
                      </div>
                    </KGSection>
                  )}

                  {/* Required Sections */}
                  {kg.required_sections?.length > 0 && (
                    <KGSection title="Required Sections">
                      <ol style={{ paddingLeft: '1.2rem', fontSize: '0.85rem', color: 'var(--text-secondary)', lineHeight: 1.8 }}>
                        {kg.required_sections.map((s, i) => <li key={i}>{s}</li>)}
                      </ol>
                    </KGSection>
                  )}

                  {/* Environments */}
                  {kg.environments?.length > 0 && (
                    <KGSection title={`Environments (${kg.environments.length})`}>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem' }}>
                        {kg.environments.map((e) => (
                          <span key={e} style={{
                            padding: '0.2rem 0.6rem',
                            background: 'rgba(16, 185, 129, 0.08)',
                            color: 'var(--color-success)',
                            borderRadius: '4px',
                            fontSize: '0.75rem',
                            fontFamily: 'monospace',
                          }}>{e}</span>
                        ))}
                      </div>
                    </KGSection>
                  )}

                  {/* Custom Commands */}
                  {kg.custom_commands?.length > 0 && (
                    <KGSection title={`Custom Commands (${kg.custom_commands.length})`}>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem' }}>
                        {kg.custom_commands.map((c) => (
                          <span key={c} style={{
                            padding: '0.2rem 0.6rem',
                            background: 'rgba(245, 158, 11, 0.08)',
                            color: 'var(--color-warning)',
                            borderRadius: '4px',
                            fontSize: '0.75rem',
                            fontFamily: 'monospace',
                          }}>{c}</span>
                        ))}
                      </div>
                    </KGSection>
                  )}

                  {/* File Listing */}
                  {kg.file_listing?.length > 0 && (
                    <KGSection title={`Files (${kg.file_listing.length})`}>
                      <div style={{
                        maxHeight: 180, overflowY: 'auto',
                        background: 'var(--surface-bg)',
                        borderRadius: 'var(--radius-md)',
                        padding: '0.75rem 1rem',
                        fontSize: '0.8rem',
                        fontFamily: 'monospace',
                        color: 'var(--text-secondary)',
                        lineHeight: 1.6,
                      }}>
                        {kg.file_listing.map((f, i) => <div key={i}>{f}</div>)}
                      </div>
                    </KGSection>
                  )}

                  {/* Dependencies */}
                  {kg.input_dependencies?.length > 0 && (
                    <KGSection title="Input Dependencies">
                      <ul style={{ paddingLeft: '1.2rem', fontSize: '0.85rem', color: 'var(--text-secondary)', fontFamily: 'monospace', lineHeight: 1.8 }}>
                        {kg.input_dependencies.map((d, i) => <li key={i}>{d}</li>)}
                      </ul>
                    </KGSection>
                  )}
                </div>
              );
            })()}
          </div>
        </div>
      )}
    </div>
  );
}

// ─── Small helper components for Knowledge Graph display ───

function KGSection({ title, children }) {
  return (
    <div>
      <h4 style={{
        fontSize: '0.9rem', fontWeight: 700, color: 'var(--text-primary)',
        marginBottom: '0.6rem',
        paddingBottom: '0.3rem',
        borderBottom: '1px solid var(--surface-border)',
      }}>{title}</h4>
      {children}
    </div>
  );
}

function KGGrid({ children }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.5rem' }}>
      {children}
    </div>
  );
}

function KGItem({ label, value }) {
  return (
    <div style={{
      padding: '0.5rem 0.75rem',
      background: 'var(--surface-bg)',
      borderRadius: 'var(--radius-md)',
      fontSize: '0.8rem',
    }}>
      <div style={{ color: 'var(--text-muted)', fontSize: '0.7rem', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '0.15rem' }}>{label}</div>
      <div style={{ color: 'var(--text-primary)', fontWeight: 600 }}>{value}</div>
    </div>
  );
}
