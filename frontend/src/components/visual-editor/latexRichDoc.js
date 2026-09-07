/**
 * Bidirectional LaTeX <-> TipTap rich-doc conversion for the Visual Editor.
 *
 * Scope is deliberately narrow (the "core formatting set"): section/
 * subsection/subsubsection, bold/italic/underline, itemize/enumerate,
 * paragraphs, and inline math ($...$ / \(...\)). Block-level constructs
 * outside this set (\documentclass, packages, \author, \begin{document},
 * tables/figures/display-math environments, comments) are preserved
 * byte-for-byte as a `codeBlock` node rather than rendered richly. A block
 * that mixes a recognized command with an unterminated/malformed one falls
 * back to raw entirely rather than attempting a partial render that could
 * corrupt it.
 *
 * Any OTHER inline command (\cite, \ref, \footnote, \label, ...) does NOT
 * trigger that whole-block fallback -- borrowed from Overleaf's own
 * "UnknownCommand" grammar rule, which still parses and renders an
 * unrecognized command inline rather than breaking the surrounding
 * document. Here it becomes an `inlineRaw` node (see InlineRawNode.jsx): a
 * visibly-marked, click-to-edit raw chip that sits inline alongside real
 * formatting, so a paragraph containing "some \textbf{bold} text \cite{x}"
 * still renders richly instead of collapsing entirely to a raw codeBlock.
 *
 * Round-trip guarantee: parse(serialize(parse(X))) === parse(X) (stable
 * after one round trip through the structured representation) — NOT
 * serialize(parse(X)) === X byte-for-byte. Raw/codeBlock content is
 * verbatim; recognized constructs re-serialize to a canonical LaTeX form,
 * so insignificant whitespace (extra blank lines, line-wrap position
 * within a paragraph) may be tidied, but content is never lost or altered.
 */

const HEADING_LEVEL = { section: 1, subsection: 2, subsubsection: 3 };
const HEADING_CMD_BY_LEVEL = { 1: 'section', 2: 'subsection', 3: 'subsubsection' };

const INLINE_MARK_CMDS = { textbf: 'bold', textit: 'italic', emph: 'italic', underline: 'underline' };
// Fixed, consistent nesting order for overlapping marks so serialization is deterministic.
const MARK_SERIALIZE_ORDER = ['bold', 'italic', 'underline'];
const MARK_CMD = { bold: 'textbf', italic: 'textit', underline: 'underline' };

const ESCAPED_LITERALS = { '&': '&', '%': '%', '#': '#', _: '_', $: '$' };
const TEXT_ESCAPE_MAP = { '&': '\\&', '%': '\\%', '#': '\\#', _: '\\_', $: '\\$', '{': '\\{', '}': '\\}', '\\': '\\textbackslash{}' };

