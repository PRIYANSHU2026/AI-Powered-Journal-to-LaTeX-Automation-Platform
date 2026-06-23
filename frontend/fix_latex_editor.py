import re

with open('/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/frontend/src/pages/LatexEditorPage.jsx', 'r') as f:
    content = f.read()

# Add import
import_panel = "import { Panel, PanelGroup, PanelResizeHandle } from 'react-resizable-panels';\n"
if "react-resizable-panels" not in content:
    content = content.replace("import Editor, { DiffEditor } from '@monaco-editor/react';", import_panel + "import Editor, { DiffEditor } from '@monaco-editor/react';")

# Find the block from line 476 to 632
start_marker = "{/* Monaco Editor / Diff Editor */}"
end_marker = "{/* AI Chat Panel */}"

start_idx = content.find(start_marker)
end_idx = content.find(end_marker)

new_layout = """{/* Main Editor Area with 3 Sections */}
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
                
                {pdfPath && (
                  <>
                    <PanelResizeHandle style={{ width: '4px', background: 'var(--surface-border)', cursor: 'col-resize', transition: 'background 0.2s' }} />
                    
                    {/* Right: PDF Preview */}
                    <Panel defaultSize={50} minSize={20}>
                      <div style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column', background: '#525659' }}>
                        <div style={{ padding: '0.5rem 1rem', background: 'var(--surface-card)', borderBottom: '1px solid var(--surface-border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                          <span style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--text-primary)' }}>
                            <CheckIcon sx={{ fontSize: 16, verticalAlign: 'middle', marginRight: '6px' }} />
                            PDF Preview
                          </span>
                          <button onClick={() => setPdfPath(null)} className="btn btn-icon btn-secondary" style={{ fontSize: '0.75rem' }} title="Close preview">
                            ✕
                          </button>
                        </div>
                        <div style={{ flex: 1, overflow: 'hidden' }}>
                          <iframe key={pdfKey} src={`/api/v1/latex/pdf?path=${encodeURIComponent(pdfPath)}`} style={{ width: '100%', height: '100%', border: 'none' }} title="PDF Preview" />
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
"""

if start_idx != -1 and end_idx != -1:
    content = content[:start_idx] + new_layout + content[end_idx + len(end_marker):]
    with open('/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/frontend/src/pages/LatexEditorPage.jsx', 'w') as f:
        f.write(content)
    print("Updated layout successfully")
else:
    print("Could not find markers")
    print(f"start: {start_idx}, end: {end_idx}")

