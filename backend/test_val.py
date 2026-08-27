import re

with open("backend/latest_failed.tex") as f:
    latex_content = f.read()

gen_sections = len(re.findall(r'\\section\*?\{', latex_content))
gen_figures = len(re.findall(r'\\begin\{figure\*?\}', latex_content))
gen_tables = len(re.findall(r'\\begin\{table\*?\}', latex_content))
gen_equations = len(re.findall(r'\\begin\{equation\*?\}', latex_content))

print("Sections:", gen_sections)
print("Figures:", gen_figures)
print("Tables:", gen_tables)
print("Equations:", gen_equations)
