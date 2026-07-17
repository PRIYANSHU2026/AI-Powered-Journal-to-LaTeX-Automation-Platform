import asyncio
import json
from app.services.template_filler import fill_template
from app.agents.author_agent import author_agent

custom_template_code = r'''\documentclass[a4paper,fleqn]{cas-sc}
\usepackage[authoryear,longnamesfirst]{natbib}
\begin{document}
\let\WriteBookmarks\relax
\def\floatpagepagefraction{1}
\def\textpagefraction{.001}
\title [mode = title]{}
\author[1]{}
\ead{}
\affiliation[1]{organization={}, city={}, postcode={}, country={}}
\begin{abstract}
\end{abstract}
\maketitle
\section{}
\begin{thebibliography}{10}
\end{thebibliography}
\end{document}
'''

classified = {
    "title": "Predicting Enzyme Property Alterations: A Machine Learning Framework",
    "authors": "Priyanshu Tiwari \n S. Ambareesh",
    "sections": [
        {"type": "abstract", "content": "This is an abstract."},
        {"type": "introduction", "content": "This is the introduction."}
    ]
}

async def test():
    extracted_authors = [
        {"name": "Priyanshu Tiwari", "affiliation": "SMVIT", "email": "priyanshu@example.com"},
        {"name": "S. Ambareesh", "affiliation": "SMVIT", "email": "ambareesh@example.com"}
    ]
    classified["authors"] = author_agent.format_standard(extracted_authors)

    latex_code = fill_template(
        classified=classified,
        template_type="custom",
        image_filenames=[],
        custom_template_code=custom_template_code,
    )
    
    with open('scratch/test_custom.tex', 'w') as f:
        f.write(latex_code)
        
    print("Generated test_custom.tex")

asyncio.run(test())
