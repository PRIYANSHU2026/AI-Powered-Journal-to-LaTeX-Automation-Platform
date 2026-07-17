def test(text):
    result = []
    i = 0
    stack_count = 0
    while i < len(text):
        ch = text[i]
        if ch == '\\':
            if i + 1 < len(text):
                next_char = text[i+1]
                if next_char.isalpha() or next_char in ['%', '&', '$', '#', '_', '{', '}']:
                    result.append(ch)
                    result.append(next_char)
                    i += 2
                    continue
                else:
                    result.append(r'\textbackslash{}')
            else:
                result.append(r'\textbackslash{}')
        elif ch == '{':
            stack_count += 1
            result.append(ch)
        elif ch == '}':
            if stack_count > 0:
                stack_count -= 1
                result.append(ch)
            else:
                result.append(r'\}')
        else:
            result.append(ch)
        i += 1
    
    if stack_count > 0:
        result.append('}' * stack_count)
    return "".join(result)

print(test(r"\textbf{Hello}"))
print(test(r"\subsection{Results**"))
print(test(r"Extra \{ brace \} }"))
print(test(r"{Nested { braces }"))
