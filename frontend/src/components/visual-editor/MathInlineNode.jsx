/* eslint-disable react-refresh/only-export-components -- this file's
   export is a TipTap Node config, not a component; the local NodeView
   component below can't reasonably live in a separate file without losing
   the obvious pairing with the node it renders. */
import { useState } from 'react';
import { Node, mergeAttributes } from '@tiptap/core';
import { NodeViewWrapper, ReactNodeViewRenderer } from '@tiptap/react';
import katex from 'katex';
import 'katex/dist/katex.min.css';

function MathInlineView({ node, updateAttributes, selected }) {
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

  // KaTeX's throwOnError:false is what keeps invalid/incomplete math (the
  // normal state while a user is mid-typing in the input above) from ever
  // throwing a JS exception into the editor -- it renders a highlighted
  // error span instead, no custom error handling needed.
  const html = katex.renderToString(node.attrs.source || ' ', { throwOnError: false, displayMode: false });

  return (
    <NodeViewWrapper
      as="span"
      onClick={() => setEditing(true)}
      style={{
        display: 'inline-block',
        cursor: 'text',
        padding: '0 2px',
        borderRadius: 3,
        outline: selected ? '2px solid var(--color-primary-500)' : 'none',
      }}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}

export const MathInline = Node.create({
  name: 'mathInline',
  group: 'inline',
  inline: true,
  atom: true,
  selectable: true,

  addAttributes() {
    return { source: { default: '' } };
  },

  parseHTML() {
    return [{ tag: 'span[data-math-inline]' }];
  },

  renderHTML({ node, HTMLAttributes }) {
    return ['span', mergeAttributes(HTMLAttributes, { 'data-math-inline': '', 'data-source': node.attrs.source })];
  },

  addNodeView() {
    return ReactNodeViewRenderer(MathInlineView);
  },
});
