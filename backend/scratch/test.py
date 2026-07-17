import base64
import os
import subprocess

os.makedirs("scratch/thumbnails3", exist_ok=True)
dummy_jpeg_b64 = "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA="
with open("scratch/thumbnails3/cas-email.jpeg", "wb") as f:
    f.write(base64.b64decode(dummy_jpeg_b64))

tex = r"""\documentclass{article}
\usepackage{graphicx}
\begin{document}
Hello \includegraphics{thumbnails3/cas-email.jpeg}
\end{document}
"""
with open("scratch/test3.tex", "w") as f:
    f.write(tex)

subprocess.run(["tectonic", "scratch/test3.tex"])
