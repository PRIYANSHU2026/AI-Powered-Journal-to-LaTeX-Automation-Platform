"""LaTeX compilation engine using pdflatex and bibtex."""

import logging
import os
import subprocess
import tempfile
import shutil

logger = logging.getLogger(__name__)


class LatexCompiler:
    """Compiles LaTeX source into PDF using pdflatex + bibtex."""

    def __init__(self):
        self.pdflatex_cmd = self._find_command("pdflatex")
        self.bibtex_cmd = self._find_command("bibtex")

    def _find_command(self, cmd: str) -> str | None:
        """Find the full path to a command."""
        result = shutil.which(cmd)
        return result

    def compile(
        self,
        latex_content: str,
        bibtex_content: str | None = None,
        output_dir: str | None = None,
        image_files: list | None = None,
        template_dir: str | None = None,
    ) -> dict:
        """
        Compile LaTeX source to PDF.

        Returns dict with: success, pdf_path, log, errors
        """
        import re
        
        # Extract the latex code if it's wrapped in a markdown block at the very beginning
        latex_match = re.search(r"^\s*```(?:latex|tex)\s*(.*?)\s*```", latex_content, flags=re.DOTALL | re.IGNORECASE)
        if latex_match:
            latex_content = latex_match.group(1)
        else:
            # Fallback: if there's no closing backticks, but we have opening backticks
            fallback_match = re.search(r"^\s*```(?:latex|tex)\s*(.*)", latex_content, flags=re.DOTALL | re.IGNORECASE)
            if fallback_match:
                latex_content = fallback_match.group(1)
            else:
                # Strip any conversational AI text before the actual \documentclass
                # Only match \documentclass if it's at the start of a line (ignoring whitespace)
                doc_match = re.search(r"^[ \t]*\\documentclass", latex_content, flags=re.MULTILINE)
                if doc_match:
                    latex_content = latex_content[doc_match.start():]

        # 1. First, check for local Tectonic portable executable
        backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../"))
        local_tectonic = os.path.join(backend_dir, "tectonic.exe") if os.name == 'nt' else os.path.join(backend_dir, "tectonic")
        
        if os.path.exists(local_tectonic):
            return self._compile_with_tectonic(local_tectonic, latex_content, bibtex_content, output_dir, image_files, template_dir)

        # 2. Check for system tectonic
        tectonic_cmd = self._find_command("tectonic")
        if tectonic_cmd:
            return self._compile_with_tectonic(tectonic_cmd, latex_content, bibtex_content, output_dir, image_files, template_dir)

        # 3. Fallback to pdflatex
        if not self.pdflatex_cmd:
            return {
                "success": False,
                "pdf_path": None,
                "log": "Neither local tectonic, system tectonic, nor pdflatex found. Please run install.bat to download the compiler.",
                "errors": ["LaTeX compiler command not found"],
            }

        # Create a temporary working directory
        work_dir = output_dir or tempfile.mkdtemp(prefix="autolatex_")
        os.makedirs(work_dir, exist_ok=True)

        try:
            tex_path = os.path.join(work_dir, "main.tex")

            # Write references.bib if provided. encoding='utf-8' is required
            # explicitly everywhere in this file -- Windows' open() defaults
            # to the system's active code page (commonly cp1252) rather than
            # UTF-8, which raises UnicodeEncodeError the moment the content
            # has a character outside that codepage (a math symbol, an
            # en-dash, a non-Latin name) -- invisible on Mac/Linux, whose
            # default IS UTF-8, until tested on Windows.
            if bibtex_content:
                bib_path = os.path.join(work_dir, "references.bib")
                with open(bib_path, "w", encoding="utf-8") as f:
                    f.write(bibtex_content)

            # Copy template files (e.g. .cls, .sty, .bst) if custom template is used
            if template_dir and os.path.exists(template_dir):
                for item in os.listdir(template_dir):
                    item_path = os.path.join(template_dir, item)
                    if os.path.isfile(item_path):
                        # Don't overwrite main.tex if it exists in the template
                        if item.lower() != "main.tex":
                            shutil.copy2(item_path, os.path.join(work_dir, item))

            # Robust fallback for Springer sn-jnl class if it wasn't provided in the template_dir
            if "sn-jnl" in latex_content and not os.path.exists(os.path.join(work_dir, "sn-jnl.cls")):
                springer_assets = os.path.abspath(os.path.join(os.path.dirname(__file__), "../journal_templates/assets/springer"))
                if os.path.exists(springer_assets):
                    for item in os.listdir(springer_assets):
                        item_path = os.path.join(springer_assets, item)
                        if os.path.isfile(item_path):
                            shutil.copy2(item_path, os.path.join(work_dir, item))

            # Copy image files to root working directory
            if image_files:
                for img_data in image_files:
                    if isinstance(img_data, str):
                        img_path = img_data
                        img_name = os.path.basename(img_path)
                    else:
                        img_path = img_data.get("path") or img_data.get("filepath", "")
                        img_name = img_data.get("name") or os.path.basename(img_path)

                    if img_path and os.path.exists(img_path):
                        shutil.copy2(img_path, os.path.join(work_dir, img_name))

            # Create dummy thumbnail images for Elsevier templates if missing
            thumbnails_dir = os.path.join(work_dir, "thumbnails")
            os.makedirs(thumbnails_dir, exist_ok=True)
            
            # Remove any existing PDF/SVG thumbnails because xdvipdfmx fails to parse 
            # the original Elsevier PDFs (cross-reference stream error).
            for item in os.listdir(thumbnails_dir):
                if item.endswith((".pdf", ".svg", ".eps")):
                    try:
                        os.remove(os.path.join(thumbnails_dir, item))
                    except:
                        pass
                        
            import base64
            dummy_png_b64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
            dummy_jpeg_b64 = "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA="
            for img_name in ["cas-email.jpeg", "cas-url.jpeg", "cas-email.png", "cas-url.png", "cas-email.jpg", "cas-url.jpg"]:
                img_path = os.path.join(thumbnails_dir, img_name)
                if not os.path.exists(img_path):
                    try:
                        with open(img_path, "wb") as f:
                            if img_name.endswith((".jpeg", ".jpg")):
                                f.write(base64.b64decode(dummy_jpeg_b64))
                            else:
                                f.write(base64.b64decode(dummy_png_b64))
                    except:
                        pass
                        
            # Pre-flight check: Comment out missing images in latex_content 
            # to prevent "Division by 0" or "Unable to load picture" graphics errors in Tectonic
            import re
            def replace_missing_graphics(match):
                opts = match.group(1) or ""
                img_path = match.group(2)
                # Check if it exists in work_dir
                extensions = ["", ".png", ".jpg", ".jpeg", ".pdf", ".eps"]
                exists = False
                for ext in extensions:
                    if os.path.exists(os.path.join(work_dir, f"{img_path}{ext}")):
                        exists = True
                        break
                
                if not exists:
                    return f"% Missing image: {match.group(0)}"
                return match.group(0)
                
            latex_content = re.sub(r'\\includegraphics(?:\[(.*?)\])?\{(.*?)\}', replace_missing_graphics, latex_content)
            
            # Write main.tex with missing images commented out
            with open(tex_path, "w", encoding="utf-8") as f:
                f.write(latex_content)

            # Run compilation pipeline: pdflatex -> bibtex -> pdflatex -> pdflatex
            errors = []
            full_log = []

            # First pdflatex pass
            result = self._run_pdflatex(work_dir, tex_path)
            full_log.append(f"=== First pdflatex pass ===\n{result['output']}")
            if not result["success"]:
                errors.extend(result.get("errors", []))

            # BibTeX pass (if .bib file exists)
            if bibtex_content and self.bibtex_cmd:
                result = self._run_bibtex(work_dir)
                full_log.append(f"=== BibTeX pass ===\n{result['output']}")

            # Second pdflatex pass
            result = self._run_pdflatex(work_dir, tex_path)
            full_log.append(f"=== Second pdflatex pass ===\n{result['output']}")

            # Third pdflatex pass (final)
            result = self._run_pdflatex(work_dir, tex_path)
            full_log.append(f"=== Third pdflatex pass ===\n{result['output']}")

            # Check if PDF was generated
            pdf_path = os.path.join(work_dir, "main.pdf")
            if os.path.exists(pdf_path):
                return {
                    "success": True,
                    "pdf_path": pdf_path,
                    "log": "\n".join(full_log),
                    "errors": errors,
                }
            else:
                return {
                    "success": False,
                    "pdf_path": None,
                    "log": "\n".join(full_log),
                    "errors": errors or ["PDF was not generated"],
                }

        except Exception as e:
            logger.error(f"Compilation error: {e}")
            return {
                "success": False,
                "pdf_path": None,
                "log": str(e),
                "errors": [str(e)],
            }

    def _compile_with_tectonic(self, tectonic_cmd: str, latex_content: str, bibtex_content: str | None, output_dir: str | None, image_files: list[str] | None, template_dir: str | None = None) -> dict:
        """Compile using tectonic (single pass, handles bibtex automatically)."""
        work_dir = output_dir or tempfile.mkdtemp(prefix="autolatex_")
        os.makedirs(work_dir, exist_ok=True)
        
        try:
            tex_path = os.path.join(work_dir, "main.tex")
            with open(tex_path, "w", encoding="utf-8") as f:
                f.write(latex_content)

            if bibtex_content:
                bib_path = os.path.join(work_dir, "references.bib")
                with open(bib_path, "w", encoding="utf-8") as f:
                    f.write(bibtex_content)

            # Copy template files (e.g. .cls, .sty, .bst) if custom template is used
            if template_dir and os.path.exists(template_dir):
                for item in os.listdir(template_dir):
                    item_path = os.path.join(template_dir, item)
                    if os.path.isfile(item_path):
                        # Don't overwrite main.tex if it exists in the template
                        if item.lower() != "main.tex":
                            shutil.copy2(item_path, os.path.join(work_dir, item))

            if image_files:
                for img_data in image_files:
                    if isinstance(img_data, str):
                        img_path = img_data
                        img_name = os.path.basename(img_path)
                    else:
                        img_path = img_data["path"]
                        img_name = img_data["name"]

                    if os.path.exists(img_path):
                        shutil.copy2(img_path, os.path.join(work_dir, img_name))
            
            # Create dummy thumbnail images for Elsevier templates if missing
            thumbnails_dir = os.path.join(work_dir, "thumbnails")
            os.makedirs(thumbnails_dir, exist_ok=True)
            
            # Remove any existing PDF/SVG thumbnails because xdvipdfmx fails to parse 
            # the original Elsevier PDFs (cross-reference stream error).
            for item in os.listdir(thumbnails_dir):
                if item.endswith((".pdf", ".svg", ".eps")):
                    try:
                        os.remove(os.path.join(thumbnails_dir, item))
                    except:
                        pass
                        
            import base64
            dummy_png_b64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
            dummy_jpeg_b64 = "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA="
            for img_name in ["cas-email.jpeg", "cas-url.jpeg", "cas-email.png", "cas-url.png", "cas-email.jpg", "cas-url.jpg"]:
                img_path = os.path.join(thumbnails_dir, img_name)
                if not os.path.exists(img_path):
                    try:
                        with open(img_path, "wb") as f:
                            if img_name.endswith((".jpeg", ".jpg")):
                                f.write(base64.b64decode(dummy_jpeg_b64))
                            else:
                                f.write(base64.b64decode(dummy_png_b64))
                    except:
                        pass
            # Create dummy images for missing includegraphics to prevent tectonic fatal errors
            import re
            import base64
            
            # 1x1 transparent PNG base64
            dummy_png_b64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
            
            graphics_matches = re.finditer(r"\\includegraphics(?:\[.*?\])?\{(.*?)\}", latex_content)
            for match in graphics_matches:
                img_name = match.group(1).strip()
                # Remove extensions if none provided, but let's just check if file exists
                # Tectonic usually looks for img_name or img_name.png, img_name.jpg
                target_path = os.path.join(work_dir, img_name)
                
                # If the image doesn't exist in the work_dir, create a dummy
                if not os.path.exists(target_path):
                    # If it has no extension, assume .png
                    if not os.path.splitext(target_path)[1]:
                        target_path += '.png'
                        
                    if not os.path.exists(target_path):
                        try:
                            # Create directory if necessary (e.g. images/fig1.png)
                            os.makedirs(os.path.dirname(target_path), exist_ok=True)
                            with open(target_path, "wb") as img_file:
                                img_file.write(base64.b64decode(dummy_png_b64))
                        except Exception as e:
                            logger.warning(f"Could not create dummy image {target_path}: {e}")

            def _generate_dummy_class(cls_name: str, target_dir: str):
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
                with open(os.path.join(target_dir, f"{cls_name}.cls"), "w", encoding="utf-8") as f:
                    f.write(dummy_cls)

            def _generate_dummy_sty(sty_name: str, target_dir: str):
                dummy_sty = f"\\ProvidesPackage{{{sty_name}}}[2025/01/01 Dummy package fallback]\n"
                with open(os.path.join(target_dir, f"{sty_name}.sty"), "w", encoding="utf-8") as f:
                    f.write(dummy_sty)

            max_retries = 3
            for attempt in range(max_retries + 1):
                result = subprocess.run(
                    [tectonic_cmd, "-X", "compile", "-Z", "continue-on-errors", "main.tex"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=120,
                    cwd=work_dir,
                )
                
                log_output = f"=== Tectonic pass ===\n{result.stdout}\n{result.stderr}"
                errors = self._extract_errors(result.stderr or result.stdout)
                
                pdf_path = os.path.join(work_dir, "main.pdf")
                if os.path.exists(pdf_path):
                    return {"success": True, "pdf_path": pdf_path, "log": log_output, "errors": errors}
                
                # If failed, detect missing files and generate dummy fallbacks to bypass the crash
                if attempt < max_retries:
                    missing_cls = None
                    missing_sty = None
                    
                    for err in errors:
                        m_cls = re.search(r"! LaTeX Error: File [\`'](.*?)\.cls' not found", err)
                        if m_cls and not missing_cls:
                            missing_cls = m_cls.group(1).strip()
                            
                        m_sty = re.search(r"! LaTeX Error: File [\`'](.*?)\.sty' not found", err)
                        if m_sty and not missing_sty:
                            missing_sty = m_sty.group(1).strip()
                            
                    if missing_cls:
                        _generate_dummy_class(missing_cls, work_dir)
                        continue
                    elif missing_sty:
                        _generate_dummy_sty(missing_sty, work_dir)
                        continue
                        
                # Break out of loop if no missing files were found or max retries exceeded
                return {"success": False, "pdf_path": None, "log": log_output, "errors": errors or ["PDF was not generated"]}
            
        except Exception as e:
            import logging
            logging.error(f"Tectonic error: {e}")
            return {"success": False, "pdf_path": None, "log": str(e), "errors": [str(e)]}
            
    def _run_pdflatex(self, work_dir: str, tex_path: str) -> dict:
        """Run a single pdflatex pass."""
        try:
            result = subprocess.run(
                [
                    self.pdflatex_cmd,
                    "-interaction=nonstopmode",
                    "-output-directory", work_dir,
                    tex_path,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                cwd=work_dir,
            )
            errors = self._extract_errors(result.stdout)
            return {
                "success": result.returncode == 0,
                "output": result.stdout[-3000:] if len(result.stdout) > 3000 else result.stdout,
                "errors": errors,
            }
        except subprocess.TimeoutExpired:
            return {"success": False, "output": "Compilation timed out", "errors": ["Timeout"]}
        except Exception as e:
            return {"success": False, "output": str(e), "errors": [str(e)]}

    def _run_bibtex(self, work_dir: str) -> dict:
        """Run bibtex."""
        try:
            result = subprocess.run(
                [self.bibtex_cmd, "main"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                cwd=work_dir,
            )
            return {
                "success": result.returncode == 0,
                "output": result.stdout,
            }
        except Exception as e:
            return {"success": False, "output": str(e)}

    def _extract_errors(self, log: str) -> list[str]:
        """Extract error messages from LaTeX log output."""
        errors = []
        for line in log.split("\n"):
            if line.startswith("!") or "Error" in line:
                errors.append(line.strip())
        return errors


latex_compiler = LatexCompiler()
