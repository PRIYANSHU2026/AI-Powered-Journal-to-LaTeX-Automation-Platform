import asyncio
import os
import sys

# Add backend to path
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from app.latex.compiler import LatexCompiler

async def run_test():
    with open("scratch/failed.tex", "r") as f:
        latex_content = f.read()

    # Apply the same sanitization that /compile uses
    from app.api.v1.latex import _sanitize_final_latex
    sanitized = _sanitize_final_latex(latex_content)

    compiler = LatexCompiler()
    result = compiler.compile_with_validation(sanitized, image_files=[])
    
    print("Success:", result["success"])
    if not result["success"]:
        print("Errors:", result.get("errors"))
        print("Log sample:")
        print(result.get("log", "")[-1000:])
    else:
        print("PDF generated at:", result["pdf_path"])

if __name__ == "__main__":
    asyncio.run(run_test())
