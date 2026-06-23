import re
import os

with open('/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/backend/app/latex/compiler.py', 'r') as f:
    content = f.read()

dummy_image_logic = """
            # Create dummy images for missing includegraphics to prevent tectonic fatal errors
            import re
            import base64
            
            # 1x1 transparent PNG base64
            dummy_png_b64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
            
            graphics_matches = re.finditer(r"\\\\includegraphics(?:\[.*?\])?\\{(.*?)\\}", latex_content)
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
"""

# We need to insert this into both `compile` and `_compile_with_tectonic` methods, right after copying image files.
# Let's search for the line: shutil.copy2(img_path, os.path.join(work_dir, img_name))
# Actually, the block ends with:
#                     if os.path.exists(img_path):
#                         shutil.copy2(img_path, os.path.join(work_dir, img_name))

# Let's just insert it before: result = subprocess.run( ... tectonic_cmd ... )
# and before: result = self._run_pdflatex(work_dir, tex_path)

content = content.replace("result = self._run_pdflatex(work_dir, tex_path)", dummy_image_logic + "\n            result = self._run_pdflatex(work_dir, tex_path)", 1)
content = content.replace("result = subprocess.run(\n                [tectonic_cmd", dummy_image_logic + "\n            result = subprocess.run(\n                [tectonic_cmd")

with open('/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/backend/app/latex/compiler.py', 'w') as f:
    f.write(content)
print("Updated compiler.py successfully")
