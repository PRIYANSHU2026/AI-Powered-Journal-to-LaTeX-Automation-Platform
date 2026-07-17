import base64
import os
import subprocess

pdf = b"""%PDF-1.4
1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj
2 0 obj
<< /Type /Pages /Kids [3 0 R] /Count 1 >>
endobj
3 0 obj
<< /Type /Page /Parent 2 0 R /MediaBox [0 0 1 1] /Resources << >> /Contents 4 0 R >>
endobj
4 0 obj
<< /Length 0 >>
stream
endstream
endobj
xref
0 5
0000000000 65535 f 
0000000009 00000 n 
0000000058 00000 n 
0000000117 00000 n 
0000000214 00000 n 
trailer
<< /Size 5 /Root 1 0 R >>
startxref
265
%%EOF
"""

with open("scratch/dummy2.pdf", "wb") as f:
    f.write(pdf)

tex = r"""\documentclass{article}
\usepackage{graphicx}
\begin{document}
Hello \includegraphics{dummy2.pdf}
\end{document}
"""
with open("scratch/test_pdf2.tex", "w") as f:
    f.write(tex)

subprocess.run(["tectonic", "scratch/test_pdf2.tex"])
