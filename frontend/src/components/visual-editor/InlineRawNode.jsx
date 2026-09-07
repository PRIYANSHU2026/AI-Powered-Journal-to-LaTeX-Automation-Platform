/* eslint-disable react-refresh/only-export-components -- this file's
   export is a TipTap Node config, not a component; the local NodeView
   component below can't reasonably live in a separate file without losing
   the obvious pairing with the node it renders. */
import { useState } from 'react';
import { Node, mergeAttributes } from '@tiptap/core';
import { NodeViewWrapper, ReactNodeViewRenderer } from '@tiptap/react';

// Any LaTeX command outside the recognized "core set" (\cite, \ref,
// \footnote, \label, ...) lands here instead of demoting its whole
// containing paragraph/heading/list-item to a raw codeBlock -- mirrors
// Overleaf's generic "UnknownCommand" grammar rule (it still parses and
// renders inline rather than breaking the surrounding document), adapted
// to this repo's regex tokenizer instead of a real LaTeX grammar. Same
// click-to-edit interaction as MathInlineNode for consistency.
function InlineRawView({ node, updateAttributes }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(node.attrs.source);

  const commit = () => {
    updateAttributes({ source: draft });
    setEditing(false);
  };

  if (editing) {
    return (
      <NodeViewWrapper as="span" style={{ display: 'inline-block' }}>
        <input
          autoFocus
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={commit}
          onKeyDown={(e) => {
            if (e.key === 'Enter') { e.preventDefault(); commit(); }
            else if (e.key === 'Escape') { setDraft(node.attrs.source); setEditing(false); }
          }}
          style={{
            fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
            fontSize: '0.85em',
            padding: '1px 4px',
            border: '1px solid var(--color-primary-500)',
            borderRadius: 3,
            minWidth: 24,
            width: `${Math.max(4, draft.length + 1)}ch`,
          }}
        />
      </NodeViewWrapper>
    );
  }

  return (
    <NodeViewWrapper
      as="span"
      onClick={() => setEditing(true)}
      className="visual-editor-inline-raw"
      title="Raw LaTeX (click to edit)"
    >
      {node.attrs.source}
    </NodeViewWrapper>
  );
}

export const InlineRaw = Node.create({
  name: 'inlineRaw',
  group: 'inline',
  inline: true,
  atom: true,
  selectable: true,

  addAttributes() {
    return { source: { default: '' } };
  },

  parseHTML() {
    return [{ tag: 'span[data-inline-raw]' }];
  },

  renderHTML({ node, HTMLAttributes }) {
    return ['span', mergeAttributes(HTMLAttributes, { 'data-inline-raw': '', 'data-source': node.attrs.source }), node.attrs.source];
  },

  addNodeView() {
    return ReactNodeViewRenderer(InlineRawView);
  },
});
