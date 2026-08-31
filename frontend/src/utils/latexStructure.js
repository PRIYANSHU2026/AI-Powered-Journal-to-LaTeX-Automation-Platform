/**
 * Small, shared LaTeX structural-awareness helpers -- used by both the
 * Monaco (Code) editor and the Visual Editor so "which section/environment
 * is this position in" stays consistent across both surfaces. JS mirrors
 * of the Python `detect_environment`/section-heading lookups in
 * backend/app/ai/document_context.py.
 */

/**
 * Stack-based scan of \begin{X}/\end{X} tokens up to `offset`, returning
 * the innermost currently-open environment name (e.g. "table", "equation")
 * or null.
 */
export function detectEnvironment(latexSource, offset) {
  const stack = [];
  const re = /\\(begin|end)\{([a-zA-Z*]+)\}/g;
  let m;
  while ((m = re.exec(latexSource)) !== null) {
    if (m.index > offset) break;
    const kind = m[1], env = m[2];
    if (kind === 'begin') stack.push(env);
    else if (stack.length && stack[stack.length - 1] === env) stack.pop();
  }
  return stack.length ? stack[stack.length - 1] : null;
}

/** Nearest \(sub)*section{...} heading at or before `offset`. */
export function findNearestSectionHeading(latexSource, offset) {
  const re = /\\(?:sub)*section\*?\{([^}]*)\}/g;
  let m;
  let last = null;
  while ((m = re.exec(latexSource)) !== null) {
    if (m.index > offset) break;
    last = m[1];
  }
  return last;
}
