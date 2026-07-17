def remove_latex_macro(text, macro_name):
    """Remove \macro_name{...} completely, handling nested braces."""
    import re
    # Find all occurrences of \macro_name
    # Need to find \macro_name{ or \macro_name[
    pattern = re.compile(r'\\' + macro_name + r'(?![a-zA-Z])')
    
    result = []
    i = 0
    while i < len(text):
        match = pattern.match(text, i)
        if match:
            # Found macro!
            # Skip the macro name
            i = match.end()
            # Skip whitespace and optional arguments [...]
            while i < len(text) and text[i] in ' \t\n\r':
                i += 1
            if i < len(text) and text[i] == '[':
                # Skip optional argument
                bracket_stack = 1
                i += 1
                while i < len(text) and bracket_stack > 0:
                    if text[i] == '[': bracket_stack += 1
                    elif text[i] == ']': bracket_stack -= 1
                    elif text[i] == '\\' and i+1 < len(text): i += 1
                    i += 1
            # Skip whitespace again
            while i < len(text) and text[i] in ' \t\n\r':
                i += 1
            # Skip mandatory argument {...}
            if i < len(text) and text[i] == '{':
                brace_stack = 1
                i += 1
                while i < len(text) and brace_stack > 0:
                    if text[i] == '{': brace_stack += 1
                    elif text[i] == '}': brace_stack -= 1
                    elif text[i] == '\\' and i+1 < len(text): i += 1
                    i += 1
            continue
        result.append(text[i])
        i += 1
    return "".join(result)

text = r"""
\begin{document}
\articletype{ARTICLE TEMPLATE}
\title{Taylor \& Francis \LaTeX\ template for authors (\textsf{Interact} layout)}

\author{
\name{A.~N. Author\textsuperscript{a} and John Smith\textsuperscript{b}}
\affil{Taylor \& Francis, UK}
}

\maketitle
\begin{abstract}
"""
print(remove_latex_macro(remove_latex_macro(text, 'title'), 'author'))
