def test():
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
            with open(os.path.join(target_dir, f"{cls_name}.cls"), "w") as f:
                f.write(dummy_cls)
                
        def _generate_dummy_sty(sty_name: str, target_dir: str):
            dummy_sty = f"\\ProvidesPackage{{{sty_name}}}[2025/01/01 Dummy package fallback]\n"
            with open(os.path.join(target_dir, f"{sty_name}.sty"), "w") as f:
                f.write(dummy_sty)

        max_retries = 3
        for attempt in range(max_retries + 1):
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
