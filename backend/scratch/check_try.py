with open("scratch/compiler.py", "r") as f:
    lines = f.readlines()
for i, line in enumerate(lines):
    stripped = line.strip()
    if stripped.startswith("try:"):
        print(f"L{i+1}: try ({len(line) - len(line.lstrip())})")
    elif stripped.startswith("except ") or stripped.startswith("except:"):
        print(f"L{i+1}: except ({len(line) - len(line.lstrip())})")
