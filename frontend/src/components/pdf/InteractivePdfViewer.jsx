import { useState, useMemo, useRef, useEffect } from 'react';
import { Document, Page, pdfjs } from 'react-pdf';
import AutoFixHighIcon from '@mui/icons-material/AutoFixHigh';
import RotateRightIcon from '@mui/icons-material/RotateRight';
import FullscreenIcon from '@mui/icons-material/Fullscreen';
import DownloadIcon from '@mui/icons-material/Download';
import FormatQuoteIcon from '@mui/icons-material/FormatQuote';
import ShortTextIcon from '@mui/icons-material/ShortText';
import LightbulbIcon from '@mui/icons-material/Lightbulb';
import "react-pdf/dist/Page/AnnotationLayer.css";
import "react-pdf/dist/Page/TextLayer.css";

// Set up the worker for react-pdf
pdfjs.GlobalWorkerOptions.workerSrc = `//unpkg.com/pdfjs-dist@${pdfjs.version}/build/pdf.worker.min.mjs`;

export default function InteractivePdfViewer({ 
  file, 
  onElementClick, 
  scale = 1.0, 
  onScaleChange, 
  pageNumber = 1, 
  onPageChange,
  onScroll
}) {
  const [numPages, setNumPages] = useState(null);
  const containerRef = useRef(null);
  const [containerWidth, setContainerWidth] = useState(null);
  const [containerHeight, setContainerHeight] = useState(null);
  const [isHovered, setIsHovered] = useState(false);
  const [viewMode, setViewMode] = useState('page'); // 'page', 'actual'

  // Resize observer to maintain dynamic frame size
  useEffect(() => {
    let timeoutId;
    const observer = new ResizeObserver((entries) => {
      if (entries.length > 0) {
        const contentWidth = entries[0].contentRect.width;
        const contentHeight = entries[0].contentRect.height;
        if (contentWidth > 64 && contentHeight > 64) {
          clearTimeout(timeoutId);
          timeoutId = setTimeout(() => {
            setContainerWidth(prev => {
              const newWidth = contentWidth - 64;
              if (!prev || Math.abs(prev - newWidth) > 5) return newWidth;
              return prev;
            });
            setContainerHeight(prev => {
              const newHeight = contentHeight - 64;
              if (!prev || Math.abs(prev - newHeight) > 5) return newHeight;
              return prev;
            });
          }, 150);
        }
      }
    });

    if (containerRef.current) {
      observer.observe(containerRef.current);
    }
    return () => {
      clearTimeout(timeoutId);
      observer.disconnect();
    };
  }, []);

  // Keyboard zoom interceptor
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (!isHovered) return;
      if (e.ctrlKey || e.metaKey) {
        if (e.key === '=' || e.key === '+') {
          e.preventDefault();
          if (onScaleChange) onScaleChange(Math.min(5.0, scale + 0.1));
        } else if (e.key === '-') {
          e.preventDefault();
          if (onScaleChange) onScaleChange(Math.max(0.2, scale - 0.1));
        } else if (e.key === '0') {
          e.preventDefault();
          if (onScaleChange) onScaleChange(1.0);
        }
      }
    };

    const handleWheel = (e) => {
      if (!isHovered) return;
      if (e.ctrlKey || e.metaKey) {
        e.preventDefault();
        // zoom in or out based on scroll direction
        if (e.deltaY < 0) {
          if (onScaleChange) onScaleChange(Math.min(5.0, scale + 0.1));
        } else {
          if (onScaleChange) onScaleChange(Math.max(0.2, scale - 0.1));
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown, { passive: false });
    window.addEventListener('wheel', handleWheel, { passive: false });

    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      window.removeEventListener('wheel', handleWheel);
    };
  }, [isHovered, scale, onScaleChange]);

  const handleScroll = (e) => {
    if (onScroll) {
      onScroll({ scrollTop: e.target.scrollTop, scrollHeight: e.target.scrollHeight });
    }
  };

  const [currentFile, setCurrentFile] = useState(file);
  const [nextFile, setNextFile] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [loadingStage, setLoadingStage] = useState(0);
  const [selectionBox, setSelectionBox] = useState(null);

  const handleMouseUp = () => {
    const selection = window.getSelection();
    if (selection && selection.toString().trim().length > 0) {
      const range = selection.getRangeAt(0);
      const rect = range.getBoundingClientRect();
      if (containerRef.current) {
        const containerRect = containerRef.current.getBoundingClientRect();
        setSelectionBox({
          top: rect.top - containerRect.top + containerRef.current.scrollTop - 40,
          left: rect.left - containerRect.left + (rect.width / 2)
        });
      }
    } else {
      setSelectionBox(null);
    }
  };

  const loadingMessages = [
    "Loading Document...",
    "Parsing PDF...",
    "Rendering Pages...",
    "Applying AI Annotations...",
    "Preparing Review Workspace..."
  ];

  // Handle file switching with a seamless transition
  useEffect(() => {
    if (file && file !== currentFile) {
      setNextFile(file);
      setIsLoading(true);
      setLoadingStage(0);
    }
  }, [file, currentFile]);

  // Cycle loading messages
  useEffect(() => {
    if (isLoading) {
      const interval = setInterval(() => {
        setLoadingStage(s => (s < 4 ? s + 1 : s));
      }, 500);
      return () => clearInterval(interval);
    }
  }, [isLoading]);

  const handleNextLoadSuccess = ({ numPages }) => {
    setCurrentFile(nextFile);
    setNumPages(numPages);
    // Allow the main document time to render from cache before removing the overlay
    setTimeout(() => {
      setNextFile(null);
      setIsLoading(false);
    }, 250);
  };

  const handleMainLoadSuccess = ({ numPages }) => {
    if (!nextFile) {
      setNumPages(numPages);
    }
  };

  // Mock annotations for demonstration
  const mockAnnotations = useMemo(() => [
    { id: 1, type: 'figure', page: 1, x: 200, y: 300, status: 'good', message: 'Figure detected correctly' },
    { id: 2, type: 'citation', page: 1, x: 450, y: 150, status: 'error', message: 'Missing citation' },
    { id: 3, type: 'equation', page: 1, x: 300, y: 500, status: 'warning', message: 'Equation numbering mismatch' },
  ], []);

  const getStatusColor = (status) => {
    switch (status) {
      case 'good': return 'var(--color-success)';
      case 'warning': return 'var(--color-warning)';
      case 'error': return 'var(--color-error)';
      default: return 'var(--color-primary-500)';
    }
  };

  return (
    <div 
      style={{ display: 'flex', flexDirection: 'column', height: '100%', background: '#525659', width: '100%', overflowX: 'hidden', position: 'relative' }}
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
    >
      {/* Top Status Bar (Toolbar) */}
      <div style={{
        padding: '0.4rem 1rem',
        background: 'var(--surface-card)',
        borderBottom: '1px solid var(--surface-border)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        zIndex: 10,
        width: '100%',
        boxShadow: '0 2px 10px rgba(0,0,0,0.1)'
      }}>
        <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
          <button 
            className="btn btn-secondary" 
            style={{ padding: '0.2rem 0.5rem', fontSize: '0.75rem' }}
            disabled={pageNumber <= 1}
            onClick={() => onPageChange && onPageChange(pageNumber - 1)}
          >
            Prev
          </button>
          <span style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
            Page {pageNumber} of {numPages || '--'}
          </span>
          <button 
            className="btn btn-secondary" 
            style={{ padding: '0.2rem 0.5rem', fontSize: '0.75rem' }}
            disabled={pageNumber >= numPages}
            onClick={() => onPageChange && onPageChange(pageNumber + 1)}
          >
            Next
          </button>
        </div>
        
        <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
          <button className="btn btn-secondary" style={{ padding: '0.2rem', background: 'transparent', border: 'none', color: 'var(--text-secondary)' }} title="Rotate"><RotateRightIcon fontSize="small" /></button>
          <button className="btn btn-secondary" style={{ padding: '0.2rem', background: 'transparent', border: 'none', color: 'var(--text-secondary)' }} title="Fullscreen"><FullscreenIcon fontSize="small" /></button>
          <button className="btn btn-secondary" style={{ padding: '0.2rem', background: 'transparent', border: 'none', color: 'var(--text-secondary)' }} title="Download"><DownloadIcon fontSize="small" /></button>
          <div style={{ width: '1px', height: '20px', background: 'var(--surface-border)', margin: '0 0.5rem' }} />
          <span style={{ fontSize: '0.75rem', color: isLoading ? 'var(--color-primary-500)' : 'var(--text-muted)', marginRight: '1rem', fontStyle: 'italic' }}>
            {isLoading ? loadingMessages[loadingStage] : 'Document Ready'}
          </span>
          
          <button className="btn btn-secondary" style={{ padding: '0.2rem 0.5rem', fontSize: '0.75rem' }} onClick={() => onScaleChange && onScaleChange(Math.max(0.2, scale - 0.1))}>Zoom Out</button>
          <span style={{ fontSize: '0.75rem', alignSelf: 'center', color: 'var(--text-secondary)', minWidth: '35px', textAlign: 'center' }}>{Math.round(scale * 100)}%</span>
          <button className="btn btn-secondary" style={{ padding: '0.2rem 0.5rem', fontSize: '0.75rem' }} onClick={() => onScaleChange && onScaleChange(Math.min(5.0, scale + 0.1))}>Zoom In</button>
          <select 
            className="btn btn-secondary"
            style={{ padding: '0.2rem 0.5rem', outline: 'none', fontSize: '0.75rem' }}
            value={viewMode}
            onChange={(e) => {
              setViewMode(e.target.value);
              if (onScaleChange) onScaleChange(1.0); 
            }}
          >
            <option value="page">Fit to Page</option>
            <option value="actual">Actual Size</option>
          </select>
        </div>
      </div>

      {/* Loading Overlay */}
      <div style={{
        position: 'absolute',
        top: 0, left: 0, right: 0, bottom: 0,
        background: 'rgba(82, 86, 89, 0.85)',
        backdropFilter: 'blur(4px)',
        zIndex: 50,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        opacity: isLoading ? 1 : 0,
        pointerEvents: isLoading ? 'all' : 'none',
        transition: 'opacity 0.25s ease-in-out'
      }}>
        <div style={{ background: 'var(--surface-card)', padding: '2rem 3rem', borderRadius: '12px', boxShadow: '0 10px 25px rgba(0,0,0,0.5)', textAlign: 'center' }}>
          <div style={{ width: '40px', height: '40px', border: '3px solid var(--surface-border)', borderTopColor: 'var(--color-primary-500)', borderRadius: '50%', animation: 'spin 1s linear infinite', margin: '0 auto 1.5rem auto' }} />
          <h3 style={{ margin: '0 0 0.5rem 0', color: 'var(--text-primary)' }}>{loadingMessages[loadingStage]}</h3>
          <p style={{ margin: 0, color: 'var(--text-secondary)', fontSize: '0.85rem' }}>Please wait while the workspace is prepared.</p>
        </div>
      </div>

      {/* Hidden PDF parser to load the next file into memory without unmounting current */}
      {nextFile && (
        <div style={{ position: 'absolute', opacity: 0, pointerEvents: 'none', zIndex: -1 }}>
          <Document file={nextFile} onLoadSuccess={handleNextLoadSuccess} />
        </div>
      )}

      {/* PDF Document Container */}
      <div 
        ref={containerRef}
        onScroll={handleScroll}
        onMouseUp={handleMouseUp}
        style={{ 
          flex: 1, 
          overflowX: 'hidden', 
          overflowY: 'scroll',
          display: 'flex', 
          flexDirection: 'column',
          alignItems: 'center',
          padding: '2rem 2rem',
          position: 'relative'
        }}>
        {selectionBox && (
          <div style={{
            position: 'absolute',
            top: `${selectionBox.top}px`,
            left: `${selectionBox.left}px`,
            transform: 'translateX(-50%)',
            background: 'rgba(25, 25, 30, 0.95)',
            backdropFilter: 'blur(10px)',
            borderRadius: '8px',
            padding: '0.4rem',
            display: 'flex',
            gap: '0.2rem',
            boxShadow: '0 8px 32px rgba(0,0,0,0.4)',
            zIndex: 100,
            border: '1px solid rgba(255,255,255,0.1)'
          }}>
            <button className="btn btn-secondary" style={{ padding: '0.2rem 0.5rem', fontSize: '0.75rem', background: 'transparent', border: 'none', color: 'white', display: 'flex', alignItems: 'center' }}><AutoFixHighIcon style={{ fontSize: '1rem', marginRight: '0.2rem' }}/> Improve</button>
            <div style={{ width: '1px', background: 'rgba(255,255,255,0.2)', margin: '0 0.2rem' }} />
            <button className="btn btn-secondary" style={{ padding: '0.2rem 0.5rem', fontSize: '0.75rem', background: 'transparent', border: 'none', color: 'white', display: 'flex', alignItems: 'center' }}><FormatQuoteIcon style={{ fontSize: '1rem', marginRight: '0.2rem' }}/> Cite</button>
            <button className="btn btn-secondary" style={{ padding: '0.2rem 0.5rem', fontSize: '0.75rem', background: 'transparent', border: 'none', color: 'white', display: 'flex', alignItems: 'center' }}><ShortTextIcon style={{ fontSize: '1rem', marginRight: '0.2rem' }}/> Shorten</button>
            <button className="btn btn-secondary" style={{ padding: '0.2rem 0.5rem', fontSize: '0.75rem', background: 'transparent', border: 'none', color: 'white', display: 'flex', alignItems: 'center' }}><LightbulbIcon style={{ fontSize: '1rem', marginRight: '0.2rem' }}/> Explain</button>
          </div>
        )}
        {currentFile ? (
          <Document
            file={currentFile}
            onLoadSuccess={handleMainLoadSuccess}
            loading={null} /* Suppress default loading to prevent flashes */
            error={
              <div style={{ color: 'var(--color-error)', display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%', background: 'var(--surface-card)', padding: '2rem', borderRadius: '8px', marginTop: '20vh' }}>
                Failed to load PDF. Please ensure it was generated correctly.
              </div>
            }
          >
            <div style={{ position: 'relative', opacity: isLoading ? 0.3 : 1, transition: 'opacity 0.25s ease-in-out' }}>
              <Page 
                pageNumber={pageNumber} 
                scale={scale} 
                width={viewMode === 'width' ? containerWidth : undefined}
                height={viewMode === 'page' ? containerHeight : undefined}
                renderTextLayer={true}
                renderAnnotationLayer={true}
                className="shadow-xl"
              />
              
              {/* AI Annotation Overlay */}
              {mockAnnotations.filter(a => a.page === pageNumber).map(annotation => (
                <div
                  key={annotation.id}
                  onClick={() => onElementClick(annotation)}
                  style={{
                    position: 'absolute',
                    left: `${annotation.x * scale}px`,
                    top: `${annotation.y * scale}px`,
                    width: '16px',
                    height: '16px',
                    borderRadius: '50%',
                    backgroundColor: getStatusColor(annotation.status),
                    border: '2px solid white',
                    cursor: 'pointer',
                    boxShadow: '0 2px 5px rgba(0,0,0,0.3)',
                    transform: 'translate(-50%, -50%)',
                    zIndex: 20,
                    transition: 'transform 0.2s',
                  }}
                  title={annotation.message}
                  onMouseEnter={(e) => e.currentTarget.style.transform = 'translate(-50%, -50%) scale(1.2)'}
                  onMouseLeave={(e) => e.currentTarget.style.transform = 'translate(-50%, -50%) scale(1)'}
                />
              ))}
            </div>
          </Document>
        ) : (
          <div style={{ color: 'white', alignSelf: 'center', textAlign: 'center', marginTop: '20vh' }}>
            <h3 style={{ marginBottom: '1rem' }}>No PDF Loaded</h3>
            <p>Generate a PDF from your LaTeX source to begin review.</p>
          </div>
        )}
      </div>

    </div>
  );
}
