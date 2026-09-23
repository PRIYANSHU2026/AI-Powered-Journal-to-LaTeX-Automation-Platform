"""LaTeX compilation engine using pdflatex and bibtex."""

import logging
import os
import re
import subprocess
import tempfile
import shutil

logger = logging.getLogger(__name__)


class LatexCompiler:
    """Compiles LaTeX source into PDF using pdflatex + bibtex."""

    # Journal classes this app actually generates documents against. A
    # local TeX install is only preferred over tectonic when it can already
    # resolve these offline -- see _local_texlive_is_complete.
    _TEXLIVE_PROBE_FILES = ("IEEEtran.cls", "elsarticle.cls", "acmart.cls")

    def __init__(self):
        self.pdflatex_cmd = self._find_command("pdflatex")
        self.xelatex_cmd = self._find_command("xelatex")
        self.bibtex_cmd = self._find_command("bibtex")
        self.kpsewhich_cmd = self._find_command("kpsewhich")
        # latexmk ships with every TeX Live install and is what Overleaf's
        # own compile service runs (services/clsi/app/js/LatexRunner.js:
        # `latexmk -cd -interaction=batchmode -f -pdf`). Preferred over the
        # hand-rolled pdflatex->bibtex->pdflatex->pdflatex sequence below
        # because it works out the real number of passes from the .aux/.fdb
        # state and runs bibtex/biber itself, and because -f keeps going
        # after an error and still emits whatever PDF it can -- several
        # documents that died here as "No pages of output" are ones
        # Overleaf renders, and that flag is most of the difference.
        self.latexmk_cmd = self._find_command("latexmk")

        # LATEX_ENGINE: auto (default) | texlive | tectonic | xelatex | pdflatex
        self.engine_preference = (os.getenv("LATEX_ENGINE") or "auto").strip().lower()

        # XeTeX by default so the local path matches tectonic's engine
        # (tectonic IS XeTeX): same Unicode handling, same font model. Only
        # an explicit LATEX_ENGINE=pdflatex opts into 8-bit pdflatex, whose
        # "Unicode character not set up for use with LaTeX" failures are
        # exactly what the sanitizer's character map exists to paper over.
        if self.engine_preference == "pdflatex":
            self.local_engine_cmd = self.pdflatex_cmd
        else:
            self.local_engine_cmd = self.xelatex_cmd or self.pdflatex_cmd

        self._texlive_complete: bool | None = None

    def _find_command(self, cmd: str) -> str | None:
        """Find the full path to a command."""
        result = shutil.which(cmd)
        return result

    def _local_texlive_is_complete(self) -> bool:
        """True only when the local TeX tree already carries the journal
        classes this app targets.

        Presence of xelatex alone is NOT enough: macOS's install.sh sets up
        BasicTeX, a deliberately minimal distribution that HAS the engine
        but not IEEEtran/elsarticle/acmart. Preferring it there would trade
        tectonic's on-demand package fetching for hard missing-.cls errors.
        A full TeX Live scheme (what install.bat sets up on Windows) passes
        this probe, and for that machine skipping tectonic avoids paying for
        a package-fetch safety net the install already provides.
        """
        if self._texlive_complete is not None:
            return self._texlive_complete

        if not self.kpsewhich_cmd or not self.local_engine_cmd:
            self._texlive_complete = False
            return False
        try:
            result = subprocess.run(
                [self.kpsewhich_cmd, *self._TEXLIVE_PROBE_FILES],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=15,
            )
            found = len([ln for ln in result.stdout.splitlines() if ln.strip()])
            self._texlive_complete = found == len(self._TEXLIVE_PROBE_FILES)
        except Exception as e:
            logger.warning(f"kpsewhich probe for a complete TeX Live failed: {e}")
            self._texlive_complete = False
        return self._texlive_complete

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

    # (marker in the document source, asset directory under
    # app/journal_templates/assets/). See _stage_template_assets.
    _TEMPLATE_ASSET_SETS = (
        ("sn-jnl", "springer"),
        ("IEEEphot", "ieeephot"),
        ("gstarticle", "gstarticle"),
        ("acmart", "acmmanuscript"),
        ("Revista Proyectos Modulares", "revista"),
    )

    @staticmethod
    def _preamble_brace_fault(latex_content: str) -> str | None:
        """Return a human-readable description if the preamble's braces don't
        balance, else None.

        TeX cannot diagnose this usefully. An unclosed brace in the preamble
        makes it scan to end of file looking for the closer, so \\begin{document}
        never runs, no .aux is ever written, and tectonic reports only
        'failed to open input file "main.aux"' -- with no file, no line, and no
        mention of the actual problem (confirmed directly: a document whose
        preamble ended in a dangling "\\usepackage{" produced exactly that and
        nothing else, under both -Z continue-on-errors and a strict re-run).
        Checking it ourselves is the only way to tell the user what is wrong.

        Comment-aware: a '%' comments out the rest of its line, so braces after
        one must not be counted.
        """
        end = latex_content.find("\\begin{document}")
        if end == -1:
            return None

        depth = 0
        offender_line = None
        for lineno, line in enumerate(latex_content[:end].split("\n"), 1):
            # '%' is judged inside the escape-aware scan: a (?<!\\)% lookbehind
            # misreads "\\\\%" -- a line break, then a comment -- as an escaped
            # percent, and would count braces inside that comment.
            code = line
            i = 0
            while i < len(code):
                ch = code[i]
                if ch == "\\":
                    i += 2
                    continue
                if ch == "%":
                    break
                if ch == "{":
                    if depth == 0:
                        offender_line = (lineno, line)
                    depth += 1
                elif ch == "}":
                    depth -= 1
                i += 1

        if depth == 0:
            return None
        if depth > 0 and offender_line:
            lineno, line = offender_line
            return (
                f"The document preamble has {depth} unclosed '{{' (first opened at line "
                f"{lineno}: {line.strip()[:90]!r}). LaTeX never reaches \\begin{{document}}, "
                "so no PDF can be produced. This usually means the preamble was rewritten or "
                "truncated after it was generated -- reload the template and regenerate rather "
                "than editing the preamble by hand."
            )
        return (
            f"The document preamble closes {abs(depth)} more '}}' than it opens, so LaTeX "
            "never reaches \\begin{document}."
        )

    def _stage_template_assets(self, latex_content: str, work_dir: str):
        """Copy the class/figure/bibliography files this project ships for
        built-in journal templates whose publisher class is not in the LaTeX
        engine's bundle.

        Never overwrites a file already in work_dir: anything the user's own
        template upload provided (or the project's own generated references)
        wins over the shipped fallback copy.
        """
        assets_root = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "../journal_templates/assets")
        )
        for marker, subdir in self._TEMPLATE_ASSET_SETS:
            if marker not in latex_content:
                continue
            asset_dir = os.path.join(assets_root, subdir)
            if not os.path.isdir(asset_dir):
                continue
            for item in os.listdir(asset_dir):
                src = os.path.join(asset_dir, item)
                dst = os.path.join(work_dir, item)
                if os.path.isfile(src) and not os.path.exists(dst):
                    try:
                        shutil.copy2(src, dst)
                    except Exception as e:
                        logger.warning(f"Could not stage template asset {item}: {e}")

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
        timeout: int | None = None,
    ) -> dict:
        """
        Compile LaTeX source to PDF.

        timeout: seconds to allow the tectonic subprocess before giving up
        (default 180 if not given). A real user compile should keep the
        generous default; a fast validation probe -- see
        template_analyzer.smoke_test_template -- passes a much shorter one,
        since it only needs to know pass/fail quickly, not wait out a rare
        pathological case (an under-filled two-column class's output
        routine failing to converge was observed directly, taking the full
        180s every time) to report it.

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
        # Cheap structural pre-flight. See _preamble_brace_fault: TeX reports
        # this particular breakage only as a missing main.aux, which names
        # neither the file, the line, nor the cause -- so catch it here, where
        # we can say exactly what is wrong, instead of handing that back.
        _preamble_fault = self._preamble_brace_fault(latex_content)
        if _preamble_fault:
            logger.warning(f"Refusing to compile: {_preamble_fault}")
            return {
                "success": False,
                "pdf_path": None,
                "log": f"=== Pre-flight check ===\n{_preamble_fault}",
                "errors": [_preamble_fault],
            }

        backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../"))
        local_tectonic = os.path.join(backend_dir, "tectonic.exe") if os.name == 'nt' else os.path.join(backend_dir, "tectonic")
        tectonic_cmd = local_tectonic if os.path.exists(local_tectonic) else self._find_command("tectonic")

        # Engine choice. tectonic leads by default because it recovers from a
        # missing .cls/.sty by fetching it, which a minimal TeX install
        # cannot. That safety net is redundant on a machine whose TeX Live
        # already resolves the journal classes offline, and it isn't free --
        # tectonic fetches over HTTP, so a cold package cache costs real time
        # on every compile until it warms. Prefer the local tree there.
        if self.engine_preference in ("texlive", "xelatex", "pdflatex"):
            prefer_local = bool(self.local_engine_cmd)
            if not prefer_local:
                logger.warning(
                    f"LATEX_ENGINE={self.engine_preference} requested but no local "
                    f"LaTeX engine was found; falling back to tectonic."
                )
        elif self.engine_preference == "tectonic":
            prefer_local = False
        else:  # auto
            prefer_local = self._local_texlive_is_complete()

        # Held separately so the local path can still fall back to it below.
        # Preferring the local engine used to DISCARD tectonic entirely, so a
        # local toolchain that trips on one document had nothing behind it and
        # the whole compile failed -- even though tectonic would have built
        # the same source. Observed on Windows/TeX Live 2026, where latexmk's
        # xelatex produced no main.xdv at all.
        tectonic_backup_cmd = tectonic_cmd
        if prefer_local and self.local_engine_cmd:
            logger.info(
                f"Using local LaTeX engine {os.path.basename(self.local_engine_cmd)} "
                f"(LATEX_ENGINE={self.engine_preference}); skipping tectonic."
            )
            tectonic_cmd = None

        tectonic_timed_out = False
        if tectonic_cmd:
            result = self._compile_with_tectonic(tectonic_cmd, latex_content, bibtex_content, output_dir, image_files, template_dir, timeout)
            if not result.get("timed_out") or not self.local_engine_cmd:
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

        # 2. Fallback to the local TeX engine (xelatex by default, pdflatex
        # when that's all that exists or LATEX_ENGINE says so).
        if not self.local_engine_cmd:
            return {
                "success": False,
                "pdf_path": None,
                "log": "No LaTeX compiler found: neither tectonic, xelatex, nor pdflatex is installed. Run install.bat (Windows) or install.sh (Mac/Linux) to set one up.",
                "errors": ["LaTeX compiler command not found"],
            }

        # Create a temporary working directory
        # ABSOLUTE, always. Callers pass a project workspace that is relative
        # to the server's CWD (e.g. "./storage/projects/<id>"), and every
        # engine below runs with cwd=work_dir -- so a relative path is then
        # resolved a second time, from INSIDE itself, and points at a
        # directory that does not exist. On Windows it also mixes separators
        # ("./storage\\projects\\<id>"), which is how it surfaced:
        # "Latexmk: Error in changing directory to
        # './storage/projects/<id>'. I must stop".
        work_dir = os.path.abspath(output_dir or tempfile.mkdtemp(prefix="autolatex_"))
        os.makedirs(work_dir, exist_ok=True)

        # Delete any PDF left by a PREVIOUS compile in this directory.
        # Success is decided further down by "does main.pdf exist" -- which
        # was safe only while every compile got a fresh mkdtemp. Now that a
        # project compiles into a persistent workspace (see
        # project_workspace_dir), a stale main.pdf from an earlier good run
        # makes the next FAILING run look successful. Caught exactly that
        # way: two templates whose documents genuinely don't build were
        # reported as compiling cleanly because the previous run's PDF was
        # still sitting there.
        _stale_pdf = os.path.join(work_dir, "main.pdf")
        if os.path.exists(_stale_pdf):
            try:
                os.remove(_stale_pdf)
            except OSError as _e:
                logger.warning(f"Could not remove stale {_stale_pdf}: {_e}")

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

            # Built-in journal templates whose document class, sample figures
            # or sample .bib are not in the LaTeX engine's bundle, and which
            # this project therefore ships itself (see
            # app/journal_templates/assets/<dir>/). Each entry is
            # (marker in the document source, asset directory). The marker is
            # matched against the source rather than the template id so this
            # works for an uploaded copy or a user-edited variant of the same
            # template too, not only the seeded built-in row.
            #
            # Shipping the real class is what lets these templates keep their
            # own \documentclass and front matter instead of being rewritten
            # onto plain article with shim commands, which changed the page
            # design the journal actually specifies.
            self._stage_template_assets(latex_content, work_dir)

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

                if self.latexmk_cmd:
                    # Overleaf-style single invocation: latexmk works out the
                    # pass count and runs bibtex/biber itself, and -f keeps
                    # going after an error to still emit a PDF where possible.
                    result = self._run_latexmk(work_dir, tex_path)
                    full_log.append(f"=== latexmk (-f, batchmode) ===\n{result['output']}")
                    errors.extend(result.get("errors", []))
                    # Fall through to the retry/missing-.cls handling below
                    # with whatever latexmk produced; no extra passes needed.
                    _ran_latexmk = True
                else:
                    _ran_latexmk = False

                # First pdflatex pass
                if not _ran_latexmk:
                    result = self._run_pdflatex(work_dir, tex_path)
                    full_log.append(f"=== First pdflatex pass ===\n{result['output']}")
                    errors.extend(result.get("errors", []))

                # The 2nd and 3rd passes exist to resolve cross-references and
                # citations, which is meaningless once the document has already
                # died on a structural error -- the source is unchanged between
                # passes, so they only reproduce the identical failure and
                # triple the wait. Observed directly: three consecutive
                # "Runaway argument / Emergency stop" blocks in one log.
                if _ran_latexmk:
                    pass  # latexmk already ran every pass it needed, incl. bibtex
                elif not self._is_structurally_fatal(result.get("errors", [])):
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
                else:
                    logger.warning(
                        "Structural LaTeX failure on the first pass; skipping the "
                        "remaining passes, which would recompile identical source."
                    )
                    full_log.append(
                        "=== Remaining passes skipped: the first pass failed with a "
                        "structural error and the source has not changed. ==="
                    )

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

                if tectonic_backup_cmd and not tectonic_timed_out:
                    logger.warning(
                        "Local LaTeX engine produced no PDF; retrying with "
                        "tectonic before reporting failure."
                    )
                    _fallback = self._compile_with_tectonic(
                        tectonic_backup_cmd, latex_content, bibtex_content,
                        output_dir, image_files, template_dir, timeout,
                    )
                    if _fallback.get("success"):
                        _fallback["log"] = (
                            "\n".join(full_log)
                            + "\n=== Local engine produced no PDF; recovered with tectonic ===\n"
                            + (_fallback.get("log") or "")
                        )
                        return _fallback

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

    def _compile_with_tectonic(self, tectonic_cmd: str, latex_content: str, bibtex_content: str | None, output_dir: str | None, image_files: list[str] | None, template_dir: str | None = None, timeout: int | None = None) -> dict:
        """Compile using tectonic (single pass, handles bibtex automatically)."""
        # ABSOLUTE, always. Callers pass a project workspace that is relative
        # to the server's CWD (e.g. "./storage/projects/<id>"), and every
        # engine below runs with cwd=work_dir -- so a relative path is then
        # resolved a second time, from INSIDE itself, and points at a
        # directory that does not exist. On Windows it also mixes separators
        # ("./storage\\projects\\<id>"), which is how it surfaced:
        # "Latexmk: Error in changing directory to
        # './storage/projects/<id>'. I must stop".
        work_dir = os.path.abspath(output_dir or tempfile.mkdtemp(prefix="autolatex_"))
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

            # Ship the class/figure/bib files for built-in templates whose
            # publisher class isn't in the engine's bundle. This is the path
            # that actually runs whenever tectonic is installed, so it needs
            # the same staging the pdflatex branch does -- without it the
            # missing-.cls recovery further down substitutes a permissive
            # dummy class, which silently drops every journal-specific
            # command and fails with a wall of "Undefined control sequence"
            # plus "Missing \begin{document}" (confirmed directly).
            self._stage_template_assets(latex_content, work_dir)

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
                _effective_timeout = timeout if timeout is not None else 180
                try:
                    result = subprocess.run(
                        [tectonic_cmd, "-X", "compile", "-Z", "continue-on-errors", "main.tex"],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=_effective_timeout,
                        cwd=work_dir,
                    )
                except subprocess.TimeoutExpired:
                    return {
                        "success": False,
                        "pdf_path": None,
                        "timed_out": True,
                        "log": "Tectonic timed out -- either it's fetching LaTeX packages over a slow/blocked "
                               "network connection, or (also observed directly) the document's own layout is "
                               "pathological enough that its column/page-balancing pass never converges.",
                        "errors": [f"Tectonic compilation timed out after {_effective_timeout}s."],
                    }

                log_output = f"=== Tectonic pass ===\n{result.stdout}\n{result.stderr}"
                errors = self._extract_errors(result.stderr or result.stdout)

                # "failed to open input file main.aux" on its own is a
                # SYMPTOM, never the cause: -Z continue-on-errors makes TeX
                # push past the real fatal error and finish in a state where
                # it never wrote an .aux, and tectonic's next pass then
                # reports only the missing .aux. The genuine diagnostic
                # (e.g. "! File ended while scanning use of \chead" from a
                # comment that swallowed a closing brace) is nowhere in the
                # output, which leaves the failure impossible to act on.
                # Re-run once WITHOUT continue-on-errors, which halts at the
                # first real error and prints it, and report that instead.
                if errors and all("main.aux" in e for e in errors):
                    try:
                        strict = subprocess.run(
                            [tectonic_cmd, "-X", "compile", "main.tex"],
                            capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=_effective_timeout, cwd=work_dir,
                        )
                        strict_errors = self._extract_errors(strict.stderr or strict.stdout)
                        strict_errors = [e for e in strict_errors if "main.aux" not in e]
                        if strict_errors:
                            errors = strict_errors
                            log_output += (
                                "\n=== Strict pass (re-run to surface the real error behind "
                                "the missing main.aux) ===\n"
                                f"{strict.stdout}\n{strict.stderr}"
                            )
                    except subprocess.TimeoutExpired:
                        logger.warning("Strict re-run for main.aux diagnosis timed out; keeping original error.")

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
        """Run a single pass of the local TeX engine (xelatex unless
        pdflatex is all that's available, or LATEX_ENGINE asked for it)."""
        try:
            result = subprocess.run(
                [
                    self.local_engine_cmd,
                    "-interaction=nonstopmode",
                    # Same reasoning as _run_latexmk: this runs with
                    # cwd=work_dir, so both of these must be relative to it.
                    "-output-directory", ".",
                    os.path.basename(tex_path),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                cwd=work_dir,
            )
            errors = self._extract_errors(result.stdout)
            for _e in self._read_tex_log_errors(work_dir):
                if _e not in errors:
                    errors.append(_e)
            return {
                "success": result.returncode == 0,
                "output": result.stdout[-3000:] if len(result.stdout) > 3000 else result.stdout,
                "errors": errors,
            }
        except subprocess.TimeoutExpired:
            return {"success": False, "output": "Compilation timed out", "errors": ["Timeout"]}
        except Exception as e:
            return {"success": False, "output": str(e), "errors": [str(e)]}

    def _run_latexmk(self, work_dir: str, tex_path: str) -> dict:
        """Run latexmk over the document, mirroring the flags Overleaf's own
        compile service uses (services/clsi/app/js/LatexRunner.js).

        -f is the important one: keep going after an error and still write
        whatever PDF is possible, instead of stopping with "No pages of
        output". -interaction=batchmode never prompts. latexmk decides the
        pass count and runs bibtex/biber itself, so the manual
        pdflatex->bibtex->pdflatex->pdflatex sequence isn't needed on this
        path. The engine flag follows the same xelatex-by-default choice
        the rest of this class makes, so behaviour matches the tectonic
        path (tectonic IS XeTeX).
        """
        engine_flag = "-pdf" if self.local_engine_cmd == self.pdflatex_cmd else "-pdfxe"
        try:
            result = subprocess.run(
                [
                    self.latexmk_cmd,
                    "-cd",
                    engine_flag,
                    "-interaction=batchmode",
                    "-f",
                    # cwd IS work_dir (below), so the job is addressed by
                    # BASENAME and the output directory is ".". Passing the
                    # caller's path for either one re-resolves it relative to
                    # work_dir itself -- the directory-not-found failure this
                    # replaced. Basenames are also separator-agnostic, so
                    # nothing here depends on the host's path style.
                    "-outdir=.",
                    os.path.basename(tex_path),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                # Generous vs a single pass: latexmk is doing every pass plus
                # bibtex inside this one call, not one pass like _run_pdflatex.
                timeout=300,
                cwd=work_dir,
            )
            combined = (result.stdout or "") + "\n" + (result.stderr or "")
            log_errors = self._read_tex_log_errors(work_dir)
            if log_errors:
                combined += "\n=== main.log ===\n" + "\n".join(log_errors)
            return {
                # latexmk exits non-zero whenever any pass reported an error,
                # even with -f and even when it still produced a usable PDF --
                # so returncode alone must NOT decide success here. The caller
                # checks for main.pdf on disk, same as the tectonic path.
                "success": result.returncode == 0,
                "output": combined[-3000:] if len(combined) > 3000 else combined,
                "errors": self._extract_errors(combined) + [
                    e for e in log_errors if e not in self._extract_errors(combined)
                ],
            }
        except subprocess.TimeoutExpired:
            return {"success": False, "output": "latexmk timed out", "errors": ["Timeout"]}
        except Exception as e:
            return {"success": False, "output": str(e), "errors": [str(e)]}


    @staticmethod
    def _read_tex_log_errors(work_dir: str) -> list[str]:
        """Pull the real errors out of main.log.

        With -interaction=batchmode (what latexmk and the pdflatex passes both
        use) TeX writes essentially nothing to stdout -- every error goes to
        main.log. Reading only stdout therefore produced an EMPTY error list
        for a document that had failed outright, so the user saw latexmk's
        bare "Errors, in force_mode: so I tried finishing targets" with
        nothing naming the cause, and _compiles_cleanly had nothing to judge.
        Reported from a Windows TeX Live run where xelatex made no main.xdv.

        TeX writes the offending source line as an "l.<n> ..." line right
        after the "! ..." message, so both are kept and paired.
        """
        log_path = os.path.join(work_dir, "main.log")
        if not os.path.exists(log_path):
            return []
        try:
            with open(log_path, "r", encoding="utf-8", errors="replace") as fh:
                lines = fh.read().split("\n")
        except Exception:
            return []

        errors: list[str] = []
        for i, line in enumerate(lines):
            stripped = line.rstrip()
            if not stripped.startswith("!"):
                continue
            entry = stripped
            # The source line TeX was reading, if it recorded one.
            for follow in lines[i + 1:i + 6]:
                if follow.startswith("l."):
                    entry += "  " + follow.strip()
                    break
            if entry not in errors:
                errors.append(entry)
        return errors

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

    # Failures that mean the source itself is malformed, so recompiling the
    # same file cannot succeed. A missing .cls/.sty is deliberately NOT here:
    # that one IS retryable, via the dummy-class generation above.
    _STRUCTURAL_FATAL_MARKERS = (
        "runaway argument",
        "file ended while scanning",
        "emergency stop",
        "missing \\end",
        "\\begin{document} ended",
        "too many }",
        "missing } inserted",
    )

    def _is_structurally_fatal(self, errors: list[str]) -> bool:
        """True when the errors indicate malformed source rather than a
        missing file, i.e. further identical passes are pointless."""
        blob = "\n".join(errors).lower()
        return any(marker in blob for marker in self._STRUCTURAL_FATAL_MARKERS)

    @staticmethod
    def _mask_comments(text: str) -> str:
        """Blank out '%' comments, preserving length/offsets, so a
        \\section-like string inside one is never mistaken for a real
        command. An escaped \\% is not a comment start."""
        out = list(text)
        i, n, in_comment = 0, len(text), False
        while i < n:
            ch = text[i]
            if in_comment:
                if ch == "\n":
                    in_comment = False
                else:
                    out[i] = " "
            elif ch == "\\" and i + 1 < n:
                i += 2
                continue
            elif ch == "%":
                in_comment = True
                out[i] = " "
            i += 1
        return "".join(out)

    def _top_level_section_spans(self, body: str) -> list[tuple[int, int, str]]:
        """Find each TOP-LEVEL \\section{...}/\\section*{...} in `body`
        (environment-nesting depth 0 -- not one buried inside a table,
        figure, or other block), and return (start, end, heading) spans
        running from that \\section command to the position just before
        the next one (or end of body). These are the units fragment
        isolation is allowed to drop -- never anything before the FIRST
        one (front matter: title/author/abstract/keywords/maketitle) and
        never inside \\begin{thebibliography} (references), both handled
        by the caller stopping candidate spans there.
        """
        masked = self._mask_comments(body)
        depth = 0
        section_starts: list[int] = []
        for m in re.finditer(r"\\(begin|end)\{(\w+\*?)\}|\\section\*?\{", masked):
            if m.group(0).startswith("\\section"):
                if depth == 0:
                    section_starts.append(m.start())
                continue
            if m.group(1) == "begin":
                depth += 1
            else:
                depth = max(0, depth - 1)

        result: list[tuple[int, int, str]] = []
        for idx, start in enumerate(section_starts):
            end = section_starts[idx + 1] if idx + 1 < len(section_starts) else len(body)
            heading_m = re.match(r"\\section\*?\{([^}]*)\}", body[start:start + 200])
            heading = heading_m.group(1) if heading_m else "(untitled section)"
            result.append((start, end, heading))
        return result

    def compile_with_fragment_isolation(
        self,
        latex_content: str,
        bibtex_content: str | None = None,
        output_dir: str | None = None,
        image_files: list | None = None,
        template_dir: str | None = None,
        max_rounds: int = 4,
    ) -> dict:
        """Compile the document AS-IS first. If it fails with a structural
        fatal error, bisect over its own top-level body sections -- NEVER
        swapping to a different template -- to find the smallest section
        (or run of sections) causing it, drop ONLY that, and recompile so
        the rest of the user's REAL template still renders.

        Front matter (everything before the first \\section) and the
        bibliography are never candidates for removal: losing either is
        worse than no PDF. If no safe drop makes it compile within
        `max_rounds` attempts, returns the ORIGINAL failure unchanged --
        this never fabricates a success.
        """
        first = self.compile(latex_content, bibtex_content, output_dir, image_files, template_dir)
        if first.get("success") or not self._is_structurally_fatal(first.get("errors", [])):
            return first

        doc_m = re.search(r"(\\begin\{document\})([\s\S]*?)(\\end\{document\})", latex_content)
        if not doc_m:
            return first
        pre, body, post = doc_m.group(1), doc_m.group(2), doc_m.group(3)

        spans = self._top_level_section_spans(body)
        if len(spans) < 1:
            return first  # nothing but front matter -- can't isolate anything

        # A run of sections starting at or after the bibliography is
        # references, not body content -- never a drop candidate.
        bib_m = re.search(r"\\begin\{thebibliography\}|\\bibliography\{", self._mask_comments(body))
        if bib_m:
            spans = [s for s in spans if s[0] < bib_m.start()]
        if not spans:
            return first

        def build_candidate(drop_lo: int, drop_hi: int) -> str:
            dropped_headings = [h for s, e, h in spans[drop_lo:drop_hi]]
            placeholder = (
                f"\n% [omitted: {len(dropped_headings)} section(s) removed -- "
                f"caused a fatal LaTeX error: {', '.join(dropped_headings)[:200]}]\n"
            )
            start = spans[drop_lo][0]
            end = spans[drop_hi - 1][1]
            new_body = body[:start] + placeholder + body[end:]
            return latex_content[:doc_m.start()] + pre + new_body + post + latex_content[doc_m.end():]

        lo, hi = 0, len(spans)  # candidate range that (may) contain the fault
        rounds = 0
        while hi - lo > 1 and rounds < max_rounds:
            rounds += 1
            mid = (lo + hi) // 2
            # Try dropping the SECOND half of the current range; if that
            # compiles, the fault is in the second half -- narrow there.
            # If it still fails structurally, the fault is in the first
            # half (or the second half alone isn't sufficient because
            # there are two independent faults -- either way, narrowing
            # to the first half is the safe direction to keep searching).
            probe = self.compile(
                build_candidate(mid, hi), bibtex_content, output_dir, image_files, template_dir
            )
            if probe.get("success"):
                lo = mid
            elif self._is_structurally_fatal(probe.get("errors", [])):
                hi = mid
            else:
                # A different, non-fatal failure than the one we're
                # hunting -- stop guessing further and report the ORIGINAL
                # failure rather than risk dropping the wrong section.
                return first

        final = self.compile(
            build_candidate(lo, hi), bibtex_content, output_dir, image_files, template_dir
        )
        if not final.get("success"):
            return first  # never fabricate success

        dropped = [h for _, _, h in spans[lo:hi]]
        final["fragment_isolation"] = {
            "dropped_sections": dropped,
            "note": (
                f"{len(dropped)} section(s) could not be included -- they caused a "
                f"fatal LaTeX error and were omitted so the rest of the document "
                f"(your real template, unchanged otherwise) could still compile: "
                + ", ".join(dropped)
            ),
        }
        logger.warning(f"Fragment isolation dropped section(s) to allow compilation: {dropped}")
        return final

    def _extract_errors(self, log: str) -> list[str]:
        """Extract error messages from LaTeX log output.

        Two engines, two formats: TeX starts an error line with '!', while
        tectonic prefixes it 'error:' (lowercase, so neither the '!' test nor
        the capitalised 'Error' test saw it). Because tectonic runs with
        -Z continue-on-errors and still writes a main.pdf after a fatal
        error, missing that form meant a document that died on "Undefined
        control sequence" reported an EMPTY error list and a produced PDF --
        i.e. a silently corrupt paper presented as a successful compile.
        Deduplicated because tectonic repeats each error on every pass.
        """
        errors: list[str] = []
        for line in log.split("\n"):
            s = line.strip()
            if not s:
                continue
            if s.startswith("!") or s.startswith("error:") or "Error" in s:
                # Tectonic's own epilogue line, not a distinct failure.
                if "halted on potentially-recoverable error" in s:
                    continue
                if s not in errors:
                    errors.append(s)
        return errors


latex_compiler = LatexCompiler()
