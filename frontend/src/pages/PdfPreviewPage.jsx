import { useState, useEffect, useRef } from 'react';
import { useSearchParams, useNavigate } from 'react-router-dom';
import { Panel, Group as PanelGroup, Separator as PanelResizeHandle } from 'react-resizable-panels';
import { projectsAPI, latexAPI } from '../api/client';
import InteractivePdfViewer from '../components/pdf/InteractivePdfViewer';
import AiControlCenter from '../components/pdf/panels/AiControlCenter';
import InteractiveOutline from '../components/pdf/panels/InteractiveOutline';
import FigureInspector from '../components/pdf/inspectors/FigureInspector';
import EquationInspector from '../components/pdf/inspectors/EquationInspector';
import ReadinessScoreModal from '../components/pdf/inspectors/ReadinessScoreModal';
import PictureAsPdfIcon from '@mui/icons-material/PictureAsPdf';
import AssessmentIcon from '@mui/icons-material/Assessment';
import FactCheckIcon from '@mui/icons-material/FactCheck';
import DescriptionIcon from '@mui/icons-material/Description';
import FolderIcon from '@mui/icons-material/Folder';

export default function PdfPreviewPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const pdfParam = searchParams.get('pdf');
  const projectParam = searchParams.get('project');

  const [activeTab, setActiveTab] = useState('suggestions'); // 'suggestions', 'chat', 'timeline', 'reviewer'
  const [activeAnnotation, setActiveAnnotation] = useState(null);
  const [showScoreModal, setShowScoreModal] = useState(false);
  const [diffMode, setDiffMode] = useState(false);
  const [projects, setProjects] = useState([]);
  const [projectDrafts, setProjectDrafts] = useState([]);
  const [showLibrary, setShowLibrary] = useState(true);

  // Synchronization and Viewer State
  const [syncMode, setSyncMode] = useState(true);
  const [leftScale, setLeftScale] = useState(1.0);
  const [leftPage, setLeftPage] = useState(1);
  const [rightScale, setRightScale] = useState(1.0);
  const [rightPage, setRightPage] = useState(1);

  // Sync helpers
  const handleLeftScale = (s) => { setLeftScale(s); if (syncMode) setRightScale(s); };
  const handleRightScale = (s) => { setRightScale(s); if (syncMode) setLeftScale(s); };
  const handleLeftPage = (p) => { setLeftPage(p); if (syncMode) setRightPage(p); };
  const handleRightPage = (p) => { setRightPage(p); if (syncMode) setLeftPage(p); };
  
  // Resets on new document
  const resetViewerState = () => {
    setLeftScale(1.0); setRightScale(1.0);
    setLeftPage(1); setRightPage(1);
  };

  // Fetch all projects for the library sidebar
  useEffect(() => {
    projectsAPI.list()
      .then(res => setProjects(res.data.items || res.data))
      .catch(err => console.error("Failed to fetch projects for library", err));
  }, []);

  useEffect(() => {
    if (projectParam) {
      latexAPI.getDrafts(projectParam).then(res => {
        if (res.data && res.data.length > 0) {
          const sortedDrafts = res.data.sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
          setProjectDrafts(sortedDrafts);
          // If no PDF is selected, automatically select the latest draft
          if (!searchParams.get('pdf')) {
            setSearchParams({ project: projectParam, pdf: sortedDrafts[0].compiled_pdf_path }, { replace: true });
          }
        } else {
          setProjectDrafts([]);
        }
      }).catch(err => console.error("Failed to fetch drafts for active project", err));
    }
  }, [projectParam, searchParams, setSearchParams]);

  const handleSelectProject = (projectId) => {
    if (projectId === projectParam) return; // Ignore clicking the already active project
    resetViewerState();
    setSearchParams({ project: projectId }); // Just update URL, useEffect handles fetching
  };

  // In a real app, this would come from the context/state manager
  const mockPdfFile = '/mock-paper.pdf'; 
  const targetPdfFile = pdfParam ? `/api/v1/latex/pdf?path=${encodeURIComponent(pdfParam)}` : mockPdfFile;
  const originalPdfFile = projectDrafts.length > 1 
    ? `/api/v1/latex/pdf?path=${encodeURIComponent(projectDrafts[projectDrafts.length - 1].compiled_pdf_path)}`
    : mockPdfFile;

  const handleAnnotationClick = (annotation) => {
    setActiveAnnotation(annotation);
  };

  const handleCloseInspector = () => {
    setActiveAnnotation(null);
  };

  return (
    <div style={{ height: 'calc(100vh - 60px)', display: 'flex', flexDirection: 'column' }}>
      {/* Top Toolbar */}
      <div style={{
        display: 'flex',
        alignItems: 'center',
        gap: '0.5rem',
        padding: '0.75rem 1.5rem',
        background: 'var(--surface-card)',
        borderBottom: '1px solid var(--surface-border)',
      }}>
        <h2 style={{ fontSize: '1rem', display: 'flex', alignItems: 'center', gap: '0.5rem', margin: 0, marginRight: '1rem' }}>
          <PictureAsPdfIcon color="primary" /> AI Review Workspace
        </h2>
        
        <button 
          className="btn btn-secondary" 
          style={{ fontSize: '0.8rem' }}
          onClick={() => setShowLibrary(!showLibrary)}
        >
          <FolderIcon fontSize="small" /> {showLibrary ? 'Hide Library' : 'Show Library'}
        </button>

        <button 
          className={`btn ${diffMode ? 'btn-primary' : 'btn-secondary'}`} 
          style={{ fontSize: '0.8rem' }}
          onClick={() => {
            if (!diffMode) resetViewerState();
            setDiffMode(!diffMode);
          }}
        >
          Compare Versions
        </button>
        
        {diffMode && (
          <button 
            className={`btn ${syncMode ? 'btn-primary' : 'btn-secondary'}`} 
            style={{ fontSize: '0.8rem', marginLeft: '0.5rem' }}
            onClick={() => setSyncMode(!syncMode)}
            title="Synchronize zoom and scrolling between documents"
          >
            {syncMode ? 'Sync: ON' : 'Sync: OFF'}
          </button>
        )}
        
        <button 
          className="btn btn-secondary" 
          style={{ fontSize: '0.8rem' }}
          onClick={() => setShowScoreModal(true)}
        >
          <AssessmentIcon fontSize="small" /> Publication Readiness
        </button>

        <button 
          className="btn btn-secondary" 
          style={{ fontSize: '0.8rem' }}
          onClick={() => setActiveTab('reviewer')}
        >
          <FactCheckIcon fontSize="small" /> Simulate Peer Review
        </button>

        <div style={{ flex: 1 }} />
        
        <button className="btn btn-primary" style={{ fontSize: '0.8rem' }}>
          Export & Validate
        </button>
      </div>

      {/* Main Workspace Layout */}
      <div style={{ flex: 1, width: '100%', display: 'flex', overflow: 'hidden', position: 'relative' }}>
        <PanelGroup id="main-workspace-group" direction="horizontal">
          
          {/* Left Panel: Document Library */}
          {showLibrary && (
            <Panel 
              id="library-panel"
              order={1}
              defaultSize={20} 
              minSize={15} 
            >
              <div style={{ height: '100%', display: 'flex', flexDirection: 'column', background: 'var(--surface-bg)', borderRight: '1px solid var(--surface-border)', overflow: 'hidden' }}>
                  <div style={{ padding: '1rem', borderBottom: '1px solid var(--surface-border)', background: 'var(--surface-card)' }}>
                    <h3 style={{ fontSize: '0.9rem', margin: 0, display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--text-secondary)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      <FolderIcon fontSize="small" style={{ flexShrink: 0 }} /> Saved Papers
                    </h3>
                  </div>
                  <div style={{ flex: 1, overflowY: 'auto', padding: '0.5rem', maxHeight: '40%' }}>
                    {projects.length === 0 ? (
                      <div style={{ padding: '1rem', color: 'var(--text-muted)', fontSize: '0.8rem', textAlign: 'center' }}>No saved papers found.</div>
                    ) : (
                      projects.map(p => (
                        <div 
                          key={p.id}
                          onClick={() => handleSelectProject(p.id)}
                          style={{
                            padding: '0.75rem',
                            marginBottom: '0.5rem',
                            borderRadius: '8px',
                            cursor: 'pointer',
                            background: p.id === projectParam ? 'var(--color-primary-50)' : 'transparent',
                            border: p.id === projectParam ? '1px solid var(--color-primary-200)' : '1px solid transparent',
                            display: 'flex',
                            alignItems: 'flex-start',
                            gap: '0.5rem',
                            transition: 'all 0.2s',
                            overflow: 'hidden'
                          }}
                          onMouseEnter={(e) => {
                            if (p.id !== projectParam) {
                              e.currentTarget.style.background = 'var(--surface-card)';
                              e.currentTarget.style.border = '1px solid var(--surface-border)';
                            }
                          }}
                          onMouseLeave={(e) => {
                            if (p.id !== projectParam) {
                              e.currentTarget.style.background = 'transparent';
                              e.currentTarget.style.border = '1px solid transparent';
                            }
                          }}
                        >
                          <DescriptionIcon style={{ color: p.id === projectParam ? 'var(--color-primary-500)' : 'var(--text-muted)', fontSize: '1.2rem', marginTop: '0.1rem', flexShrink: 0 }} />
                          <div style={{ overflow: 'hidden', flex: 1, display: 'flex', flexDirection: 'column' }}>
                            <div style={{ fontSize: '0.85rem', fontWeight: p.id === projectParam ? 600 : 500, color: p.id === projectParam ? 'var(--color-primary-700)' : 'var(--text-primary)', marginBottom: '0.2rem', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', lineHeight: '1.4' }}>
                              {p.title || 'Untitled Project'}
                            </div>
                            <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                              {new Date(p.updated_at || p.created_at).toLocaleDateString()}
                            </div>
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                  <InteractiveOutline />
                </div>
            </Panel>
          )}
          {showLibrary && (
            <PanelResizeHandle style={{ width: '6px', background: 'var(--surface-border)', cursor: 'col-resize', transition: 'background 0.2s', zIndex: 10 }} />
          )}

          {/* Middle Panel: PDF Viewer(s) */}
          <Panel id="pdf-panel" order={2} defaultSize={showLibrary ? 55 : 75} minSize={30}>
            {diffMode ? (
              <PanelGroup direction="horizontal">
                <Panel defaultSize={50}>
                  <div style={{ height: '100%', borderRight: '2px solid var(--color-primary-500)' }}>
                    <div style={{ background: 'var(--surface-card)', padding: '0.5rem', textAlign: 'center', fontWeight: 'bold' }}>
                      Uploaded Draft {projectDrafts.length > 1 ? `(${new Date(projectDrafts[projectDrafts.length - 1].created_at).toLocaleString()})` : '(Mock)'}
                    </div>
                    <InteractivePdfViewer 
                      file={originalPdfFile} 
                      onElementClick={() => {}} 
                      scale={leftScale}
                      onScaleChange={handleLeftScale}
                      pageNumber={leftPage}
                      onPageChange={handleLeftPage}
                    />
                  </div>
                </Panel>
                <PanelResizeHandle style={{ width: '4px', background: 'var(--surface-border)', cursor: 'col-resize' }} />
                <Panel defaultSize={50}>
                  <div style={{ height: '100%' }}>
                    <div style={{ background: 'var(--color-primary-900)', padding: '0.5rem', textAlign: 'center', fontWeight: 'bold', color: 'white' }}>
                      AI Generated
                    </div>
                    <InteractivePdfViewer 
                      file={targetPdfFile} 
                      onElementClick={handleAnnotationClick} 
                      scale={rightScale}
                      onScaleChange={handleRightScale}
                      pageNumber={rightPage}
                      onPageChange={handleRightPage}
                    />
                  </div>
                </Panel>
              </PanelGroup>
            ) : (
              <InteractivePdfViewer 
                file={targetPdfFile} 
                onElementClick={handleAnnotationClick} 
                scale={rightScale}
                onScaleChange={handleRightScale}
                pageNumber={rightPage}
                onPageChange={handleRightPage}
              />
            )}
          </Panel>

          <PanelResizeHandle style={{ width: '6px', background: 'var(--surface-border)', cursor: 'col-resize', transition: 'background 0.2s', zIndex: 10 }} />
          
          {/* Right Panel: AI Sidebar */}
          <Panel id="ai-panel" order={3} defaultSize={25} minSize={15}>
            <AiControlCenter />
          </Panel>
        </PanelGroup>

        {/* Floating Inspectors */}
        {activeAnnotation && (
          <div style={{
            position: 'fixed',
            left: '50%',
            top: '50%',
            transform: 'translate(-50%, -50%)',
            maxWidth: '90vw',
            maxHeight: '90vh',
            overflowY: 'auto',
            zIndex: 9999,
            boxShadow: '0 8px 32px rgba(0,0,0,0.3)',
            borderRadius: '12px'
          }}>
            {activeAnnotation.type === 'figure' && <FigureInspector annotation={activeAnnotation} onClose={handleCloseInspector} />}
            {activeAnnotation.type === 'equation' && <EquationInspector annotation={activeAnnotation} onClose={handleCloseInspector} />}
            {activeAnnotation.type === 'citation' && (
              <div style={{ padding: '1rem', background: 'var(--surface-card)', borderRadius: '8px', border: '1px solid var(--color-error)' }}>
                <h4>Citation Error</h4>
                <p style={{ fontSize: '0.85rem' }}>{activeAnnotation.message}</p>
                <button className="btn btn-primary" onClick={handleCloseInspector}>Search CrossRef</button>
              </div>
            )}
          </div>
        )}

        {/* Readiness Score Modal */}
        {showScoreModal && <ReadinessScoreModal onClose={() => setShowScoreModal(false)} />}
      </div>
    </div>
  );
}