function escapeLatexText(s) {
  return s.replace(/[&%#_${}\\]/g, (ch) => TEXT_ESCAPE_MAP[ch]);
}

// ─── Inline tokenizer: text -> TipTap inline content array, or null if the
// text contains anything outside the recognized inline set. ─────────────

function findMatchingBrace(text, openIdx) {
  // text[openIdx] === '{'. Returns the index of the matching '}', honoring
  // nesting and \{ / \} escapes, or -1 if unterminated.
  let depth = 0;
  for (let i = openIdx; i < text.length; i++) {
    if (text[i] === '\\' && (text[i + 1] === '{' || text[i + 1] === '}')) { i++; continue; }
    if (text[i] === '{') depth++;
    else if (text[i] === '}') {
      depth--;
      if (depth === 0) return i;
    }
  }
  return -1;
}

function findMatchingBracket(text, openIdx) {
  // text[openIdx] === '['. LaTeX optional-argument brackets aren't
  // typically backslash-escaped the way {} can be, so this is a plain
  // depth count with no escape handling.
  let depth = 0;
  for (let i = openIdx; i < text.length; i++) {
    if (text[i] === '[') depth++;
    else if (text[i] === ']') {
      depth--;
      if (depth === 0) return i;
    }
  }
  return -1;
}

function tokenizeInline(text, activeMarks = []) {
  const result = [];
  let plainBuf = '';
  let i = 0;
  const n = text.length;

  const flushPlain = () => {
    if (plainBuf) {
      const collapsed = plainBuf.replace(/\s+/g, ' ');
      if (collapsed) result.push({ type: 'text', text: collapsed, marks: activeMarks.map((m) => ({ type: m })) });
      plainBuf = '';
    }
  };

  while (i < n) {
    const ch = text[i];

    if (ch === '\\' && (text[i + 1] === '{' || text[i + 1] === '}')) {
      plainBuf += text[i + 1];
      i += 2;
      continue;
    }
    if (ch === '\\' && ESCAPED_LITERALS[text[i + 1]] !== undefined) {
      plainBuf += ESCAPED_LITERALS[text[i + 1]];
      i += 2;
      continue;
    }
    if (ch === '%') return null; // an unescaped comment mid-content -> unrecognized

    let matchedCmd = null;
    for (const cmd of Object.keys(INLINE_MARK_CMDS)) {
      if (text.startsWith('\\' + cmd + '{', i)) { matchedCmd = cmd; break; }
    }
    if (matchedCmd) {
      flushPlain();
      const openIdx = i + matchedCmd.length + 1;
      const closeIdx = findMatchingBrace(text, openIdx);
      if (closeIdx === -1) return null; // unterminated -> bail to raw
      const inner = text.slice(openIdx + 1, closeIdx);
      const mark = INLINE_MARK_CMDS[matchedCmd];
      const nested = tokenizeInline(inner, activeMarks.includes(mark) ? activeMarks : [...activeMarks, mark]);
      if (nested === null) return null;
      result.push(...nested);
      i = closeIdx + 1;
      continue;
    }

    if (ch === '$') {
      flushPlain();
      const end = text.indexOf('$', i + 1);
      if (end === -1) return null;
      result.push({ type: 'mathInline', attrs: { source: text.slice(i + 1, end) } });
      i = end + 1;
      continue;
    }
    if (text.startsWith('\\(', i)) {
      flushPlain();
      const end = text.indexOf('\\)', i + 2);
      if (end === -1) return null;
      result.push({ type: 'mathInline', attrs: { source: text.slice(i + 2, end) } });
      i = end + 2;
      continue;
    }

    if (ch === '\\') {
      // Generic fallback for any command outside the recognized set above
      // (\cite, \ref, \footnote, \label, ...) -- see the file header for
      // why this renders inline instead of bailing the whole chunk to raw.
      // Only a genuinely malformed command (an opened '{' that never
      // closes) still bails, preserving the existing safety net.
      const cmdMatch = /^\\[a-zA-Z]+\*?/.exec(text.slice(i));
      if (!cmdMatch) return null; // e.g. "\\" (line break) or "\@foo" -- not a plain named command
      let end = i + cmdMatch[0].length;
      while (end < n && (text[end] === '{' || text[end] === '[')) {
        if (text[end] === '{') {
          const close = findMatchingBrace(text, end);
          if (close === -1) return null;
          end = close + 1;
        } else {
          const close = findMatchingBracket(text, end);
          if (close === -1) break; // a stray '[' that isn't a real optional arg -- stop consuming, leave it as trailing text
          end = close + 1;
        }
      }
      flushPlain();
      result.push({ type: 'inlineRaw', attrs: { source: text.slice(i, end) } });
      i = end;
      continue;
    }

    plainBuf += ch;
    i += 1;
  }
  flushPlain();
  return result;
}

// ─── Top-level chunker: latexSource -> TipTap JSON doc ───────────────────

function isBlank(line) {
  return line.trim() === '';
}

function looksLikeNewChunkStart(line) {
  const t = line.trim();
  if (t === '') return true;
  if (/^\\(sub)*section\*?\{/.test(t)) return true;
  if (/^\\begin\{(itemize|enumerate)\}/.test(t)) return true;
  if (t.startsWith('%')) return true;
  // Deliberately NOT a generic "any backslash command ends the paragraph"
  // check -- a paragraph legitimately starts/continues with an inline mark
  // command (\textbf{...} more text.). tokenizeInline is what decides
  // rich-vs-raw for those; only genuine block-level boundaries stop
  // accumulation here.
  return false;
}

// Extracts a possibly multi-line {...} argument starting at `startLine`,
// where lines[startLine] contains '{' at column `startCol`. Returns
// { inner, endLine } (endLine = index of the line containing the closing
// '}', inclusive) or null if unterminated before the source ends.
function extractBracedArgMultiline(lines, startLine, startCol) {
  let depth = 0;
  let collected = '';
  let started = false;
  for (let li = startLine; li < lines.length; li++) {
    const line = lines[li];
    let col = li === startLine ? startCol : 0;
    while (col < line.length) {
      const ch = line[col];
      if (ch === '\\' && (line[col + 1] === '{' || line[col + 1] === '}')) {
        if (started) collected += ch + line[col + 1];
        col += 2;
        continue;
      }
      if (ch === '{') {
        depth++;
        if (depth === 1) { started = true; col++; continue; }
      }
      if (ch === '}') {
        depth--;
        if (depth === 0) return { inner: collected, endLine: li };
      }
      if (started) collected += ch;
      col++;
    }
    if (started) collected += '\n';
  }
  return null;
}

// Generic \begin{X}/\end{X}-depth scan starting at `startLine` (which must
// contain the opening \begin{envName}) for the matching \end{envName},
// tracking ANY environment nesting in between (not just envName) so a
// mixed itemize/enumerate nest resolves correctly. Returns the line index
// of the \end{envName} line, or -1 if unterminated.
function findMatchingEnd(lines, startLine, envName) {
  const beginRe = /\\begin\{([a-zA-Z*]+)\}/g;
  const endRe = /\\end\{([a-zA-Z*]+)\}/g;
  const stack = [envName];
  for (let li = startLine + 1; li < lines.length; li++) {
    const line = lines[li];
    const tokens = [];
    let m;
    beginRe.lastIndex = 0;
    while ((m = beginRe.exec(line)) !== null) tokens.push({ idx: m.index, kind: 'begin', env: m[1] });
    endRe.lastIndex = 0;
    while ((m = endRe.exec(line)) !== null) tokens.push({ idx: m.index, kind: 'end', env: m[1] });
    tokens.sort((a, b) => a.idx - b.idx);
    for (const t of tokens) {
      if (t.kind === 'begin') stack.push(t.env);
      else if (stack.length && stack[stack.length - 1] === t.env) {
        stack.pop();
        if (stack.length === 0) return li;
      }
    }
  }
  return -1;
}

function parseListItems(blockLines) {
  const segments = [];
  let current = null;
  // Nesting depth of itemize/enumerate environments opened WITHIN this
  // block -- only a \item line at depth 0 starts a new item of THIS list;
  // a \item belonging to an already-nested list must stay part of the
  // enclosing item's segment so the nested-list detection below can find
  // it as one contiguous unit.
  let depth = 0;
  for (const line of blockLines) {
    const itemMatch = depth === 0 ? line.match(/^\s*\\item\s?(.*)$/) : null;
    if (itemMatch) {
      if (current !== null) segments.push(current);
      current = [itemMatch[1]];
    } else if (current === null) {
      if (!isBlank(line)) return null; // non-blank content before the first \item -> bail
    } else {
      current.push(line);
    }
    if (/\\begin\{(itemize|enumerate)\}/.test(line)) depth++;
    if (/\\end\{(itemize|enumerate)\}/.test(line)) depth--;
  }
  if (current !== null) segments.push(current);
  if (segments.length === 0) return null;

  const items = [];
  for (const segLines of segments) {
    const segText = segLines.join('\n');
    const nestedMatch = segText.match(/\\begin\{(itemize|enumerate)\}/);
    if (nestedMatch) {
      const nestedStartOffset = segText.indexOf(nestedMatch[0]);
      const before = segText.slice(0, nestedStartOffset);
      const afterStart = segText.slice(nestedStartOffset);
      const nestedLines = afterStart.split('\n');
      const nestedEndLine = findMatchingEnd(nestedLines, 0, nestedMatch[1]);
      if (nestedEndLine === -1) return null;
      const innerLines = nestedLines.slice(1, nestedEndLine);
      const after = nestedLines.slice(nestedEndLine + 1).join('\n');
      if (after.trim() !== '') return null; // irregular trailing content -> bail whole outer list
      const nestedItems = parseListItems(innerLines);
      if (nestedItems === null) return null;
      const content = [];
      if (before.trim() !== '') {
        const beforeInline = tokenizeInline(before);
        if (beforeInline === null) return null;
        content.push({ type: 'paragraph', content: beforeInline });
      }
      content.push({ type: nestedMatch[1] === 'itemize' ? 'bulletList' : 'orderedList', content: nestedItems });
      items.push({ type: 'listItem', content });
    } else {
      const inline = tokenizeInline(segText);
      if (inline === null) return null;
      items.push({ type: 'listItem', content: [{ type: 'paragraph', content: inline.length ? inline : [{ type: 'text', text: ' ', marks: [] }] }] });
    }
  }
  return items;
}

function makeRawChunk(text) {
  return { type: 'codeBlock', content: text.length ? [{ type: 'text', text }] : [] };
}

export function latexToRichDoc(latexSource) {
  const lines = (latexSource || '').split('\n');
  const chunks = [];
  let rawBuffer = [];

  const flushRaw = () => {
    // Leading/trailing blank lines are just inter-chunk spacing, not
    // content worth preserving as their own raw block -- the serializer
    // re-inserts spacing between chunks unconditionally, on both sides.
    while (rawBuffer.length && isBlank(rawBuffer[0])) rawBuffer.shift();
    while (rawBuffer.length && isBlank(rawBuffer[rawBuffer.length - 1])) rawBuffer.pop();
    if (rawBuffer.length) chunks.push(makeRawChunk(rawBuffer.join('\n')));
    rawBuffer = [];
  };

  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (trimmed === '') { rawBuffer.push(line); i++; continue; }

    const headingCmdMatch = trimmed.match(/^\\(subsubsection|subsection|section)\*?\{/);
    if (headingCmdMatch) {
      const openBraceIdx = line.indexOf('{');
      const extracted = extractBracedArgMultiline(lines, i, openBraceIdx);
      if (extracted === null) {
        rawBuffer.push(line);
        i++;
        continue;
      }
      const inline = tokenizeInline(extracted.inner);
      if (inline === null) {
        rawBuffer.push(...lines.slice(i, extracted.endLine + 1));
      } else {
        flushRaw();
        chunks.push({ type: 'heading', attrs: { level: HEADING_LEVEL[headingCmdMatch[1]] }, content: inline.length ? inline : [{ type: 'text', text: ' ', marks: [] }] });
      }
      i = extracted.endLine + 1;
      continue;
    }

    const envMatch = trimmed.match(/^\\begin\{(itemize|enumerate)\}/);
    if (envMatch) {
      const endLine = findMatchingEnd(lines, i, envMatch[1]);
      if (endLine === -1) {
        rawBuffer.push(...lines.slice(i));
        i = lines.length;
        continue;
      }
      const blockLines = lines.slice(i + 1, endLine);
      const items = parseListItems(blockLines);
      if (items === null) {
        rawBuffer.push(...lines.slice(i, endLine + 1));
      } else {
        flushRaw();
        chunks.push({ type: envMatch[1] === 'itemize' ? 'bulletList' : 'orderedList', content: items });
      }
      i = endLine + 1;
      continue;
    }

    if (trimmed.startsWith('%')) {
      rawBuffer.push(line);
      i++;
      continue;
    }

    // Candidate paragraph start (including a line that opens with a
    // recognized inline mark command, e.g. "\textbf{Important} results
    // follow.") -- accumulate contiguous lines until a blank line or a
    // line that itself looks like a new chunk boundary. Whether this ends
    // up rich or raw is decided by tokenizeInline below, not here: a line
    // starting with an unrelated top-level command (\documentclass,
    // \usepackage, ...) will simply fail tokenizeInline and fall back.
    const paraLines = [line];
    let j = i + 1;
    while (j < lines.length && !looksLikeNewChunkStart(lines[j])) {
      paraLines.push(lines[j]);
      j++;
    }
    const paraText = paraLines.join('\n');
    const inline = tokenizeInline(paraText);
    if (inline === null) {
      rawBuffer.push(...paraLines);
    } else {
      flushRaw();
      chunks.push({ type: 'paragraph', content: inline.length ? inline : [{ type: 'text', text: ' ', marks: [] }] });
    }
    i = j;
  }
  flushRaw();

  if (chunks.length === 0) chunks.push({ type: 'paragraph', content: [] });
  return { type: 'doc', content: chunks };
}

// ─── Serializer: TipTap JSON doc (or a doc-shaped slice) -> LaTeX ────────

function serializeInline(contentArray) {
  if (!contentArray || !contentArray.length) return '';
  return contentArray.map((node) => {
    if (node.type === 'mathInline') return `$${node.attrs.source}$`;
    if (node.type === 'inlineRaw') return node.attrs.source;
    if (node.type === 'text') {
      let s = escapeLatexText(node.text);
      const marks = (node.marks || []).map((m) => m.type);
      // Reverse iteration: the FIRST entry in MARK_SERIALIZE_ORDER (bold)
      // must end up OUTERMOST, which means it has to be the LAST wrap
      // applied to the accumulating string.
      for (let k = MARK_SERIALIZE_ORDER.length - 1; k >= 0; k--) {
        const markType = MARK_SERIALIZE_ORDER[k];
        if (marks.includes(markType)) s = `\\${MARK_CMD[markType]}{${s}}`;
      }
      return s;
    }
    return '';
  }).join('');
}

function serializeListItemContent(blocks) {
  const parts = [];
  for (const b of blocks || []) {
    if (b.type === 'bulletList' || b.type === 'orderedList') {
      parts.push('\n' + serializeBlock(b));
    } else {
      parts.push(serializeInline(b.content));
    }
  }
  return parts.filter(Boolean).join(' ');
}

function serializeBlock(node) {
  switch (node.type) {
    case 'codeBlock':
      return (node.content && node.content[0] && node.content[0].text) || '';
    case 'heading':
      return `\\${HEADING_CMD_BY_LEVEL[node.attrs.level] || 'section'}{${serializeInline(node.content)}}`;
    case 'paragraph':
      return serializeInline(node.content);
    case 'bulletList':
    case 'orderedList': {
      const env = node.type === 'bulletList' ? 'itemize' : 'enumerate';
      const itemLines = (node.content || []).map((item) => '\\item ' + serializeListItemContent(item.content));
      return `\\begin{${env}}\n${itemLines.join('\n')}\n\\end{${env}}`;
    }
    default:
      return '';
  }
}

export function richDocToLatex(doc) {
  const topBlocks = (doc && doc.content) || [];
  return topBlocks.map(serializeBlock).join('\n\n');
}
