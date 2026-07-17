import re

def _escape_latex(text: str) -> str:
    if not text:
        return ""
        
    math_blocks = []
    
    def math_repl(match):
        math_blocks.append(match.group(0))
        return f"MATHBLOCKID{len(math_blocks)-1}END"

    # Match block math $$...$$
    text = re.sub(r'\$\$.*?\$\$', math_repl, text, flags=re.DOTALL)
    # Match inline math $...$ that doesn't cross paragraph boundaries
    text = re.sub(r'\$[^$]*?\$', math_repl, text)

    result = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == '\\':
            if i + 1 < len(text):
                next_char = text[i+1]
                if next_char.isalpha() or next_char in ['%', '&', '$', '#', '_', '{', '}']:
                    result.append(ch)
                else:
                    result.append(r'\textbackslash{}')
            else:
                result.append(r'\textbackslash{}')
        elif ch == '&':
            result.append(r'\&')
        elif ch == '%':
            result.append(r'\%')
        elif ch == '$':
            result.append(r'\$')
        elif ch == '#':
            result.append(r'\#')
        elif ch == '_':
            result.append(r'\_')
        elif ch == '~':
            result.append(r'\textasciitilde{}')
        elif ch == '^':
            result.append(r'\textasciicircum{}')
        else:
            result.append(ch)
        i += 1
    
    escaped = ''.join(result)
    
    # Restore math blocks
    for idx, block in enumerate(math_blocks):
        escaped = escaped.replace(f"MATHBLOCKID{idx}END", block)
        
    escaped = re.sub(r'\n{3,}', '\n\n', escaped)
    
    return escaped

test_cases = [
    "Hello $math_1$ and $math_2$",
    "A single $ breaks everything & and _",
    "Equation $$x^2 + y_2 = 1$$ is good.",
    "This is 50% sure & cool."
]

for tc in test_cases:
    print("IN :", tc)
    print("OUT:", _escape_latex(tc))
    print()

