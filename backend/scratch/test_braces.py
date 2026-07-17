def balance_latex_braces(text: str) -> str:
    """Ensure { and } are balanced in the text.
    If there are unclosed {, append } at the end.
    If there are extra }, remove them (or replace with escaped \}).
    """
    stack_count = 0
    result = []
    
    i = 0
    while i < len(text):
        c = text[i]
        if c == '\\' and i + 1 < len(text) and text[i+1] in ['{', '}']:
            result.append(text[i:i+2])
            i += 2
            continue
            
        if c == '{':
            stack_count += 1
            result.append(c)
        elif c == '}':
            if stack_count > 0:
                stack_count -= 1
                result.append(c)
            else:
                # Extra closing brace! Escape it to avoid crash
                result.append(r'\}')
        else:
            result.append(c)
        i += 1
        
    # Close any unclosed braces
    if stack_count > 0:
        result.append('}' * stack_count)
        
    return "".join(result)

print(balance_latex_braces(r"\subsection{Hello**"))
print(balance_latex_braces(r"This is } an extra } brace"))
print(balance_latex_braces(r"Balanced { is } fine"))
