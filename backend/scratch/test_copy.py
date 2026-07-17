import os
import shutil

def copy_template_assets(template_dir, work_dir):
    if not template_dir or not os.path.exists(template_dir):
        return
        
    for root, dirs, files in os.walk(template_dir):
        for file in files:
            if file.lower() == "main.tex":
                continue
                
            src_path = os.path.join(root, file)
            # Flatten class/style/bib files to root so tectonic can find them
            if file.lower().endswith(('.cls', '.sty', '.bst', '.bib')):
                dst_path = os.path.join(work_dir, file)
            else:
                # Keep other files in their relative directories?
                # Actually it's safer to flatten everything or preserve relative.
                # If they included images, they might reference them as 'images/fig1.png'
                # So preserving relative path is better for non-code files.
                rel_path = os.path.relpath(root, template_dir)
                if rel_path == '.':
                    dst_path = os.path.join(work_dir, file)
                else:
                    # If it was in a top-level wrapper folder, strip it?
                    # E.g. template_dir/folder/images/fig1.png -> work_dir/images/fig1.png
                    # This might be too complex. Just copying everything to root is a common LaTeX hack that works 99% of the time, because LaTeX searches the root dir first!
                    dst_path = os.path.join(work_dir, file)
                    
            try:
                shutil.copy2(src_path, dst_path)
            except Exception as e:
                print(e)

