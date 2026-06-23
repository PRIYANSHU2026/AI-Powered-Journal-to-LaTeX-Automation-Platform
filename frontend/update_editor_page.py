import re

with open('/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/frontend/src/pages/LatexEditorPage.jsx', 'r') as f:
    content = f.read()

# Add imports for react-resizable-panels
import_panel = "import { Panel, PanelGroup, PanelResizeHandle } from 'react-resizable-panels';\n"
content = content.replace("import Editor, { DiffEditor } from '@monaco-editor/react';", import_panel + "import Editor, { DiffEditor } from '@monaco-editor/react';")

# Add mainTab state
content = content.replace("const [sidebarTab, setSidebarTab] = useState('review');", "const [sidebarTab, setSidebarTab] = useState('review');\n  const [mainTab, setMainTab] = useState('editor'); // 'editor' | 'pdf'")

# Replace rendering logic
old_render_start = "{/* Main Editor Area */}"
old_render_end = "{/* AI Chat Panel */}"

# We find the indices
start_idx = content.find(old_render_start)
end_idx = content.find(old_render_end)

if start_idx != -1 and end_idx != -1:
    new_render = """{/* Main Editor Area with Resizable Panels */}
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden', position: 'relative' }}>
          
          {/* Top Tabs */}
          <div style={{ display: 'flex', background: 'var(--surface-card)', borderBottom: '1px solid var(--surface-border)' }}>
            <button 
              onClick={() => setMainTab('editor')}
              style={{
                padding: '0.75rem 1.5rem',
                background: mainTab === 'editor' ? 'var(--surface-bg)' : 'transparent',
                border: 'none',
                borderTop: mainTab === 'editor' ? '2px solid var(--color-primary-500)' : '2px solid transparent',
                borderRight: '1px solid var(--surface-border)',
                color: mainTab === 'editor' ? 'var(--text-primary)' : 'var(--text-muted)',
                fontWeight: mainTab === 'editor' ? 600 : 400,
                cursor: 'pointer',
                fontSize: '0.85rem'
              }}
            >
              <CodeIcon sx={{ fontSize: 16, verticalAlign: 'middle', marginRight: '6px' }} />
              LaTeX Source
            </button>
            <button 
              onClick={() => setMainTab('pdf')}
              style={{
                padding: '0.75rem 1.5rem',
                background: mainTab === 'pdf' ? 'var(--surface-bg)' : 'transparent',
                border: 'none',
                borderTop: mainTab === 'pdf' ? '2px solid var(--color-primary-500)' : '2px solid transparent',
                borderRight: '1px solid var(--surface-border)',
                color: mainTab === 'pdf' ? 'var(--text-primary)' : 'var(--text-muted)',
                fontWeight: mainTab === 'pdf' ? 600 : 400,
                cursor: 'pointer',
                fontSize: '0.85rem'
              }}
            >
              <CheckIcon sx={{ fontSize: 16, verticalAlign: 'middle', marginRight: '6px' }} />
              PDF Preview
            </button>
          </div>

          <PanelGroup direction="vertical">
            <Panel defaultSize={showLog ? 70 : 100} minSize={30}>
              <div style={{ width: '100%', height: '100%', position: 'relative' }}>
                
                {/* Editor Content */}
                <div style={{ display: mainTab === 'editor' ? 'block' : 'none', width: '100%', height: '100%' }}>
                  {diffMode ? (
                    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
                      <div style={{ padding: '0.5rem 1rem', background: 'rgba(99, 102, 241, 0.1)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                        <span style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--color-primary-300)' }}>Review AI Proposed Changes</span>
                        <div style={{ display: 'flex', gap: '0.5rem' }}>
                          <button onClick={() => { setLatexContent(proposedContent); setDiffMode(false); setProposedContent(''); setSaved(false); }} className="btn btn-primary" style={{ padding: '0.2rem 0.5rem', fontSize: '0.75rem' }}>Accept</button>
                          <button onClick={() => { setDiffMode(false); setProposedContent(''); }} className="btn btn-secondary" style={{ padding: '0.2rem 0.5rem', fontSize: '0.75rem' }}>Reject</button>
                        </div>
                      </div>
                      <DiffEditor height="100%" language="latex" theme={theme === 'dark' ? 'vs-dark' : 'light'} original={latexContent} modified={proposedContent} options={{ fontSize: 14, fontFamily: "'JetBrains Mono', 'Fira Code', monospace", minimap: { enabled: false }, wordWrap: 'on', renderSideBySide: false, readOnly: true }} />
                    </div>
                  ) : (
                    <Editor height="100%" language="latex" theme={theme === 'dark' ? 'vs-dark' : 'light'} value={latexContent} onChange={handleEditorChange} onMount={(editor) => { editorRef.current = editor; editor.onDidChangeCursorSelection((e) => { const selection = editor.getModel().getValueInRange(e.selection); setEditorSelectedText(selection || ''); }); }} options={{ fontSize: 14, fontFamily: "'JetBrains Mono', 'Fira Code', monospace", minimap: { enabled: true }, wordWrap: 'on', lineNumbers: 'on', smoothScrolling: true, padding: { top: 16 } }} />
                  )}
                </div>

                {/* PDF Content */}
                <div style={{ display: mainTab === 'pdf' ? 'block' : 'none', width: '100%', height: '100%', background: '#525659' }}>
                  {pdfPath ? (
                    <iframe key={pdfKey} src={`/api/v1/latex/pdf?path=${encodeURIComponent(pdfPath)}`} style={{ width: '100%', height: '100%', border: 'none' }} title="PDF Preview" />
                  ) : (
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%', color: '#aaa' }}>
                      No PDF generated yet. Click "Compile" to generate.
                    </div>
                  )}
                </div>
              </div>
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
"""
    content = content[:start_idx] + new_render + content[end_idx + len(old_render_end):]

    with open('/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/frontend/src/pages/LatexEditorPage.jsx', 'w') as f:
        f.write(content)
