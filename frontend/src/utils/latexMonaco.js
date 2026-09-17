// Monaco has no built-in LaTeX language -- passing language="latex" to
// <Editor> silently falls back to plain-text tokenization with none of the
// highlighting the "latex" prop name implies. This registers a real one,
// plus completions and compile-log-driven error markers, so the editor
// actually behaves like a LaTeX editor rather than a colored textarea.

let registered = false;

const LATEX_COMMANDS = [
  'section', 'subsection', 'subsubsection', 'paragraph', 'chapter',
  'title', 'author', 'affiliation', 'email', 'date', 'maketitle',
  'begin', 'end', 'item', 'label', 'ref', 'cite', 'citep', 'citet',
  'includegraphics', 'caption', 'textbf', 'textit', 'emph', 'underline',
  'footnote', 'newpage', 'clearpage', 'usepackage', 'documentclass',
  'newcommand', 'renewcommand', 'input', 'include', 'bibliography',
  'bibliographystyle', 'tableofcontents', 'appendix', 'abstract',
  'keywords', 'frac', 'sqrt', 'sum', 'int', 'partial', 'infty', 'alpha',
  'beta', 'gamma', 'delta', 'epsilon', 'theta', 'lambda', 'sigma', 'omega',
  'left', 'right', 'mathbb', 'mathcal', 'mathrm', 'text', 'quad', 'qquad',
];

const LATEX_ENVIRONMENTS = [
  'document', 'abstract', 'figure', 'figure*', 'table', 'table*',
  'tabular', 'equation', 'equation*', 'align', 'align*', 'itemize',
  'enumerate', 'description', 'thebibliography', 'center', 'quote',
  'verbatim', 'proof', 'theorem', 'lemma', 'algorithm', 'algorithmic',
];

/**
 * Register the "latex" language ID with real Monarch tokenization and a
 * completion provider. Safe to call on every editor mount -- guarded so
 * the actual registration only happens once per page load.
 */
export function registerLatexLanguage(monaco) {
  if (registered) return;
  registered = true;

  monaco.languages.register({ id: 'latex' });

  monaco.languages.setMonarchTokensProvider('latex', {
    tokenizer: {
      root: [
        [/%.*$/, 'comment'],
        [/\\(begin|end)(?=\{)/, 'keyword.control'],
        [/\\[a-zA-Z]+\*?/, 'keyword'],
        [/\\[^a-zA-Z]/, 'keyword'], // \\, \%, \&, \$ etc escapes
        [/\$\$/, { token: 'string.math', next: '@mathblock' }],
        [/\$/, { token: 'string.math', next: '@mathinline' }],
        [/[{}]/, 'delimiter.curly'],
        [/[\[\]]/, 'delimiter.square'],
        [/[&~^_]/, 'operator'],
      ],
      mathinline: [
        [/\$/, { token: 'string.math', next: '@pop' }],
        [/\\[a-zA-Z]+/, 'keyword'],
        [/[^$\\]+/, 'string.math'],
      ],
      mathblock: [
        [/\$\$/, { token: 'string.math', next: '@pop' }],
        [/\\[a-zA-Z]+/, 'keyword'],
        [/[^$\\]+/, 'string.math'],
      ],
    },
  });

  monaco.languages.registerCompletionItemProvider('latex', {
    triggerCharacters: ['\\'],
    provideCompletionItems: (model, position) => {
      const word = model.getWordUntilPosition(position);
      const range = {
        startLineNumber: position.lineNumber,
        endLineNumber: position.lineNumber,
        startColumn: word.startColumn,
        endColumn: word.endColumn,
      };
      const cmdItems = LATEX_COMMANDS.map((c) => ({
        label: `\\${c}`,
        kind: monaco.languages.CompletionItemKind.Function,
        insertText: c,
        range,
      }));
      const envItems = LATEX_ENVIRONMENTS.map((e) => ({
        label: `\\begin{${e}}...\\end{${e}}`,
        kind: monaco.languages.CompletionItemKind.Snippet,
        insertText: `begin{${e}}\n\t$0\n\\\\end{${e}}`,
        insertTextRules: monaco.languages.CompletionItemInsertTextRule.InsertAsSnippet,
        range,
        detail: 'environment',
      }));
      return { suggestions: [...cmdItems, ...envItems] };
    },
  });
}

// Compile log line references appear in three formats across the two
// engines this project uses: "main.tex:59" (tectonic), "input line 71" /
// "on input line 470" (TeX/LaTeX class warnings, both engines), and
// "l.42" (pdfTeX's own native error-location marker on the pdflatex
// fallback path).
const LINE_REF_RE = /(?:main\.tex:(\d+)|(?:input )?line[s]? (\d+)|^l\.(\d+)\b)/gim;

/**
 * Turn a failed (or fragment-isolated) compile's log/errors into Monaco
 * markers so the exact broken line gets a red squiggle in the gutter,
 * instead of the error only existing in the terminal panel below.
 */
export function markersFromCompileLog(monaco, log, errors) {
  const markers = [];
  const seen = new Set();
  const sources = [...(errors || []), ...(log ? [log] : [])];
  for (const src of sources) {
    if (!src) continue;
    let m;
    LINE_REF_RE.lastIndex = 0;
    while ((m = LINE_REF_RE.exec(src)) !== null) {
      const line = parseInt(m[1] || m[2] || m[3], 10);
      if (!line || seen.has(line)) continue;
      seen.add(line);
      // The specific error TEXT is the line containing this match, trimmed.
      const contextLine = src.slice(Math.max(0, m.index - 120), m.index + 120).split('\n').pop();
      markers.push({
        severity: monaco.MarkerSeverity.Error,
        startLineNumber: line,
        endLineNumber: line,
        startColumn: 1,
        endColumn: 1000,
        message: (contextLine || 'Compile error referenced this line.').trim(),
      });
    }
  }
  return markers;
}
