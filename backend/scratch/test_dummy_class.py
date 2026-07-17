import asyncio
from app.services.template_filler import _fill_custom_template_naive
import os

def generate_dummy_class(cls_name, work_dir):
    dummy_cls = f"""\\NeedsTeXFormat{{LaTeX2e}}
\\ProvidesClass{{{cls_name}}}[2025/01/01 Robust Dummy {cls_name} class fallback]
\\DeclareOption*{{\\PassOptionsToClass{{\\CurrentOption}}{{article}}}}
\\ProcessOptions\\relax
\\LoadClass[11pt,a4paper]{{article}}
\\RequirePackage{{amsmath,amssymb,amsfonts,amsthm}}
\\RequirePackage{{graphicx}}
\\RequirePackage{{geometry}}
\\RequirePackage{{xcolor}}
\\RequirePackage{{hyperref}}

% Mock common publisher environments
\\newenvironment{{keywords}}{{\\vspace{{0.5em}}\\noindent\\textbf{{Keywords: }}}}{{\\par}}
\\newenvironment{{IEEEkeywords}}{{\\vspace{{0.5em}}\\noindent\\textbf{{Keywords: }}}}{{\\par}}
\\newenvironment{{acknowledgements}}{{\\vspace{{0.5em}}\\noindent\\textbf{{Acknowledgements: }}}}{{\\par}}

% Mock common publisher commands
\\newcommand{{\\articletype}}[1]{{}}
\\newcommand{{\\affiliation}}[1]{{\\date{{#1}}}}
\\newcommand{{\\printcredits}}{{}}
\\newcommand{{\\corrauthor}}[1]{{}}
\\newcommand{{\\email}}[1]{{}}
\\newcommand{{\\address}}[1]{{}}
\\newcommand{{\\history}}[1]{{}}
\\newcommand{{\\received}}[1]{{}}
\\newcommand{{\\revised}}[1]{{}}
\\newcommand{{\\accepted}}[1]{{}}
"""
    with open(os.path.join(work_dir, f"{cls_name}.cls"), "w") as f:
        f.write(dummy_cls)

async def test():
    with open('/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/backend/storage/templates/16c3493e-03eb-4531-96dc-a23e0b2c2cb0/interacttfqsample.tex', 'r') as f:
        template_code = f.read()

    latex_content = _fill_custom_template_naive(
        template_code=template_code,
        title="My Test Title",
        authors="Test Author",
        sections=[],
        sections_by_type={},
        image_filenames=[]
    )
    
    os.makedirs("scratch/test_fallback", exist_ok=True)
    with open("scratch/test_fallback/main.tex", "w") as f:
        f.write(latex_content)
        
    generate_dummy_class("interact", "scratch/test_fallback")
    
    os.system("cd scratch/test_fallback && tectonic main.tex")

if __name__ == "__main__":
    asyncio.run(test())
