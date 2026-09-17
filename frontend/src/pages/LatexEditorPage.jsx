import { useState, useEffect, useRef, useCallback } from 'react';
import { useSearchParams, useNavigate } from 'react-router-dom';
import toast from 'react-hot-toast';
import { Panel, Group as PanelGroup, Separator as PanelResizeHandle } from 'react-resizable-panels';
import Editor, { DiffEditor } from '@monaco-editor/react';
import { latexAPI, projectsAPI } from '../api/client';
import { useTheme } from '../contexts/ThemeContext';
import { detectEnvironment, findNearestSectionHeading } from '../utils/latexStructure';
import VisualEditor from '../components/visual-editor/VisualEditor';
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
import FullscreenIcon from '@mui/icons-material/Fullscreen';
import FullscreenExitIcon from '@mui/icons-material/FullscreenExit';
import ReviewClassification from './ReviewClassification';
import AIChatPanel from '../components/AIChatPanel';
import { registerLatexLanguage, markersFromCompileLog } from '../utils/latexMonaco';

const _escapeRegExp = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

// Must match GENERATION_COMPLETE_SENTINEL in backend/app/api/v1/latex.py
// exactly — its presence is the only reliable signal that /generate/stream
// sent the FULL document rather than being cut short mid-stream by a
// proxy/timeout/dropped connection.
const GENERATION_COMPLETE_SENTINEL = '\n% ---AUTOLATEX-GENERATION-COMPLETE---';
// Must match GENERATION_FAILED_SENTINEL in backend/app/api/v1/latex.py
const GENERATION_FAILED_SENTINEL = '\n% ---AUTOLATEX-GENERATION-FAILED---';

/**
 * Locate the AI's "old" excerpt inside the live editor content.
 *
 * Local/quantized models are unreliable at reproducing text
 * character-for-character, so requiring a byte-exact match (the previous
 * behavior) made most edits fail outright even when the model clearly
 * identified the right spot. This tries three tiers, each strictly safer
 * than guessing blindly:
 *   1. Exact match.
 *   2. Whitespace-normalized match — every non-whitespace character must
 *      still match exactly; this only tolerates the model collapsing the
 *      source's newlines/indentation into single spaces (the single most
 *      common transcription drift), so it can't land on the wrong text.
 *   3. Fuzzy best-match via trigram similarity — a conservative safety net
 *      for a word or two of paraphrasing. Requires both a high absolute
 *      similarity AND a clear margin over the next-best candidate, so an
 *      ambiguous or weak match is refused rather than guessed at.
 * Returns null if nothing safe enough was found.
 */
function _tokenize(text) {
  const tokens = [];
  const re = /\S+/g;
  let m;
  while ((m = re.exec(text)) !== null) {
    tokens.push({ text: m[0], start: m.index, end: m.index + m[0].length });
  }
  return tokens;
}

function _trigramSet(s) {
  const set = new Set();
  for (let i = 0; i < s.length - 2; i++) set.add(s.slice(i, i + 3));
  return set;
}

function findEditAnchor(fullText, oldText) {
  if (!oldText) return null;

  const exactIdx = fullText.indexOf(oldText);
  if (exactIdx !== -1) {
    return { start: exactIdx, end: exactIdx + oldText.length, fuzzy: false };
  }

  const words = oldText.trim().split(/\s+/).filter(Boolean).map(_escapeRegExp);
  if (words.length > 0) {
    try {
      const re = new RegExp(words.join('\\s+'));
      const m = fullText.match(re);
      if (m && typeof m.index === 'number') {
        return { start: m.index, end: m.index + m[0].length, fuzzy: false };
      }
    } catch {
      // Pattern too large/pathological — fall through to fuzzy search.
    }
  }

  // Fuzzy tier: search token-aligned windows (never splits a word or a
  // LaTeX command like \end{abstract} in half, unlike a raw character
  // sliding window) for the best trigram-similarity match to the target.
  const targetTokens = oldText.trim().split(/\s+/).filter(Boolean);
  if (targetTokens.length < 4) return null; // too short to fuzzy-match safely

  const fullTokens = _tokenize(fullText);
  const targetTri = _trigramSet(targetTokens.join(' ').toLowerCase());

  const N = targetTokens.length;
  const lenVariants = [...new Set([N, Math.max(1, N - 1), N + 1, Math.max(1, Math.round(N * 0.85)), Math.round(N * 1.15)])];
  // Coarsen the search step on very large documents to keep this bounded —
  // exact/whitespace-normalized matches above already cover the common case,
  // so this fuzzy tier only needs to be a "best effort" last resort.
  const outerStep = fullTokens.length > 4000 ? 3 : fullTokens.length > 1500 ? 2 : 1;

  const candidates = [];
  let best = null;
  for (const winLen of lenVariants) {
    for (let i = 0; i + winLen <= fullTokens.length; i += outerStep) {
      const windowTokens = fullTokens.slice(i, i + winLen);
      const candTri = _trigramSet(windowTokens.map(t => t.text).join(' ').toLowerCase());
      let intersection = 0;
      for (const g of candTri) if (targetTri.has(g)) intersection++;
      const union = targetTri.size + candTri.size - intersection;
      const score = union === 0 ? 0 : intersection / union;
      const cand = { score, tokenStart: i, tokenEnd: i + winLen, start: windowTokens[0].start, end: windowTokens[windowTokens.length - 1].end };
      candidates.push(cand);
      if (!best || score > best.score) best = cand;
    }
  }
  if (!best) return null;

  // Ambiguity guard: compare the winner against the best-scoring candidate
  // that does NOT overlap its token range. Nearby/overlapping windows are
  // near-duplicates of the same match (off by a token or two) and always
  // score almost as high, so including them here would make every match
  // look "ambiguous" even when it's the only real candidate.
  let secondScore = 0;
  for (const c of candidates) {
    const overlaps = c.tokenStart < best.tokenEnd && c.tokenEnd > best.tokenStart;
    if (!overlaps && c.score > secondScore) secondScore = c.score;
  }

  const CONFIDENT_THRESHOLD = 0.6;
  const MARGIN = 0.15;
  if (best.score >= CONFIDENT_THRESHOLD && best.score - secondScore >= MARGIN) {
    return { start: best.start, end: best.end, fuzzy: true };
  }

  return null;
}

