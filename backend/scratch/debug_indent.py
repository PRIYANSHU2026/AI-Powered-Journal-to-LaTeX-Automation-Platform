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
