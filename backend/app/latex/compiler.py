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

    # pdfTeX/XeTeX (and therefore tectonic) can only embed PDF, PNG, JPEG
    # and EPS. Anything else -- TIFF, WMF/EMF, BMP, GIF -- fails with
    # "Cannot determine size of graphic ... (no BoundingBox)". Word
    # documents routinely embed exactly those (a .docx carrying TIFF
    # figures and a WMF chart was the case that surfaced this), and the
    # DOCX parser stores them under their original extension, so the
    # generated \includegraphics pointed at a file LaTeX could never read.
    _LATEX_SAFE_IMAGE_EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".eps"}

    def _stage_image(self, img_path: str, img_name: str, work_dir: str) -> str | None:
        """Copy one image into work_dir, converting it to PNG first when
        its format is not something LaTeX can embed.

        Returns the FINAL filename in work_dir (which may differ from
        img_name when a conversion happened) so the caller can rewrite the
        document's \\includegraphics reference to match, or None if the
        image is unusable and its reference should be dropped instead.
        """
        base, ext = os.path.splitext(img_name)
        ext = ext.lower()
        dest = os.path.join(work_dir, img_name)

        if ext in self._LATEX_SAFE_IMAGE_EXTS:
            try:
                shutil.copy2(img_path, dest)
                return img_name
            except Exception as e:
                logger.warning(f"Could not copy image {img_name}: {e}")
                return None

        png_name = f"{base}.png"
        try:
            from PIL import Image
            with Image.open(img_path) as im:
                # Flatten anything with transparency/palette to RGB so the
                # PNG is universally embeddable.
                if im.mode not in ("RGB", "L"):
                    im = im.convert("RGB")
                im.save(os.path.join(work_dir, png_name), "PNG")
            logger.info("Converted unsupported image %s -> %s for LaTeX", img_name, png_name)
            return png_name
        except Exception as e:
            # WMF/EMF are vector formats Pillow can only read through an
            # external renderer that isn't present on most systems. Losing
            # one figure is far better than failing the whole compile, so
            # the caller drops the reference rather than pointing at a file
            # LaTeX will choke on.
            logger.warning("Could not convert image %s to PNG (%s); dropping its reference", img_name, e)
            return None

    def _stage_images(self, image_files: list, work_dir: str, latex_content: str) -> str:
        """Stage every image and rewrite \\includegraphics references for
        any that had to be renamed (or dropped) during conversion."""
        if not image_files:
            return latex_content

        import re as _re
        for img_data in image_files:
            if isinstance(img_data, str):
                img_path, img_name = img_data, os.path.basename(img_data)
            else:
                img_path = img_data.get("path") or img_data.get("filepath", "")
                img_name = img_data.get("name") or os.path.basename(img_path)
            if not img_path or not os.path.exists(img_path):
                continue

            final_name = self._stage_image(img_path, img_name, work_dir)
            if final_name == img_name:
                continue

            pattern = _re.compile(
                r'(\\includegraphics(?:\[[^\]]*\])?\{)[^}]*?' + _re.escape(img_name) + r'(\})'
            )
            if final_name:
                latex_content = pattern.sub(lambda m: m.group(1) + final_name + m.group(2), latex_content)
            else:
                latex_content = pattern.sub(
                    lambda m: '{}% unsupported image omitted: {}{}'.format('', img_name, ''), latex_content
                )
        return latex_content

    def _generate_dummy_class(self, cls_name: str, target_dir: str):
        """Write a permissive stand-in .cls when a custom template's real
        class file is missing (e.g. a journal-specific .cls the user's
        template upload didn't include, or a name typo'd in \\documentclass)
        -- falls back to plain `article` semantics plus mocked-out
        publisher commands/environments so the document still compiles
        instead of hard-failing with "File `X.cls' not found."."""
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

    def _generate_dummy_sty(self, sty_name: str, target_dir: str):
        """Write a no-op stand-in .sty when a custom template's package
        file is missing, so \\usepackage{X} doesn't hard-fail the compile."""
        dummy_sty = f"\\ProvidesPackage{{{sty_name}}}[2025/01/01 Dummy package fallback]\n"
        with open(os.path.join(target_dir, f"{sty_name}.sty"), "w", encoding="utf-8") as f:
            f.write(dummy_sty)

    def _find_missing_cls_sty(self, log: str) -> tuple[str | None, str | None]:
        """Scan a LaTeX log for the first missing .cls/.sty file names."""
        import re
        missing_cls = None
        missing_sty = None
        m_cls = re.search(r"! LaTeX Error: File [`'](.*?)\.cls' not found", log)
        if m_cls:
            missing_cls = m_cls.group(1).strip()
        m_sty = re.search(r"! LaTeX Error: File [`'](.*?)\.sty' not found", log)
        if m_sty:
            missing_sty = m_sty.group(1).strip()
        return missing_cls, missing_sty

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

        # 1. First, check for local Tectonic portable executable, else system tectonic
        backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../"))
        local_tectonic = os.path.join(backend_dir, "tectonic.exe") if os.name == 'nt' else os.path.join(backend_dir, "tectonic")
        tectonic_cmd = local_tectonic if os.path.exists(local_tectonic) else self._find_command("tectonic")

        tectonic_timed_out = False
        if tectonic_cmd:
            result = self._compile_with_tectonic(tectonic_cmd, latex_content, bibtex_content, output_dir, image_files, template_dir)
            if not result.get("timed_out") or not self.pdflatex_cmd:
                return result
            # Tectonic fetches LaTeX packages over HTTP on demand rather than
            # using one offline bundle, so it timing out with zero progress
            # is a strong signal of a blocked/very restrictive network
            # (corporate firewall, antivirus HTTPS inspection), not just a
            # slow document -- waiting even longer wouldn't help that case.
            # pdflatex has no such network dependency, and (see below) now
            # has the same missing-.cls/.sty recovery tectonic does, so it's
            # a genuinely usable fallback here rather than just a worse one.
            tectonic_timed_out = True
            logger.warning("Tectonic timed out fetching packages over the network; falling back to pdflatex")

        # 2. Fallback to pdflatex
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

            # Copy image files to root working directory, converting any
            # format LaTeX can't embed (TIFF/WMF/BMP/...) to PNG and
            # rewriting the document's references to match.
            latex_content = self._stage_images(image_files, work_dir, latex_content)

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

            # Run compilation pipeline: pdflatex -> bibtex -> pdflatex -> pdflatex.
            # Wrapped in a retry loop that mirrors _compile_with_tectonic's:
            # pdflatex has no native equivalent of tectonic's own missing-file
            # recovery, so a custom template referencing a .cls/.sty that
            # wasn't actually included in the upload (or was misnamed) used
            # to be an unconditional, unrecoverable "Emergency stop" here --
            # generate a permissive dummy stand-in and retry the whole 3-pass
            # sequence from the top, same as tectonic already does.
            max_retries = 3
            for attempt in range(max_retries + 1):
                errors = []
                full_log = (
                    ["=== Tectonic timed out fetching packages over the network; falling back to pdflatex ==="]
                    if tectonic_timed_out else []
                )

                # First pdflatex pass
                result = self._run_pdflatex(work_dir, tex_path)
                full_log.append(f"=== First pdflatex pass ===\n{result['output']}")
                errors.extend(result.get("errors", []))

                # BibTeX pass (if .bib file exists)
                if bibtex_content and self.bibtex_cmd:
                    result = self._run_bibtex(work_dir)
                    full_log.append(f"=== BibTeX pass ===\n{result['output']}")

                # Second pdflatex pass
                result = self._run_pdflatex(work_dir, tex_path)
                full_log.append(f"=== Second pdflatex pass ===\n{result['output']}")
                errors.extend(result.get("errors", []))

                # Third pdflatex pass (final)
                result = self._run_pdflatex(work_dir, tex_path)
                full_log.append(f"=== Third pdflatex pass ===\n{result['output']}")
                errors.extend(result.get("errors", []))

                # Detect a missing .cls/.sty BEFORE trusting a produced PDF
                # as real success -- see the identical, directly-confirmed
                # issue in _compile_with_tectonic's loop for why checking
                # pdf_path first is unsafe in general (that engine's
                # continue-on-errors mode can emit a PDF despite a missing
                # class; pdflatex's nonstopmode is usually more binary
                # about it, but checking in this order costs nothing and
                # closes the same class of bug on this path too).
                # Detect against `errors` (built from _extract_errors on
                # each pass's FULL, untruncated stdout), not `full_log`
                # (which stores only the last 3000 chars of each pass for
                # display) -- a long preamble of package-loading noise
                # before a missing .cls/.sty is hit could otherwise push
                # the actual error message out of the truncated window and
                # silently defeat this retry.
                if attempt < max_retries:
                    missing_cls, missing_sty = self._find_missing_cls_sty("\n".join(errors))
                    if missing_cls:
                        logger.warning(f"pdflatex: '{missing_cls}.cls' not found, generating dummy fallback and retrying")
                        self._generate_dummy_class(missing_cls, work_dir)
                        continue
                    elif missing_sty:
                        logger.warning(f"pdflatex: '{missing_sty}.sty' not found, generating dummy fallback and retrying")
                        self._generate_dummy_sty(missing_sty, work_dir)
                        continue

                # Check if PDF was generated
                pdf_path = os.path.join(work_dir, "main.pdf")
                if os.path.exists(pdf_path):
                    return {
                        "success": True,
                        "pdf_path": pdf_path,
                        "log": "\n".join(full_log),
                        "errors": errors,
                    }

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

            # Same conversion pass as the pdflatex path -- see _stage_images.
            # MUST run before main.tex is written: converting e.g. a TIFF to
            # PNG renames the file, and the matching \includegraphics rewrite
            # only reaches the compiler if it lands in the file on disk.
            latex_content = self._stage_images(image_files, work_dir, latex_content)

            with open(tex_path, "w", encoding="utf-8") as f:
                f.write(latex_content)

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

            # _generate_dummy_class/_generate_dummy_sty are shared instance
            # methods (see top of class) -- also used by the pdflatex
            # fallback path in compile(), so a missing custom-template
            # class/package file recovers the same way regardless of which
            # engine ends up being used on a given machine.
            max_retries = 3
            for attempt in range(max_retries + 1):
                # Unlike pdflatex/a full TeX Live install, tectonic fetches
                # individual package files over HTTP on demand (a small
                # local cache, not one big offline bundle) -- so a slow or
                # restrictive network (corporate firewall, antivirus deep
                # packet inspection, blocked outbound HTTPS) can stall
                # this indefinitely. 180s gives a genuinely slow-but-working
                # connection a fair shot; TimeoutExpired is caught below
                # (not left to the generic except Exception) specifically
                # so compile() can fall back to pdflatex instead of just
                # failing outright when the network looks blocked rather
                # than merely slow.
                try:
                    result = subprocess.run(
                        [tectonic_cmd, "-X", "compile", "-Z", "continue-on-errors", "main.tex"],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=180,
                        cwd=work_dir,
                    )
                except subprocess.TimeoutExpired:
                    return {
                        "success": False,
                        "pdf_path": None,
                        "timed_out": True,
                        "log": "Tectonic timed out -- it fetches LaTeX packages over the network on first use, "
                               "so this usually means a slow or blocked internet connection rather than a document problem.",
                        "errors": ["Tectonic compilation timed out (likely a network/firewall issue reaching its package server)."],
                    }

                log_output = f"=== Tectonic pass ===\n{result.stdout}\n{result.stderr}"
                errors = self._extract_errors(result.stderr or result.stdout)

                # Check for a missing .cls/.sty BEFORE trusting a produced
                # PDF as real success. -Z continue-on-errors means tectonic
                # very often still writes SOME main.pdf even after a fatal
                # "File X.cls not found" -- confirmed directly: a minimal
                # \documentclass{missingclass} document with nothing but a
                # \begin{thebibliography} produced a "successful" main.pdf
                # on the very FIRST attempt despite thebibliography being
                # entirely undefined (no class ever loaded to provide it),
                # which meant this retry loop's dummy-class generation
                # below could never even trigger -- the pdf_path check used
                # to run first and return immediately. A real document
                # built on that PDF would be missing content silently
                # instead of erroring, which is worse than failing loudly.
                missing_cls, missing_sty = self._find_missing_cls_sty("\n".join(errors))
                if (missing_cls or missing_sty) and attempt < max_retries:
                    if missing_cls:
                        self._generate_dummy_class(missing_cls, work_dir)
                    else:
                        self._generate_dummy_sty(missing_sty, work_dir)
                    continue

                pdf_path = os.path.join(work_dir, "main.pdf")
                if os.path.exists(pdf_path):
                    return {"success": True, "pdf_path": pdf_path, "log": log_output, "errors": errors}

                # No PDF and no (further-retryable) missing file detected.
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