/**
 * Like findEditAnchor, but the search space is restricted to wherever
 * `scopedText` currently is in `fullText` — never the rest of the document.
 * This is what makes "never modify content outside the selected boundary"
 * an enforced guarantee for a right-click scoped action, rather than just a
 * prompt instruction the model might not follow: even a confident fuzzy
 * match is only ever accepted if it falls entirely within the scope.
 */
function findScopedEditAnchor(fullText, oldText, scopedText) {
  if (!scopedText) return null;
  const scopeStart = fullText.indexOf(scopedText);
  if (scopeStart === -1) return null; // the scoped text has moved/changed since it was selected
  const scopeEnd = scopeStart + scopedText.length;

  const local = findEditAnchor(fullText.slice(scopeStart, scopeEnd), oldText);
  if (!local) return null;
  return { start: scopeStart + local.start, end: scopeStart + local.end, fuzzy: local.fuzzy };
}

export default function LatexEditorPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const projectId = searchParams.get('project');
  const [latexContent, setLatexContent] = useState('% Welcome to AutoLaTeX Editor\n% Start typing or generate LaTeX from your uploaded documents\n\n\\documentclass[conference]{IEEEtran}\n\\usepackage{graphicx}\n\\usepackage{amsmath}\n\\usepackage{booktabs}\n\\usepackage{hyperref}\n\n\\title{Your Research Paper Title}\n\\author{Author Name}\n\n\\begin{document}\n\\maketitle\n\n\\begin{abstract}\nYour abstract goes here.\n\\end{abstract}\n\n\\section{Introduction}\nStart writing your introduction...\n\n\\end{document}');
  const [compiling, setCompiling] = useState(false);
  const [autoCompile, setAutoCompile] = useState(false);
  const autoCompileTimerRef = useRef(null);
  const [generating, setGenerating] = useState(false);
  const [compileLog, setCompileLog] = useState('');
  const [showLog, setShowLog] = useState(false);
  const [saved, setSaved] = useState(true);
  const { theme } = useTheme();
  const saveTimerRef = useRef(null);
  const [projectData, setProjectData] = useState(null);
  const [showSidebar, setShowSidebar] = useState(true);
  const [editorMaximized, setEditorMaximized] = useState(false);
  const [sidebarTab, setSidebarTab] = useState('review'); // 'review' | 'sources' | 'template'
  const [pdfPath, setPdfPath] = useState(null);
  const [pdfKey, setPdfKey] = useState(Date.now());
  const [activePreview, setActivePreview] = useState(null);
  const [drafts, setDrafts] = useState([]);
  const [ollamaModels, setOllamaModels] = useState(null);
  const [selectedModel, setSelectedModel] = useState('');
  const [showChat, setShowChat] = useState(false);
  const [editorSelectedText, setEditorSelectedText] = useState('');
  const [pendingChatAction, setPendingChatAction] = useState(null);
  const [diffMode, setDiffMode] = useState(false);
  const [proposedContent, setProposedContent] = useState('');
  const [pendingEdit, setPendingEdit] = useState(null); // { start, end, text } — offsets for executeEdits, undo-preserving
  const editorRef = useRef(null);
  const monacoRef = useRef(null);
  const [templateCode, setTemplateCode] = useState('');
  const [editorSection, setEditorSection] = useState(null);
  const [editorEnvironment, setEditorEnvironment] = useState(null);
  const [modelProfiles, setModelProfiles] = useState(null);
  const [editorMode, setEditorMode] = useState('code'); // 'code' | 'visual'
  const [citationStyles, setCitationStyles] = useState([]);
  const [citationStyleId, setCitationStyleId] = useState('ieee');
  // Whether the user has actually touched the citation style selector this
  // session -- 'ieee' is citationStyleId's default value regardless, so
  // this is what tells Generate/AI Generate whether to send a
  // citation_style_id at all. Style-aware generation costs a real (DOI
  // lookup) network round trip per reference, so it should only run when
  // someone actually asked for it -- not on every single generate click
  // just because the dropdown always has SOME value selected.
  const [styleTouched, setStyleTouched] = useState(false);
  const [reformattingRefs, setReformattingRefs] = useState(false);
  // Real, individually-correct BibTeX entries for the current document's
  // references -- only populated by handleGenerate (the /fill-template
  // JSON response), since handleAIGenerate is a raw text stream with no
  // room for a second field. Stays empty until a style-aware generation
  // has actually run at least once.
  const [bibtexContent, setBibtexContent] = useState('');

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

  // Auto-save with debounce.
  // Never fires while a generation is streaming: setLatexContent is called
  // on EVERY chunk, so a debounce that ignored `generating` happily
  // persisted a half-arrived document — and, on the final chunk, the
  // GENERATION_COMPLETE_SENTINEL too, before the post-stream cleanup below
  // had a chance to strip it (confirmed: saved drafts in the database end
  // with "\end{document}\n\n% ---AUTOLATEX-GENERATION-COMPLETE---").
  useEffect(() => {
    if (saveTimerRef.current) clearTimeout(saveTimerRef.current);
    if (generating) return;
    saveTimerRef.current = setTimeout(() => {
      if (!saved && projectId) {
        handleSave();
      }
    }, 5000);
    return () => clearTimeout(saveTimerRef.current);
  }, [latexContent, generating]);

  // Live preview: opt-in (see the "Auto-compile" toggle) since each run is
  // a real tectonic/pdflatex compile, not free -- on for someone who wants
  // to see the PDF track their edits, off by default so it never runs
  // without being asked. Longer idle window than auto-save (5s) so it
  // doesn't fire on every short pause while still typing a sentence.
  useEffect(() => {
    if (autoCompileTimerRef.current) clearTimeout(autoCompileTimerRef.current);
    if (!autoCompile || !latexContent.trim()) return;
    // Never auto-compile a document that is still streaming in. Generation
    // updates latexContent chunk by chunk, and a lightweight model pauses
    // between sections for longer than this debounce — so the timer fired
    // on a PARTIAL document and sent it to /compile, where the Validation
    // Gate correctly found content missing and reported it as "the AI
    // missed some content". References go to zero first in that state
    // because the bibliography is the last thing to arrive.
    if (generating) return;
    autoCompileTimerRef.current = setTimeout(() => {
      if (!compiling) handleCompile();
    }, 2500);
    return () => clearTimeout(autoCompileTimerRef.current);
  }, [latexContent, autoCompile, generating]);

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

      latexAPI.getModelProfiles()
        .then(res => {
          if (res.data?.available) setModelProfiles(res.data.profiles);
        })
        .catch(err => console.error('Model profile detection failed:', err));

      latexAPI.getCitationStyles()
        .then(res => setCitationStyles(res.data?.styles || []))
        .catch(err => console.error('Failed to load citation styles:', err));
    }
  }, [projectId]);

  // Pre-select a sensible default style for a custom template by sniffing
  // its \bibliographystyle{...} declaration -- mirrors
  // csl_formatter.BIBSTYLE_HINTS/detect_default_style on the backend.
  // Only changes which option is pre-selected in the dropdown; reformatting
  // itself only ever runs from an explicit onChange, so this can't
  // surprise the user with an unrequested edit.
  useEffect(() => {
    const m = /\\bibliographystyle\{([^}]+)\}/.exec(templateCode || '');
    if (!m) return;
    const hint = m[1].trim().toLowerCase();
    const BIBSTYLE_HINTS = {
      ieeetran: 'ieee', ieee: 'ieee', unsrt: 'ieee', plain: 'ieee',
      apalike: 'apa', apacite: 'apa',
      acm: 'acm', acmart: 'acm',
      naturemag: 'nature',
      achemso: 'acs',
      vancouver: 'springer-vancouver',
      spbasic: 'springer-basic-author-date',
      spphys: 'springer-vancouver',
      unsrtnat: 'iop-numeric',
    };
    if (BIBSTYLE_HINTS[hint]) setCitationStyleId(BIBSTYLE_HINTS[hint]);
  }, [templateCode]);

  const handleEditorChange = (value) => {
    setLatexContent(value || '');
    setSaved(false);
  };

  // Right-click "AI: ... Selection" actions — each fires (or opens) a chat
  // request strictly scoped to whatever text is currently selected. Explain/
  // Fix/Improve are well-defined asks and fire immediately; Edit/Generate
  // are open-ended (edit/generate *what*?), so they just open the panel in
  // the right mode with the selection captured, and focus the input for the
  // user to say what they want.
  const handleEditorMount = (editor, monaco) => {
    editorRef.current = editor;
    monacoRef.current = monaco;
    registerLatexLanguage(monaco);
    monaco.editor.setModelLanguage(editor.getModel(), 'latex');
    editor.onDidChangeCursorSelection((e) => {
      const model = editor.getModel();
      const selection = model.getValueInRange(e.selection);
      setEditorSelectedText(selection || '');
      const fullText = model.getValue();
      const offset = model.getOffsetAt(e.selection.getStartPosition());
      setEditorSection(findNearestSectionHeading(fullText, offset));
      setEditorEnvironment(detectEnvironment(fullText, offset));
    });

    const fireScopedAction = (mode, autoSend, message) => (ed) => {
      const model = ed.getModel();
      const edSelection = ed.getSelection();
      const sel = model.getValueInRange(edSelection);
      if (!sel || !sel.trim()) return;
      const fullText = model.getValue();
      const offset = model.getOffsetAt(edSelection.getStartPosition());
      const section = findNearestSectionHeading(fullText, offset);
      const environment = detectEnvironment(fullText, offset);
      setShowChat(true);
      setPendingChatAction({ mode, autoSend, text: sel, message: message || '', nonce: Date.now(), section, environment });
    };

    editor.addAction({
      id: 'ai-explain-selection',
      label: 'AI: Explain Selection',
      contextMenuGroupId: '9_ai_actions',
      contextMenuOrder: 1,
      precondition: 'editorHasSelection',
      run: fireScopedAction('explain', true, 'Explain the selected text clearly.'),
    });
    editor.addAction({
      id: 'ai-improve-selection',
      label: 'AI: Improve Selection',
      contextMenuGroupId: '9_ai_actions',
      contextMenuOrder: 2,
      precondition: 'editorHasSelection',
      run: fireScopedAction('edit', true, 'Improve the selected text for clarity, flow, and academic tone, without changing its technical meaning or introducing new information.'),
    });
    editor.addAction({
      id: 'ai-fix-selection',
      label: 'AI: Fix Selection',
      contextMenuGroupId: '9_ai_actions',
      contextMenuOrder: 3,
      precondition: 'editorHasSelection',
      run: fireScopedAction('fix', true, 'Fix any LaTeX syntax or compilation errors in the selected text.'),
    });
    editor.addAction({
      id: 'ai-rewrite-selection',
      label: 'AI: Rewrite Selection',
      contextMenuGroupId: '9_ai_actions',
      contextMenuOrder: 4,
      precondition: 'editorHasSelection',
      run: fireScopedAction('edit', true, 'Rewrite the selected text entirely while preserving its core meaning and technical content.'),
    });
    editor.addAction({
      id: 'ai-refactor-selection',
      label: 'AI: Refactor Selection',
      contextMenuGroupId: '9_ai_actions',
      contextMenuOrder: 5,
      precondition: 'editorHasSelection',
      run: fireScopedAction('edit', true, 'Refactor the selected LaTeX for cleaner structure and syntax, without changing its rendered meaning or content.'),
    });
    editor.addAction({
      id: 'ai-edit-selection',
      label: 'AI: Edit Selection...',
      contextMenuGroupId: '9_ai_actions',
      contextMenuOrder: 6,
      precondition: 'editorHasSelection',
      run: fireScopedAction('edit', false),
    });
    editor.addAction({
      id: 'ai-generate-selection',
      label: 'AI: Generate From Selection...',
      contextMenuGroupId: '9_ai_actions',
      contextMenuOrder: 7,
      precondition: 'editorHasSelection',
      run: fireScopedAction('generate', false),
    });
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
        citation_style_id: styleTouched ? citationStyleId : null,
      });

      if (res.data.latex_content) {
        setLatexContent(res.data.latex_content);
        setBibtexContent(res.data.bibtex_content || '');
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
            citation_style_id: styleTouched ? citationStyleId : null,
          }
        })
      });

      if (!response.ok) {
        throw new Error(`Server error: ${response.status}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      const initialLogPrefix = `Using Ollama (${selectedModel || 'default'}) to format sections and fill template...\n\n`;
      // Must match the exact text /generate/stream yields right before the
      // real LaTeX ("% DONE — streaming LaTeX code below:\n\n", em dash).
      const DONE_MARKER = '% DONE — streaming LaTeX code below:\n\n';
      let fullContent = '';
      let latexStarted = false;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        const chunk = decoder.decode(value, { stream: true });
        fullContent += chunk;

        // Recomputed from the FULL accumulated text every iteration, not
        // by testing whether THIS chunk contains the marker and then
        // appending the whole chunk to whichever side "won" — a network
        // read boundary has no reason to line up with the marker, so a
        // chunk straddling it (progress text like a trailing "✅" before
        // "% DONE" on one side, real LaTeX after it on the other, both in
        // the same read()) previously let that leftover progress text leak
        // into latexContent and get sent to /compile as if it were part
        // of the document — exactly what a stray "✅ character can't
        // encode" crash further downstream was actually a symptom of.
        const doneIdx = fullContent.indexOf(DONE_MARKER);
        if (doneIdx === -1) {
          setCompileLog(initialLogPrefix + fullContent);
        } else {
          latexStarted = true;
          setCompileLog(initialLogPrefix + fullContent.slice(0, doneIdx + DONE_MARKER.length));
          setLatexContent(fullContent.slice(doneIdx + DONE_MARKER.length));
        }
      }

      // A multi-minute, several-sequential-Ollama-call generation can be
      // cut short mid-stream by a proxy/timeout/dropped connection with no
      // visible error — the reader loop above still exits via `done`
      // either way. GENERATION_COMPLETE_SENTINEL is only ever emitted by
      // the backend after the FULL latex_code has been sent, so its
      // absence is the actual signal that something got truncated —
      // trusting "the stream ended" alone is exactly what let a partial
      // document reach /compile and fail the Validation Gate looking like
      // "the AI dropped content" rather than "the response never fully arrived".
      const complete = fullContent.includes(GENERATION_COMPLETE_SENTINEL);
      const failed = fullContent.includes(GENERATION_FAILED_SENTINEL);
      // The backend reached a point it couldn't recover from and said so
      // explicitly. Check this BEFORE the success path: a failure emitted
      // after the last progress line otherwise looked identical to success.
      if (failed) {
        setLatexContent('');
        setCompileLog(prev => prev + '\n\n❌ AI Generation failed before producing a document — see the error above. Nothing was written to the editor. Try again, or use "Fill Template" for an instant, non-AI version.');
        setGenerating(false);
        return;
      }
      // The DONE marker can arrive with nothing after it (see the backend's
      // empty-document guard). That used to report success over an empty
      // editor, with the real failure only surfacing at compile time as
      // "No LaTeX content provided".
      const producedContent = latexStarted &&
        fullContent.slice(fullContent.indexOf(DONE_MARKER) + DONE_MARKER.length)
          .split(GENERATION_COMPLETE_SENTINEL).join('').trim().length > 0;
      if (complete && latexStarted && !producedContent) {
        setLatexContent('');
        setCompileLog(prev => prev + '\n\n❌ AI Generation finished but produced an empty document — nothing was written to the editor. Try again, or use "Fill Template" for an instant, non-AI version.');
        setGenerating(false);
        return;
      }
      if (complete && latexStarted) {
        setLatexContent(prev => prev.split(GENERATION_COMPLETE_SENTINEL).join(''));
        setCompileLog(prev => prev + '\n\n✅ AI Generation completed! Sections formatted and assembled into template.\nYou can now compile to PDF.');
      } else if (latexStarted) {
        setCompileLog(prev => prev + '\n\n⚠️ Generation was interrupted before it finished (the connection may have dropped or timed out partway through) — the content shown is likely missing sections, figures, or tables. Please try again, or use "Fill Template" for an instant, complete (non-AI) version.');
        setSaved(false);
      } else {
        setCompileLog(prev => prev + '\n\n❌ AI Generation did not complete — see the messages above for details.');
      }

    } catch (err) {
      console.error('AI Generation failed:', err);
      setCompileLog(prev => prev + '\n\n❌ AI Generation failed: ' + err.message);
    } finally {
      setGenerating(false);
    }
  };

  const handleCompile = async () => {
    // Compiling mid-generation sends a half-arrived document: the Validation
    // Gate then reports missing sections/figures/references that were simply
    // still streaming in, which reads as "the AI missed content" when nothing
    // was actually lost. Refuse rather than produce that misleading failure.
    if (generating) {
      setShowLog(true);
      setCompileLog('⏳ Still generating — the document is only partly written so far.\nWait for "AI Generation completed!" above, then compile.');
      return;
    }
    setCompiling(true);
    setCompileLog('');
    try {
      const res = await latexAPI.compile({
        project_id: projectId || 'temp',
        // Defence in depth: the stream terminator must never reach the
        // compiler or the saved document, even if a code path set
        // latexContent without going through the post-stream cleanup.
        latex_content: latexContent.split(GENERATION_COMPLETE_SENTINEL).join(''),
      });
      // Clear any error squiggles from a previous failed compile before
      // interpreting this result -- a clean success must leave none behind,
      // and a fresh failure should show ONLY this run's lines, not a
      // mixture with a prior attempt's.
      if (editorRef.current && monacoRef.current) {
        monacoRef.current.editor.setModelMarkers(editorRef.current.getModel(), 'latex-compile', []);
      }

      if (res.data.success) {
        if (res.data.fallback_used) {
          // The full document (still the user's real, selected template --
          // never swapped) had a fatal error; one or more sections had to
          // be dropped to get any PDF at all. Must read distinctly from a
          // clean success: this PDF is missing real content.
          setCompileLog(
            '⚠️ Compiled with sections omitted.\n' +
            (res.data.warnings?.join('\n') || '') +
            '\n\nThis is still your real template -- just missing the section(s) above. ' +
            'Fix the LaTeX in that section and recompile to get the complete document.'
          );
          if (editorRef.current && monacoRef.current) {
            const markers = markersFromCompileLog(monacoRef.current, res.data.log, res.data.errors);
            monacoRef.current.editor.setModelMarkers(editorRef.current.getModel(), 'latex-compile', markers);
          }
        } else {
          setCompileLog('✅ Compilation successful!\nPDF generated.');
        }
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
        if (editorRef.current && monacoRef.current) {
          const markers = markersFromCompileLog(monacoRef.current, res.data.log, res.data.errors);
          monacoRef.current.editor.setModelMarkers(editorRef.current.getModel(), 'latex-compile', markers);
        }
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

  const handleDownloadBib = () => {
    if (!bibtexContent) return;
    const blob = new Blob([bibtexContent], { type: 'application/x-bibtex' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'references.bib';
    a.click();
    URL.revokeObjectURL(url);
  };

  // Applies the staged AI proposal as a real Monaco edit operation
  // (executeEdits) instead of replacing the whole document value — this is
  // what makes Ctrl+Z undo exactly this change and nothing else, and lets
  // the cursor land at the edited content instead of wherever it happened
  // to be. Falls back to a full-content replace only if pendingEdit
  // couldn't be computed for some reason (e.g. a proposal shape onApplyEdit
  // didn't recognize) — that path can't offer undo-preservation, so it's a
  // safety net, not the common case.
  const handleAcceptDiff = () => {
    if (pendingEdit && editorRef.current && monacoRef.current) {
      const editor = editorRef.current;
      const model = editor.getModel();
      const monaco = monacoRef.current;
      const startPos = model.getPositionAt(pendingEdit.start);
      const endPos = model.getPositionAt(pendingEdit.end);
      editor.executeEdits('ai-agent', [{
        range: new monaco.Range(startPos.lineNumber, startPos.column, endPos.lineNumber, endPos.column),
        text: pendingEdit.text,
      }]);
      // Computed AFTER executeEdits — pendingEdit.start + text.length is a
      // POST-edit offset, and model reflects the new content by now
      // (executeEdits mutates synchronously). Resolving it against the
      // pre-edit model would land mid-string whenever the replacement's
      // length differs from what it replaced, which is nearly every edit.
      const newEndPos = model.getPositionAt(pendingEdit.start + pendingEdit.text.length);
      editor.setSelection(new monaco.Selection(startPos.lineNumber, startPos.column, newEndPos.lineNumber, newEndPos.column));
      editor.revealPositionInCenterIfOutsideViewport(newEndPos);
      editor.focus();
    } else if (proposedContent) {
      setLatexContent(proposedContent);
      setSaved(false); // this fallback bypasses handleEditorChange, so setSaved must be explicit
    }
    setDiffMode(false);
    setProposedContent('');
    setPendingEdit(null);
  };

  const handleRejectDiff = () => {
    setDiffMode(false);
    setProposedContent('');
    setPendingEdit(null);
  };

  // Cheap client-side existence check only (avoids a round trip when
  // there's obviously nothing to restyle yet) -- the actual restyle now
  // sends and receives the WHOLE document, not just this span, since it
  // also needs to find and convert \cite{...} markers scattered anywhere
  // in the body (see handleReformatReferences).
  const findBibliographyBlock = (text) => {
    const m = /\\begin\{thebibliography\}(?:\{[^}]*\})?([\s\S]*?)\\end\{thebibliography\}/.exec(text);
    if (!m) return null;
    const prefixLen = m[0].length - m[1].length - '\\end{thebibliography}'.length;
    const start = m.index + prefixLen;
    return { start, end: start + m[1].length, text: m[1] };
  };

  // Restyles the CURRENT document's bibliography AND every existing
  // \cite{...} marker to match the selected style (a diff to accept or
  // reject) -- the full treatment, matching what a fresh style-aware
  // Generate/AI Generate would produce, not just re-rendering bibliography
  // text in place. Works for whatever template produced the document
  // (built-in or custom): the backend operates on the \begin{
  // thebibliography}/\cite{} text itself, not anything template-specific.
  // Deliberately a separate, explicit action from selecting a style in
  // the dropdown below: the dropdown's selection also determines the
  // style used the NEXT time Generate/AI Generate runs (see
  // styleTouched/citationStyleId), so firing this on every dropdown
  // change would be surprising -- e.g. picking a style before ever
  // generating anything would immediately pop the "no bibliography
  // found" alert below for no reason the user asked for.
  const handleReformatReferences = async () => {
    if (!findBibliographyBlock(latexContent)) {
      alert('No \\begin{thebibliography}...\\end{thebibliography} block found in the current document yet — generate or add references first.');
      return;
    }
    setReformattingRefs(true);
    try {
      const res = await latexAPI.restyleDocument({ latex_content: latexContent, style_id: citationStyleId });
      const newContent = res.data.latex_content;
      setPendingEdit({ start: 0, end: latexContent.length, text: newContent });
      setProposedContent(newContent);
      setDiffMode(true);
    } catch (err) {
      alert('Failed to restyle document: ' + (err?.response?.data?.detail || err.message));
    } finally {
      setReformattingRefs(false);
    }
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
        <button onClick={() => setShowSidebar(!showSidebar)} disabled={editorMaximized} className="btn btn-secondary" style={{ fontSize: '0.8rem', marginRight: '0.5rem' }} title={editorMaximized ? 'Restore the editor first to toggle sources' : undefined}>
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
        <label
          title="Automatically recompile 2.5s after you stop typing"
          style={{ display: 'flex', alignItems: 'center', gap: '0.35rem', fontSize: '0.75rem', color: 'var(--text-secondary)', cursor: 'pointer', userSelect: 'none' }}
        >
          <input type="checkbox" checked={autoCompile} onChange={(e) => setAutoCompile(e.target.checked)} style={{ cursor: 'pointer' }} />
          Live preview
        </label>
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
        {bibtexContent && (
          <button
            onClick={handleDownloadBib}
            className="btn btn-secondary"
            style={{ fontSize: '0.8rem' }}
            title="Real, individually-correct BibTeX entries for every reference in this document"
          >
            <DownloadIcon fontSize="small" /> Download .bib
          </button>
        )}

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
        {showSidebar && !editorMaximized && (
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
                        <div key={doc.id} onClick={() => setActivePreview({ type: 'document', title: doc.original_filename || doc.filename, content: doc.content_text, path: doc.file_path })} style={{ cursor: 'pointer', marginBottom: '1rem', background: 'var(--surface-card)', padding: '0.75rem', borderRadius: 'var(--radius-sm)', border: '1px solid var(--surface-border)', transition: 'border-color 0.2s' }} onMouseEnter={e => e.currentTarget.style.borderColor = 'var(--color-primary-500)'} onMouseLeave={e => e.currentTarget.style.borderColor = 'var(--surface-border)'}>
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
                <Panel defaultSize={(pdfPath && !editorMaximized) ? 50 : 100} minSize={20}>
                  <div style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column', borderRight: (pdfPath && !editorMaximized) ? '1px solid var(--surface-border)' : 'none' }}>
                    <div style={{ padding: '0.5rem 1rem', background: 'var(--surface-card)', borderBottom: '1px solid var(--surface-border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--text-primary)' }}>
                        <CodeIcon sx={{ fontSize: 16, verticalAlign: 'middle', marginRight: '6px' }} />
                        LaTeX Source
                      </span>
                      <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
                        {!diffMode && citationStyles.length > 0 && (
                          <>
                            <select
                              value={citationStyleId}
                              disabled={reformattingRefs}
                              onChange={(e) => { setCitationStyleId(e.target.value); setStyleTouched(true); }}
                              title="Citation style used the next time you Generate/AI Generate — sorts the bibliography and, for author-date styles (APA, Chicago...), renders in-text citations as '(Author, Year)' instead of [N]"
                              style={{ fontSize: '0.72rem', padding: '0.15rem 0.4rem', border: '1px solid var(--surface-border)', borderRadius: 'var(--radius-sm)', background: 'var(--surface-card)', color: 'var(--text-primary)', cursor: reformattingRefs ? 'wait' : 'pointer' }}
                            >
                              {citationStyles.map((s) => (
                                <option key={s.id} value={s.id}>{s.label}</option>
                              ))}
                            </select>
                            <button
                              onClick={handleReformatReferences}
                              disabled={reformattingRefs}
                              className="btn btn-secondary"
                              title="Restyle the CURRENT document's bibliography AND every existing in-text citation to match the selected style — opens as a diff you can accept or reject"
                              style={{ fontSize: '0.72rem', padding: '0.15rem 0.5rem', cursor: reformattingRefs ? 'wait' : 'pointer' }}
                            >
                              {reformattingRefs ? 'Restyling…' : 'Restyle'}
                            </button>
                          </>
                        )}
                        {!diffMode && (
                          <div style={{ display: 'flex', border: '1px solid var(--surface-border)', borderRadius: 'var(--radius-sm)', overflow: 'hidden' }}>
                            <button
                              onClick={() => setEditorMode('code')}
                              style={{ padding: '0.15rem 0.6rem', fontSize: '0.72rem', border: 'none', cursor: 'pointer', background: editorMode === 'code' ? 'var(--color-primary-500)' : 'transparent', color: editorMode === 'code' ? '#fff' : 'var(--text-muted)', fontWeight: 600 }}
                            >
                              Code
                            </button>
                            <button
                              onClick={() => setEditorMode('visual')}
                              style={{ padding: '0.15rem 0.6rem', fontSize: '0.72rem', border: 'none', cursor: 'pointer', background: editorMode === 'visual' ? 'var(--color-primary-500)' : 'transparent', color: editorMode === 'visual' ? '#fff' : 'var(--text-muted)', fontWeight: 600 }}
                              title="Rich, formatted editing of the same LaTeX source — sections, bold/italic/underline, lists, and inline math render and edit directly. Anything else (tables, figures, equations, custom macros) shows as plain editable LaTeX."
                            >
                              Visual
                            </button>
                          </div>
                        )}
                        {diffMode && (
                          <>
                            <button onClick={handleAcceptDiff} className="btn btn-primary" style={{ padding: '0.2rem 0.5rem', fontSize: '0.75rem' }}>Accept</button>
                            <button onClick={handleRejectDiff} className="btn btn-secondary" style={{ padding: '0.2rem 0.5rem', fontSize: '0.75rem' }}>Reject</button>
                          </>
                        )}
                        <button
                          onClick={() => setEditorMaximized(m => !m)}
                          className="btn btn-icon btn-secondary"
                          style={{ padding: '0.2rem 0.4rem' }}
                          title={editorMaximized ? 'Restore split view' : 'Maximize editor (hide sources & preview)'}
                        >
                          {editorMaximized ? <FullscreenExitIcon style={{ fontSize: 16 }} /> : <FullscreenIcon style={{ fontSize: 16 }} />}
                        </button>
                      </div>
                    </div>
                    <div style={{ flex: 1, overflow: 'hidden', position: 'relative' }}>
                      {/* Both Editor and VisualEditor stay permanently
                          mounted, toggled via CSS display rather than
                          conditional rendering — @monaco-editor/react
                          disposes the model AND undo stack on unmount, and
                          TipTap/ProseMirror resets its own undo history on
                          unmount the same way, which would silently break
                          Ctrl+Z for any edit and (for Monaco) leave
                          editorRef/monacoRef pointing at a disposed instance
                          the moment Accept becomes clickable. */}
                      <div style={{ position: 'absolute', inset: 0, display: (diffMode || editorMode !== 'code') ? 'none' : 'block' }}>
                        <Editor height="100%" language="latex" theme={theme === 'dark' ? 'vs-dark' : 'light'} value={latexContent} onChange={handleEditorChange} onMount={handleEditorMount} options={{ fontSize: 14, fontFamily: "'JetBrains Mono', 'Fira Code', monospace", minimap: { enabled: true }, wordWrap: 'on', lineNumbers: 'on', smoothScrolling: true, padding: { top: 16 } }} />
                      </div>
                      <div style={{ position: 'absolute', inset: 0, display: (diffMode || editorMode !== 'visual') ? 'none' : 'block' }}>
                        <VisualEditor
                          latexContent={latexContent}
                          onChange={(newLatex) => { setLatexContent(newLatex); setSaved(false); }}
                          onScopedAction={(mode, autoSend, message, text, section, environment) => {
                            setShowChat(true);
                            setPendingChatAction({ mode, autoSend, text, message: message || '', nonce: Date.now(), section, environment });
                          }}
                        />
                      </div>
                      {diffMode && (
                        <div style={{ position: 'absolute', inset: 0 }}>
                          <DiffEditor height="100%" language="latex" theme={theme === 'dark' ? 'vs-dark' : 'light'} original={latexContent} modified={proposedContent} options={{ fontSize: 14, fontFamily: "'JetBrains Mono', 'Fira Code', monospace", minimap: { enabled: false }, wordWrap: 'on', renderSideBySide: false, readOnly: true }} />
                        </div>
                      )}
                    </div>
                  </div>
                </Panel>
                
                {activePreview && !editorMaximized && (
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
                            <iframe src={`/api/v1/latex/doc-preview?path=${encodeURIComponent(activePreview.path)}`} style={{ width: '100%', height: '100%', border: 'none', background: '#fff' }} title="Document Preview" />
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
                  {(() => {
                    const status = compileLog.startsWith('✅') ? 'success'
                      : compileLog.startsWith('⚠️') ? 'partial'
                      : compileLog.startsWith('❌') ? 'error'
                      : 'idle';
                    const accent = { success: '#3fb950', partial: '#d29922', error: '#f85149', idle: '#3c3c3c' }[status];
                    const firstLine = compileLog.split('\n')[0];
                    const rest = compileLog.split('\n').slice(1).join('\n');
                    return (
                      <div style={{ width: '100%', height: '100%', background: '#1e1e1e', color: '#d4d4d4', display: 'flex', flexDirection: 'column', borderTop: `2px solid ${accent}` }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '0.5rem 1rem', background: '#252526', borderBottom: '1px solid #3c3c3c' }}>
                          <span style={{ fontSize: '0.75rem', textTransform: 'uppercase', letterSpacing: '0.1em', fontWeight: 600 }}>Terminal - Compiler Log</span>
                          <button onClick={() => setShowLog(false)} style={{ background: 'none', border: 'none', color: '#ccc', cursor: 'pointer', fontSize: '0.8rem' }}>✕</button>
                        </div>
                        {status !== 'idle' && (
                          <div style={{ padding: '0.6rem 1rem', background: `${accent}22`, borderBottom: `1px solid ${accent}55`, color: accent, fontSize: '0.85rem', fontWeight: 600 }}>
                            {firstLine}
                          </div>
                        )}
                        <pre style={{ flex: 1, padding: '1rem', overflowY: 'auto', fontSize: '0.8rem', fontFamily: "'JetBrains Mono', monospace", margin: 0, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
                          {status !== 'idle' ? rest : (compileLog || 'Waiting for compilation...')}
                        </pre>
                      </div>
                    );
                  })()}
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
            activeSection={editorSection}
            activeEnvironment={editorEnvironment}
            modelProfile={(modelProfiles || []).find(p => p.model_name === selectedModel) || null}
            selectedModel={selectedModel}
            templateType={searchParams.get('template') || 'ieee'}
            customTemplateCode={templateCode}
            pendingAction={pendingChatAction}
            diffPending={diffMode}
            onApplyEdit={(content, scopedSelection, latexSnapshot) => {
              if (editorRef.current) {
                const editor = editorRef.current;
                const selection = editor.getSelection();
                const model = editor.getModel();
                let newFullContent;
                let newPendingEdit;

                // True only when the anchor genuinely never existed; false
                // (or unknown) when it merely moved because the document
                // changed since the proposal was generated — that distinct
                // case gets its own "outdated, regenerate" message instead
                // of the generic "couldn't locate" one.
                const wasStale = (searchFn, ...args) => !!latexSnapshot && !!searchFn(latexSnapshot, ...args);

                if (typeof content === 'object' && content.operation === 'insert') {
                  // A propose_insert from the agent loop — brand-new content
                  // anchored to an existing excerpt, not a replacement.
                  const fullText = model.getValue();
                  const anchor = scopedSelection
                    ? findScopedEditAnchor(fullText, content.anchor, scopedSelection)
                    : findEditAnchor(fullText, content.anchor);
                  if (!anchor) {
                      const stale = scopedSelection
                        ? wasStale(findScopedEditAnchor, content.anchor, scopedSelection)
                        : wasStale(findEditAnchor, content.anchor);
                      toast.error(
                        stale
                          ? "This suggestion is outdated because the document has changed since it was generated — regenerate it."
                          : (scopedSelection
                              ? "Couldn't locate the anchor text within your selection. Select it again and retry."
                              : "Couldn't locate the anchor text to insert next to, even with fuzzy matching.")
                      );
                      return;
                  }
                  const pos = content.position === 'before' ? anchor.start : anchor.end;
                  const insertText = '\n' + content.content + '\n';
                  newFullContent = fullText.slice(0, pos) + insertText + fullText.slice(pos);
                  newPendingEdit = { start: pos, end: pos, text: insertText };
                  if (anchor.fuzzy) {
                    toast("Applied via approximate match — double-check the diff before accepting.", { icon: '⚠️' });
                  }
                } else if (typeof content === 'object') {
                  // It's a JSON patch!
                  const oldText = content.old;
                  const newText = content.new ?? '';
                  const fullText = model.getValue();

                  // A right-click scoped action must never touch anything
                  // outside the selection it was triggered on — search only
                  // within where that selection currently is, not the whole
                  // document, so even a confident fuzzy match can't land
                  // somewhere else in the paper.
                  const anchor = scopedSelection
                    ? findScopedEditAnchor(fullText, oldText, scopedSelection)
                    : findEditAnchor(fullText, oldText);
                  if (!anchor) {
                      // Local models are unreliable at exact verbatim reproduction,
                      // so findEditAnchor already tries whitespace-tolerant and
                      // fuzzy matching before giving up. If it still found nothing
                      // safe, inserting "new" anyway would just duplicate content
                      // next to whatever it was supposed to replace — so refuse
                      // instead of silently mutating the document.
                      const stale = scopedSelection
                        ? wasStale(findScopedEditAnchor, oldText, scopedSelection)
                        : wasStale(findEditAnchor, oldText);
                      toast.error(
                        stale
                          ? "This suggestion is outdated because the document has changed since it was generated — regenerate it."
                          : (scopedSelection
                              ? "Couldn't locate the text to replace within your selection. Select it again and retry."
                              : "Couldn't locate the text to replace, even with fuzzy matching. Select the text you want changed in the editor and try again.")
                      );
                      return;
                  }
                  newFullContent = fullText.slice(0, anchor.start) + newText + fullText.slice(anchor.end);
                  newPendingEdit = { start: anchor.start, end: anchor.end, text: newText };
                  if (anchor.fuzzy) {
                    toast("Applied via approximate match — double-check the diff before accepting.", { icon: '⚠️' });
                  }
                } else if (scopedSelection) {
                  // Plain text from a scoped "Generate From Selection"
                  // action — insert right after where the selection
                  // currently is, not wherever the live cursor happens to
                  // be (the user may have clicked elsewhere while the
                  // response was streaming).
                  const fullText = model.getValue();
                  const idx = fullText.indexOf(scopedSelection);
                  if (idx === -1) {
                    const stale = !!latexSnapshot && latexSnapshot.indexOf(scopedSelection) !== -1;
                    toast.error(
                      stale
                        ? "This suggestion is outdated because the document has changed since it was generated — regenerate it."
                        : "Couldn't locate your selection to insert next to. Select it again and retry."
                    );
                    return;
                  }
                  const insertAt = idx + scopedSelection.length;
                  const insertText = '\n' + content;
                  newFullContent = fullText.slice(0, insertAt) + insertText + fullText.slice(insertAt);
                  newPendingEdit = { start: insertAt, end: insertAt, text: insertText };
                } else {
                  // Fallback for simple string output — reuse the selection/
                  // position already captured above, not a fresh live query.
                  if (selection && !selection.isEmpty()) {
                    const before = model.getValueInRange({ startLineNumber: 1, startColumn: 1, endLineNumber: selection.startLineNumber, endColumn: selection.startColumn });
                    const after = model.getValueInRange({ startLineNumber: selection.endLineNumber, startColumn: selection.endColumn, endLineNumber: model.getLineCount(), endColumn: model.getLineMaxColumn(model.getLineCount()) });
                    newFullContent = before + content + after;
                    const start = model.getOffsetAt({ lineNumber: selection.startLineNumber, column: selection.startColumn });
                    const end = model.getOffsetAt({ lineNumber: selection.endLineNumber, column: selection.endColumn });
                    newPendingEdit = { start, end, text: content };
                  } else {
                    const position = editor.getPosition();
                    const before = model.getValueInRange({ startLineNumber: 1, startColumn: 1, endLineNumber: position.lineNumber, endColumn: position.column });
                    const after = model.getValueInRange({ startLineNumber: position.lineNumber, startColumn: position.column, endLineNumber: model.getLineCount(), endColumn: model.getLineMaxColumn(model.getLineCount()) });
                    newFullContent = before + content + after;
                    const at = model.getOffsetAt(position);
                    newPendingEdit = { start: at, end: at, text: content };
                  }
                }

                setProposedContent(newFullContent);
                setPendingEdit(newPendingEdit);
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
