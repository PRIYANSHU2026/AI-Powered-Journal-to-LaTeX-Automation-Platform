import os
import subprocess
import shutil

def build_app():
    print("Starting build process...")
    
    # We are inside 'distribution' folder now, so base_dir is one level up
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir) 
    
    frontend_dir = os.path.join(base_dir, 'frontend')
    backend_dir = os.path.join(base_dir, 'backend')
    dist_dest = os.path.join(backend_dir, 'frontend_dist')

    # 1. Build Frontend
    print("\n--- Building Frontend ---")
    subprocess.run(["npm", "install"], cwd=frontend_dir, shell=True, check=True)
    subprocess.run(["npm", "run", "build"], cwd=frontend_dir, shell=True, check=True)

    # 2. Move dist to backend
    print("\n--- Moving Frontend Dist ---")
    frontend_dist = os.path.join(frontend_dir, 'dist')
    if os.path.exists(dist_dest):
        shutil.rmtree(dist_dest)
    shutil.copytree(frontend_dist, dist_dest)
    print("Copied frontend/dist to backend/frontend_dist")

    # 3. Build Backend Executable with PyInstaller
    print("\n--- Compiling Backend ---")
    
    # We need to tell PyInstaller to include the frontend_dist folder
    sep = ';' if os.name == 'nt' else ':'
    
    pyinstaller_cmd = [
        "pyinstaller",
        "--noconfirm",
        "--onedir", 
        "--windowed", 
        "--name", "JournalApp",
        f"--add-data", f"frontend_dist{sep}frontend_dist",
        f"--add-data", f"app/journal_templates{sep}app/journal_templates",
        "run.py"
    ]
    
    subprocess.run(pyinstaller_cmd, cwd=backend_dir, shell=True, check=True)

    print("\n✅ Build complete!")
    print(f"Your application is located in: {os.path.join(backend_dir, 'dist', 'JournalApp')}")
    print("Next step: Use Inno Setup to compile distribution/installer.iss")

if __name__ == "__main__":
    build_app()
