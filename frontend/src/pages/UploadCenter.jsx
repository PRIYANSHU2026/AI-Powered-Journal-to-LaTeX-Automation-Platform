import { useState, useCallback, useEffect } from 'react';
import { useSearchParams, useNavigate } from 'react-router-dom';
import { useDropzone } from 'react-dropzone';
import { uploadAPI, projectsAPI } from '../api/client';
import CloudUploadIcon from '@mui/icons-material/CloudUpload';
import InsertDriveFileIcon from '@mui/icons-material/InsertDriveFile';
import ImageIcon from '@mui/icons-material/Image';
import DeleteIcon from '@mui/icons-material/Delete';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import CheckCircleIcon from '@mui/icons-material/CheckCircle';
import FolderIcon from '@mui/icons-material/Folder';
import CloseIcon from '@mui/icons-material/Close';
import ArrowBackIcon from '@mui/icons-material/ArrowBack';
import PictureAsPdfIcon from '@mui/icons-material/PictureAsPdf';
import ReviewClassification from './ReviewClassification';

const ACCEPTED_FILES = {
  'application/pdf': ['.pdf'],
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': ['.docx'],
  'text/markdown': ['.md'],
  'text/plain': ['.txt'],
  'image/png': ['.png'],
  'image/jpeg': ['.jpg', '.jpeg'],
  'image/svg+xml': ['.svg'],
};

