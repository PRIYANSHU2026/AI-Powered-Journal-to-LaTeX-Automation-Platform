import { useEffect, useRef } from 'react';
import { useEditor, EditorContent } from '@tiptap/react';
import { BubbleMenu } from '@tiptap/react/menus';
import StarterKit from '@tiptap/starter-kit';
import { latexToRichDoc, richDocToLatex } from './latexRichDoc';
import { MathInline } from './MathInlineNode';
import { InlineRaw } from './InlineRawNode';
import { detectEnvironment } from '../../utils/latexStructure';

// Nearest preceding top-level `heading` node's text before doc position
// `pos` -- the Visual-mode equivalent of findNearestSectionHeading, but
// structural (walk the doc) rather than regex-over-raw-text, since Visual
// mode already has real structure to use.
function findNearestHeadingText(doc, pos) {
  let found = null;
  doc.descendants((node, nodePos) => {
    if (nodePos <= pos && node.type.name === 'heading') found = node.textContent;
  });
  return found;
}

const QUICK_ACTIONS = [
  { label: 'Explain', mode: 'explain', autoSend: true, message: 'Explain the selected text clearly.' },
  { label: 'Improve', mode: 'edit', autoSend: true, message: 'Improve the selected text for clarity, flow, and academic tone, without changing its technical meaning or introducing new information.' },
  { label: 'Fix', mode: 'fix', autoSend: true, message: 'Fix any LaTeX syntax or compilation errors in the selected text.' },
  { label: 'Rewrite', mode: 'edit', autoSend: true, message: 'Rewrite the selected text entirely while preserving its core meaning and technical content.' },
  { label: 'Refactor', mode: 'edit', autoSend: true, message: 'Refactor the selected LaTeX for cleaner structure and syntax, without changing its rendered meaning or content.' },
  { label: 'Edit...', mode: 'edit', autoSend: false, message: '' },
];

export default function VisualEditor({ latexContent, onChange, onScopedAction }) {
  const lastEmittedRef = useRef(null);

  const editor = useEditor({
    extensions: [
      StarterKit.configure({
        blockquote: false,
        horizontalRule: false,
        link: false,
        strike: false,
        code: false, // inline `code` mark -- not part of the core formatting set
        heading: { levels: [1, 2, 3] },
      }),
      MathInline,
      InlineRaw,
    ],
    content: latexToRichDoc(latexContent || ''),
    onUpdate: ({ editor: ed }) => {
      const latex = richDocToLatex(ed.getJSON());
      lastEmittedRef.current = latex;
      onChange(latex);
    },
  });

  // Controlled sync: only re-parse and reset the TipTap document when
  // `latexContent` changed for a reason OTHER than this editor's own last
  // `onUpdate` (a Code-mode edit, or an AI-accepted proposal applied via
  // Monaco). Toggling Code<->Visual with no intervening external change
  // never touches editor.commands.setContent, so TipTap's own undo history
  // survives pure mode-toggling -- it only resets when the content
  // genuinely changed from elsewhere, which is the point setContent exists
  // to handle in the first place.
  useEffect(() => {
    if (!editor) return;
    if (latexContent === lastEmittedRef.current) return;
    lastEmittedRef.current = latexContent;
    editor.commands.setContent(latexToRichDoc(latexContent || ''));
  }, [editor, latexContent]);

  if (!editor) return null;

  const fireScopedAction = (action) => {
    const { from, to, empty } = editor.state.selection;
    if (empty) return;
    const slice = editor.state.doc.slice(from, to);
    let text;
    if (slice.openStart > 1 || slice.openEnd > 1) {
      // A messy cut spanning more than one level of nesting (e.g. across
      // list items) -- fall back to plain text rather than risk a
      // malformed partial LaTeX serialization.
      text = editor.state.doc.textBetween(from, to, ' ');
    } else {
      text = richDocToLatex(slice.toJSON()).trim();
    }
    if (!text) return;

    const section = findNearestHeadingText(editor.state.doc, from);
    // "core set" content has no environments of its own (anything with an
    // environment is already a raw codeBlock, not richly selectable here),
    // but a selection landing inside a codeBlock's raw text can still
    // usefully report one via the same detector Monaco uses.
    const $from = editor.state.doc.resolve(from);
    const environment = $from.parent.type.name === 'codeBlock'
      ? detectEnvironment($from.parent.textContent, $from.parentOffset)
      : null;

    onScopedAction(action.mode, action.autoSend, action.message, text, section, environment);
  };

  return (
    <div className="visual-editor-root" style={{ height: '100%', overflow: 'auto', background: 'var(--surface-bg)' }}>
      <BubbleMenu editor={editor} style={{ display: 'flex', gap: '0.25rem', padding: '0.25rem', background: 'var(--surface-card)', border: '1px solid var(--surface-border)', borderRadius: 'var(--radius-sm)', boxShadow: '0 4px 16px rgba(0,0,0,0.25)' }}>
        {QUICK_ACTIONS.map((action) => (
          <button
            key={action.label}
            onClick={() => fireScopedAction(action)}
            style={{ fontSize: '0.72rem', padding: '0.2rem 0.5rem', background: 'transparent', border: 'none', borderRadius: 'var(--radius-sm)', color: 'var(--text-primary)', cursor: 'pointer', fontWeight: 600 }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--surface-bg)'; }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent'; }}
          >
            {action.label}
          </button>
        ))}
      </BubbleMenu>
      <EditorContent editor={editor} className="visual-editor-content" />
    </div>
  );
}
