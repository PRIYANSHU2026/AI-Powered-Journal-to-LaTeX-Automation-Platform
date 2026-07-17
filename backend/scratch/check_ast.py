import ast
import sys

with open("scratch/compiler.py", "r") as f:
    source = f.read()

try:
    ast.parse(source)
    print("Syntax is valid!")
except SyntaxError as e:
    print(f"SyntaxError at line {e.lineno}, offset {e.offset}: {e.msg}")
    print(f"Line text: {e.text}")