export default function UploadCenter() {
  const [searchParams] = useSearchParams();
  const projectId = searchParams.get('project');
  const [activeProjectId, setActiveProjectId] = useState(projectId);
  const [selectedProjectData, setSelectedProjectData] = useState(null);
  const [files, setFiles] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploaded, setUploaded] = useState(false);
  const [templateType, setTemplateType] = useState('ieee');
  const [recentProjects, setRecentProjects] = useState([]);
  const navigate = useNavigate();

  useEffect(() => {
    if (activeProjectId) {
      projectsAPI.get(activeProjectId)
        .then((res) => setSelectedProjectData(res.data))
        .catch(err => console.error("Failed to fetch project data", err));
    } else {
      setSelectedProjectData(null);
    }
  }, [activeProjectId]);

  const loadRecentProjects = async () => {
    try {
      const res = await projectsAPI.list(0, 10);
      setRecentProjects(res.data);
    } catch (err) {
      console.error('Failed to load recent projects:', err);
    }
  };

  useEffect(() => {
    loadRecentProjects();
  }, []);


  const deleteProject = async (e, id) => {
    e.stopPropagation();
    if (confirm('Are you sure you want to delete this project?')) {
      try {
        await projectsAPI.delete(id);
        setRecentProjects((prev) => prev.filter((p) => p.id !== id));
        if (activeProjectId === id) setActiveProjectId(null);
      } catch (err) {
        console.error('Failed to delete project:', err);
      }
    }
  };

  const onDrop = useCallback((acceptedFiles) => {
    setFiles((prev) => [...prev, ...acceptedFiles]);
    setUploaded(false);
  }, []);

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: ACCEPTED_FILES,
    maxSize: 100 * 1024 * 1024,
  });

  const removeFile = (index) => {
    setFiles((prev) => prev.filter((_, i) => i !== index));
  };

  const handleUpload = async () => {
    if (files.length === 0) return;

    let currentProjectId = activeProjectId;

    if (!currentProjectId) {
      try {
        const res = await projectsAPI.create({ title: files[0].name.replace(/\.[^/.]+$/, '') });
        currentProjectId = res.data.id;
        setActiveProjectId(currentProjectId);
      } catch (err) {
        console.error('Failed to create project:', err);
        return;
      }
    }

    setUploading(true);
    setUploadProgress(0);

    try {
      await uploadAPI.uploadFiles(currentProjectId, files, (event) => {
        const progress = Math.round((event.loaded * 100) / event.total);
        setUploadProgress(progress);
      });

      setUploadProgress(100);

      try {
        const projectRes = await projectsAPI.get(currentProjectId);
        setSelectedProjectData(projectRes.data);
      } catch (err) {
         console.error('Failed to fetch project data for preview', err);
      }
      
      setUploaded(true);
      loadRecentProjects(); // refresh list
    } catch (err) {
      console.error('Upload failed:', err);
    } finally {
      setUploading(false);
    }
  };

  const getFileIcon = (file) => {
    if (file.type.startsWith('image/')) return <ImageIcon style={{ color: 'var(--color-accent-500)' }} />;
    return <InsertDriveFileIcon style={{ color: 'var(--color-primary-500)' }} />;
  };

  // removed handleProceedToLatex since ReviewClassification handles it

  return (
    <div className="page-container animate-fadeIn">
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 300px', gap: '2rem' }}>
        {/* Main Upload Area */}
        <div>
          <div style={{ marginBottom: '2rem' }}>
            <h2>Upload Documents</h2>
            <p style={{ color: 'var(--text-secondary)' }}>
              Drag & drop your DOCX, PDF, Markdown, or images to extract content.
            </p>
          </div>

          {activeProjectId && selectedProjectData && !uploading && !uploaded && files.length === 0 ? (
            <div className="animate-fadeIn" style={{ display: 'flex', flexDirection: 'column', height: 'calc(100vh - 180px)', background: 'var(--surface-bg)', borderRadius: 'var(--radius-xl)', overflow: 'hidden', border: '1px solid var(--border-color)', boxShadow: '0 8px 32px rgba(0,0,0,0.2)' }}>
              {/* Header Bar */}
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '1rem 1.5rem', background: 'var(--surface-card)', borderBottom: '1px solid var(--border-color)' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '1rem' }}>
                  <button 
                    onClick={() => setActiveProjectId(null)}
                    style={{ background: 'none', border: 'none', color: 'var(--text-muted)', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '0.25rem', fontSize: '0.875rem' }}
                  >
                    <ArrowBackIcon fontSize="small" /> Back to Uploads
                  </button>
                  <h3 style={{ margin: 0, fontWeight: 600 }}>{selectedProjectData.title || 'Untitled Project'}</h3>
                </div>
              </div>

              {/* Side-by-Side Content */}
              <div style={{ flex: 1, display: 'flex', minHeight: 0 }}>
                {/* Left: Review Classification */}
                <div style={{ flex: 1, borderRight: '1px solid var(--border-color)', display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
                  <div style={{ padding: '0.75rem 1rem', background: 'var(--surface-card)', borderBottom: '1px solid var(--border-color)', fontSize: '0.85rem', fontWeight: 600, color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.5px' }}>
                    Review Classification
                  </div>
                  <div style={{ flex: 1, overflow: 'hidden' }}>
                    <ReviewClassification projectIdProp={activeProjectId} embedded={true} mode="upload" initialTemplate={templateType} />
                  </div>
                </div>

                {/* Right: PDF Preview */}
                <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden', background: '#323639' }}>
                  <div style={{ padding: '0.75rem 1rem', background: 'var(--surface-card)', borderBottom: '1px solid var(--border-color)', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                    <PictureAsPdfIcon style={{ color: 'var(--color-primary-500)', fontSize: '1.25rem' }} />
                    <span style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.5px' }}>Document Preview</span>
                  </div>
                  <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}>
                    {selectedProjectData.documents?.find(d => d.file_type === 'pdf') ? (
                      <iframe 
                        src={`/api/v1/latex/pdf?path=${encodeURIComponent(selectedProjectData.documents.find(d => d.file_type === 'pdf').file_path)}`} 
                        style={{ width: '100%', height: '100%', border: 'none' }} 
                        title="Document Preview" 
                      />
                    ) : selectedProjectData.documents?.length > 0 ? (
                      <div style={{ padding: '2rem', textAlign: 'center', color: '#fff' }}>
                        <InsertDriveFileIcon style={{ fontSize: 64, color: 'rgba(255,255,255,0.5)', marginBottom: '1rem' }} />
                        <h3 style={{ marginBottom: '0.5rem' }}>{selectedProjectData.documents[0].original_filename}</h3>
                        <p style={{ opacity: 0.7 }}>Visual preview is only available for PDF files.</p>
                      </div>
                    ) : (
                      <div style={{ padding: '2rem', textAlign: 'center', color: '#fff' }}>
                        <FolderIcon style={{ fontSize: 64, color: 'rgba(255,255,255,0.2)', marginBottom: '1rem' }} />
                        <p style={{ opacity: 0.7 }}>No documents uploaded yet.</p>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </div>
          ) : !uploaded ? (
            <>
              <div
                {...getRootProps()}
                className={`dropzone ${isDragActive ? 'active' : ''}`}
                style={{
                  padding: '4rem 2rem',
                  textAlign: 'center',
                  background: isDragActive ? 'rgba(99, 102, 241, 0.05)' : 'var(--surface-card)',
                  border: `2px dashed ${isDragActive ? 'var(--color-primary-500)' : 'var(--border-color)'}`,
                  borderRadius: 'var(--radius-xl)',
                  cursor: 'pointer',
                  transition: 'all 0.2s',
                  marginBottom: '2rem',
                }}
              >
                <input {...getInputProps()} />
                <CloudUploadIcon style={{ fontSize: 48, color: 'var(--color-primary-500)', marginBottom: '1rem' }} />
                <h3>Drop files here or click to browse</h3>
                <p style={{ color: 'var(--text-muted)', marginTop: '0.5rem', fontSize: '0.9rem' }}>
                  Supports PDF, DOCX, MD, TXT, PNG, JPG (Max 100MB)
                </p>
              </div>

              {files.length > 0 && (
                <div className="card" style={{ padding: '1.5rem', marginBottom: '2rem' }}>
                  <h4 style={{ marginBottom: '1rem' }}>Selected Files ({files.length})</h4>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                    {files.map((file, index) => (
                      <div
                        key={`${file.name}-${index}`}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          padding: '0.75rem',
                          background: 'var(--surface-bg)',
                          borderRadius: 'var(--radius-md)',
                          border: '1px solid var(--border-color)',
                        }}
                      >
                        <div style={{ display: 'flex', alignItems: 'center', gap: '1rem' }}>
                          {getFileIcon(file)}
                          <div>
                            <div style={{ fontWeight: 500, fontSize: '0.9rem' }}>{file.name}</div>
                            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                              {(file.size / 1024 / 1024).toFixed(2)} MB
                            </div>
                          </div>
                        </div>
                        <button
                          onClick={() => removeFile(index)}
                          style={{
                            background: 'none',
                            border: 'none',
                            color: 'var(--text-muted)',
                            cursor: 'pointer',
                            padding: '0.25rem',
                          }}
                          disabled={uploading}
                        >
                          <DeleteIcon fontSize="small" />
                        </button>
                      </div>
                    ))}
                  </div>

                  <div style={{ marginTop: '1.5rem', display: 'flex', justifyContent: 'flex-end' }}>
                    <button
                      onClick={handleUpload}
                      disabled={uploading}
                      className="btn btn-primary"
                      style={{ width: uploading ? '100%' : 'auto' }}
                    >
                      {uploading ? `Uploading... ${uploadProgress}%` : 'Process Files'}
                    </button>
                  </div>
                  
                  {uploading && (
                    <div className="progress-bar" style={{ marginTop: '1rem' }}>
                      <div className="progress-fill" style={{ width: `${uploadProgress}%` }} />
                    </div>
                  )}
                </div>
              )}
            </>
          ) : (
            <div className="card animate-scaleIn" style={{ padding: '2rem', textAlign: 'center' }}>
              <CheckCircleIcon style={{ fontSize: 64, color: 'var(--color-success)', marginBottom: '1rem' }} />
              <h3 style={{ marginBottom: '0.5rem' }}>Processing Complete</h3>
              <p style={{ color: 'var(--text-secondary)', marginBottom: '2rem' }}>
                Files uploaded and content extracted successfully!
              </p>

              <div style={{ background: 'var(--surface-bg)', padding: '1.5rem', borderRadius: 'var(--radius-lg)', textAlign: 'left', marginBottom: '2rem' }}>
                <h4 style={{ marginBottom: '1rem' }}>Next Step: Choose Template</h4>
                <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap' }}>
                  {['ieee', 'springer', 'acm', 'elsevier', 'nature'].map((type) => (
                    <label
                      key={type}
                      style={{
                        padding: '0.75rem 1rem',
                        border: `2px solid ${templateType === type ? 'var(--color-primary-500)' : 'var(--border-color)'}`,
                        borderRadius: 'var(--radius-md)',
                        cursor: 'pointer',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '0.5rem',
                        background: templateType === type ? 'rgba(99, 102, 241, 0.05)' : 'transparent',
                        transition: 'all 0.2s',
                      }}
                    >
                      <input
                        type="radio"
                        name="templateType"
                        value={type}
                        checked={templateType === type}
                        onChange={(e) => setTemplateType(e.target.value)}
                        style={{ margin: 0 }}
                      />
                      <span style={{ textTransform: 'uppercase', fontWeight: 500, fontSize: '0.9rem' }}>{type}</span>
                    </label>
                  ))}
                </div>
              </div>

              <div style={{ display: 'flex', gap: '1rem', justifyContent: 'center' }}>
                <button
                  className="btn"
                  onClick={() => {
                    setUploaded(false);
                    setFiles([]);
                    setActiveProjectId(null);
                  }}
                  style={{ background: 'var(--surface-bg)', border: '1px solid var(--border-color)' }}
                >
                  Upload More Files
                </button>
                <button
                  className="btn btn-primary"
                  onClick={() => {
                    setUploaded(false);
                    setFiles([]);
                  }}
                >
                  Review Classification & PDF
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Sidebar: Recent Projects */}
        <div style={{ borderLeft: '1px solid var(--border-color)', paddingLeft: '2rem' }}>
          <h3 style={{ marginBottom: '1.5rem', fontSize: '1.25rem' }}>Recent Projects</h3>
          {recentProjects.length === 0 ? (
            <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem' }}>No recent projects found.</p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
              {recentProjects.map((project) => (
                <div
                  key={project.id}
                  className={`card ${activeProjectId === project.id ? 'card-glow' : ''}`}
                  style={{
                    padding: '1rem',
                    cursor: 'pointer',
                    position: 'relative',
                    transition: 'all 0.2s'
                  }}
                  onClick={() => setActiveProjectId(project.id)}
                >
                  <button
                    onClick={(e) => deleteProject(e, project.id)}
                    style={{
                      position: 'absolute',
                      top: '0.5rem',
                      right: '0.5rem',
                      background: 'none',
                      border: 'none',
                      color: 'var(--text-muted)',
                      cursor: 'pointer',
                      padding: '0.25rem',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      borderRadius: '50%'
                    }}
                    onMouseOver={(e) => { e.currentTarget.style.background = 'rgba(239, 68, 68, 0.1)'; e.currentTarget.style.color = 'var(--color-error)'; }}
                    onMouseOut={(e) => { e.currentTarget.style.background = 'none'; e.currentTarget.style.color = 'var(--text-muted)'; }}
                    title="Delete Project"
                  >
                    <CloseIcon fontSize="small" />
                  </button>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', marginBottom: '0.5rem', paddingRight: '1.5rem' }}>
                    <FolderIcon style={{ color: 'var(--color-primary-500)', fontSize: 20 }} />
                    <h4 style={{ fontSize: '0.95rem', margin: 0, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      {project.title}
                    </h4>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                      {new Date(project.updated_at).toLocaleDateString()}
                    </span>
                    <span className={`badge badge-${project.status === 'compiled' ? 'success' : project.status === 'failed' ? 'error' : 'info'}`} style={{ fontSize: '0.65rem' }}>
                      {project.status}
                    </span>
                  </div>
                  {activeProjectId === project.id && (
                    <button 
                      onClick={(e) => { e.stopPropagation(); navigate(`/editor?project=${project.id}`); }} 
                      className="btn btn-secondary" 
                      style={{ width: '100%', marginTop: '0.75rem', padding: '0.4rem', fontSize: '0.8rem' }}
                    >
                      Open in Editor
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
