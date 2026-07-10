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
            # Fallback: sometimes there's no closing backticks, or just \documentclass
            doc_idx = latex_content.find("\\documentclass")
            if doc_idx != -1:
                latex_content = latex_content[doc_idx:]

        if not self.pdflatex_cmd:
            # Check for tectonic
            tectonic_cmd = self._find_command("tectonic")
            if tectonic_cmd:
                return self._compile_with_tectonic(tectonic_cmd, latex_content, bibtex_content, output_dir, image_files, template_dir)
            
            return {
                "success": False,
                "pdf_path": None,
                "log": "Neither pdflatex nor tectonic found. Please install TeX Live or tectonic.",
                "errors": ["LaTeX compiler command not found"],
            }

        # Create a temporary working directory
        work_dir = output_dir or tempfile.mkdtemp(prefix="autolatex_")
        os.makedirs(work_dir, exist_ok=True)

        try:
            # Write main.tex
            tex_path = os.path.join(work_dir, "main.tex")
            with open(tex_path, "w") as f:
                f.write(latex_content)

            # Write references.bib if provided
            if bibtex_content:
                bib_path = os.path.join(work_dir, "references.bib")
                with open(bib_path, "w") as f:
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
                import os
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
                        img_path = img_data["path"]
                        img_name = img_data["name"]

                    if os.path.exists(img_path):
                        shutil.copy2(img_path, os.path.join(work_dir, img_name))

            # Run compilation pipeline: pdflatex -> bibtex -> pdflatex -> pdflatex
            errors = []
            full_log = []

            # First pdflatex pass
            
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
            with open(tex_path, "w") as f:
                f.write(latex_content)

            if bibtex_content:
                bib_path = os.path.join(work_dir, "references.bib")
                with open(bib_path, "w") as f:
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

            result = subprocess.run(
                [tectonic_cmd, "-X", "compile", "-Z", "continue-on-errors", "main.tex"],
                capture_output=True,
                text=True,
                timeout=120,
                cwd=work_dir,
            )
            
            log_output = f"=== Tectonic pass ===\n{result.stdout}\n{result.stderr}"
            errors = self._extract_errors(result.stderr or result.stdout)
            
            pdf_path = os.path.join(work_dir, "main.pdf")
            if os.path.exists(pdf_path):
                return {"success": True, "pdf_path": pdf_path, "log": log_output, "errors": errors}
            else:
                return {"success": False, "pdf_path": None, "log": log_output, "errors": errors or ["PDF was not generated"]}
                
        except Exception as e:
            logger.error(f"Tectonic error: {e}")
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
