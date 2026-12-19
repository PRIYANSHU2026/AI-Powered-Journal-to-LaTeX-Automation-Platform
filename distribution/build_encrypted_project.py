import os
import shutil
import subprocess
import sys
import zipfile

# Configuration
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD_DIR = os.path.abspath(os.path.join(PROJECT_ROOT, '..', 'Encrypted-Project-Build'))
RELEASE_DIR = os.path.abspath(os.path.join(PROJECT_ROOT, '..', 'Encrypted-Project-Release'))
ZIP_NAME = 'Release.zip'

def run_command(command, cwd=None):
    print(f"Running: {' '.join(command)}")
    result = subprocess.run(command, cwd=cwd, text=True, capture_output=True)
    if result.returncode != 0:
        print(f"Error executing {' '.join(command)}")
        print(result.stdout)
        print(result.stderr)
        sys.exit(1)
    return result.stdout

def clean_directories():
    print("Cleaning build and release directories...")
    for directory in [BUILD_DIR, RELEASE_DIR]:
        if os.path.exists(directory):
            shutil.rmtree(directory)
        os.makedirs(directory)

def copy_source():
    print("Copying source code to isolated build directory...")
    
    def ignore_patterns(path, names):
        ignored = {
            '.git', 'node_modules', 'venv', '.venv', 'env', '__pycache__', 
            'dist', 'build', '.env', 'scratch', 'tests', '.idea', '.vscode',
            'coverage', '.next', '.cache', 'logs'
        }
        return [n for n in names if n in ignored or n.endswith('.pyc') or n.endswith('.log') or n.endswith('.pdf')]

    shutil.copytree(os.path.join(PROJECT_ROOT, 'frontend'), os.path.join(BUILD_DIR, 'frontend'), ignore=ignore_patterns)
    shutil.copytree(os.path.join(PROJECT_ROOT, 'backend'), os.path.join(BUILD_DIR, 'backend'), ignore=ignore_patterns)

def obfuscate_frontend():
    print("Building and obfuscating frontend...")
    frontend_build_dir = os.path.join(BUILD_DIR, 'frontend')
    
    print("Installing frontend dependencies...")
    run_command(['npm', 'install'], cwd=frontend_build_dir)
    
    print("Building React app...")
    run_command(['npm', 'run', 'build'], cwd=frontend_build_dir)
    
    print("Installing javascript-obfuscator globally (if not present)...")
    subprocess.run(['npm', 'install', '-g', 'javascript-obfuscator'], capture_output=True)
    
    print("Obfuscating compiled frontend files...")
    run_command(['javascript-obfuscator', 'dist', '--output', 'dist'], cwd=frontend_build_dir)

def copy_non_python_files(src_dir, dest_dir):
    """Recursively copy non-python files from src to dest to preserve project structure (migrations, static, templates, DB)."""
    for root, dirs, files in os.walk(src_dir):
        # Exclude development folders
        if '__pycache__' in root or 'venv' in root or '.venv' in root or 'tests' in root or 'env' in root:
            continue
            
        rel_path = os.path.relpath(root, src_dir)
        dest_root = os.path.join(dest_dir, rel_path)
        
        if not os.path.exists(dest_root):
            os.makedirs(dest_root)
            
        for file in files:
            # We skip python files since PyArmor handled them
            if not file.endswith('.py') and not file.endswith('.pyc'):
                src_file = os.path.join(root, file)
                dest_file = os.path.join(dest_root, file)
                # Avoid overwriting files if they exist
                if not os.path.exists(dest_file):
                    shutil.copy2(src_file, dest_file)

# Files too large for Pyarmor's trial license, which refuses to obfuscate a
# "big script" (confirmed via `pyarmor reg`: "Can't obfuscate big script and
# mix str" -- this trial license has no documented exact threshold, it just
# fails outright when hit, aborting the ENTIRE build with "ERROR out of
# license"). app/api/v1/latex.py is currently ~2300 lines, by far the
# largest file in the backend (the next-largest is under 400) -- add to
# this list if another file grows past whatever the real cap is. --exclude
# on `pyarmor gen` skips the file from obfuscation, but (confirmed by
# testing directly) it then does NOT appear in the output at all -- it must
# be copied over separately as plain source, which is what the second half
# of obfuscate_backend() below does for everything in this list.
PYARMOR_TOO_BIG_FOR_TRIAL = [
    'app/api/v1/latex.py',
    # Confirmed directly: a build that succeeded end-to-end while this file
    # was ~1967 lines later failed mid-run with "ERROR out of license" the
    # moment it grew to 2219 lines (content_fidelity.py extraction +
    # content-fidelity fixes), aborting the ENTIRE pyarmor gen batch and
    # leaving the release directory missing every file after this one in
    # scan order. Files up to 969 lines (bare_adv.py) obfuscated fine in
    # that same run, so this is a real per-file size cliff, not a shared
    # quota -- add the next-largest file here too if it starts tripping the
    # same error as this codebase keeps growing.
    'app/services/template_filler.py',
]


def obfuscate_backend():
    print("Obfuscating backend with Pyarmor...")
    backend_build_dir = os.path.join(BUILD_DIR, 'backend')

    print("Installing pyarmor...")
    subprocess.run([sys.executable, '-m', 'pip', 'install', 'pyarmor'], capture_output=True)

    # We will output the obfuscated code directly into the Release directory's backend folder
    release_backend_dir = os.path.join(RELEASE_DIR, 'backend')

    # IMPORTANT: Disable restrict_module to prevent [Errno 1] Operation not permitted with passlib/fastapi
    print("Configuring Pyarmor to allow dynamic frame inspection (disabling restrict_module)...")
    run_command(['pyarmor', 'cfg', 'restrict_module=0'], cwd=backend_build_dir)
    run_command(['pyarmor', 'cfg', 'mix_localnames=0'], cwd=backend_build_dir)

    # Run pyarmor
    print("Generating encrypted Python code for cross-platform support (Windows, Mac, Linux)...")
    # --exclude matches against the file's FULL scanned path via fnmatch
    # (confirmed by reading pyarmor's own cli/resource.py), so a bare
    # filename like "latex.py" silently matches nothing -- it needs a
    # leading '*' glob to match regardless of the exact path prefix pyarmor
    # constructs internally.
    exclude_args = []
    for _rel in PYARMOR_TOO_BIG_FOR_TRIAL:
        exclude_args += ['--exclude', f'*{_rel}']
    run_command([
        'pyarmor', 'gen', '-O', release_backend_dir,
        '--platform', 'windows.x86_64',
        '--platform', 'linux.x86_64',
        '--platform', 'darwin.x86_64',
        '--platform', 'darwin.aarch64',
        *exclude_args,
        '-r', '.'
    ], cwd=backend_build_dir)

    # --exclude'd files are skipped entirely, not copied -- without this
    # they're simply MISSING from the release, an ImportError at startup,
    # not merely unobfuscated. This ships their SOURCE IN PLAIN TEXT; that
    # is a real tradeoff (this file is not IP-protected in this release),
    # not a silent one -- see PYARMOR_TOO_BIG_FOR_TRIAL above for why.
    for _rel in PYARMOR_TOO_BIG_FOR_TRIAL:
        _src = os.path.join(backend_build_dir, _rel)
        _dst = os.path.join(release_backend_dir, _rel)
        if os.path.exists(_src):
            os.makedirs(os.path.dirname(_dst), exist_ok=True)
            shutil.copy2(_src, _dst)
            print(f"  NOTE: {_rel} shipped as PLAIN SOURCE (too large for the Pyarmor trial license).")

    # After pyarmor, we must copy all the non-python assets PyArmor ignored
    print("Copying non-python assets to release backend...")
    copy_non_python_files(backend_build_dir, release_backend_dir)
    
    # Also copy requirements
    if os.path.exists(os.path.join(backend_build_dir, 'requirements.txt')):
        shutil.copy(os.path.join(backend_build_dir, 'requirements.txt'), os.path.join(release_backend_dir, 'requirements.txt'))

def prepare_release():
    print("Preparing Release folder...")
    
    # Move obfuscated frontend to release backend dir as frontend_dist
    frontend_dist_dest = os.path.join(RELEASE_DIR, 'backend', 'frontend_dist')
    if os.path.exists(frontend_dist_dest):
        shutil.rmtree(frontend_dist_dest)
    shutil.copytree(os.path.join(BUILD_DIR, 'frontend', 'dist'), frontend_dist_dest)
    
    # Create install.sh (Mac/Linux)
    install_sh = """#!/bin/bash
echo "Installing Dependencies for Mac/Linux..."

# Function to detect OS
unameOut="$(uname -s)"
case "${unameOut}" in
    Linux*)     machine=Linux;;
    Darwin*)    machine=Mac;;
    *)          machine="UNKNOWN"
esac

if [ "$machine" == "Mac" ]; then
    if ! command -v brew &> /dev/null; then
        echo "Homebrew not found. Installing Homebrew..."
        /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    else
        echo "Homebrew is already installed."
    fi
    if ! command -v python3 &> /dev/null; then
        echo "Installing Python 3..."
        brew install python
    else
        echo "Python 3 is already installed."
    fi
    if ! command -v pdflatex &> /dev/null; then
        echo "Installing BasicTeX (Minimal LaTeX distribution)..."
        brew install --cask basictex
        eval "$(/usr/libexec/path_helper)"
        
        echo "Installing missing Journal packages (IEEE, Elsevier, ACM, Springer) via tlmgr..."
        sudo tlmgr update --self
        # booktabs, algorithms, amsfonts, and listings were missing from this
        # list despite being used by every generated document: booktabs by
        # every generated table, algorithms by the algorithmic package the
        # IEEE preamble declares plus the algorithm agent's output, amsfonts
        # by the ams-symbol commands every template's math packages line
        # pulls in, and listings by the algorithm agent's code-listing
        # output. A fresh BasicTeX install (deliberately minimal, unlike
        # Linux's broad texlive-latex-extra/texlive-science meta-packages,
        # or Windows' full TeX Live scheme below) would fail to compile any
        # generated document with a missing-style-file error without these.
        sudo tlmgr install ieeetran acmart elsarticle revtex amsmath amsfonts babel biblatex biber booktabs caption cite cleveref enumitem epstopdf etoolbox float geometry graphicx hyperref algorithms lineno listings microtype multirow natbib pgfplots siunitx subcaption tcolorbox tikz url wrapfig xcolor
    else
        echo "LaTeX is already installed. Skipping installation."
    fi
elif [ "$machine" == "Linux" ]; then
    if ! command -v python3 &> /dev/null; then
        echo "Installing Python 3..."
        sudo apt-get update
        sudo apt-get install -y python3 python3-pip python3-venv
    else
        echo "Python 3 is already installed."
    fi
    if ! command -v pdflatex &> /dev/null; then
        echo "Installing tailored TeX Live for Scientific Publishing..."
        sudo apt-get update
        sudo apt-get install -y texlive-latex-recommended texlive-fonts-recommended texlive-latex-extra texlive-publishers texlive-science texlive-bibtex-extra biber texlive-pictures
    else
        echo "LaTeX is already installed. Skipping installation."
    fi
else
    if ! command -v python3 &> /dev/null; then
        echo "Python 3 is not installed. Please install it manually."
        exit 1
    else
        echo "Python 3 is already installed."
    fi
fi

echo "Installing Backend dependencies..."
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# citeproc-py-styles bundles ~10,000 CSL style files (~15MB wheel) --
# large enough that a flaky connection can fail just this one package
# while the rest of requirements.txt installs fine, which would otherwise
# surface later as a confusing error the first time someone uses the
# citation-style picker in the LaTeX editor rather than here, right after
# install, where it's actually actionable.
python3 -c "import citeproc, citeproc_styles" 2>/dev/null && echo "Citation style engine (citeproc-py) installed successfully." || echo "WARNING: citeproc-py / citeproc-py-styles did not install correctly -- the citation-style picker in the LaTeX editor will not work until this is fixed (try: pip install citeproc-py citeproc-py-styles)."

echo "Starting Application..."
# Start Backend (which also serves the frontend on port 5000)
python3 run.py
"""
    with open(os.path.join(RELEASE_DIR, 'install.sh'), 'w') as f:
        f.write(install_sh)
    os.chmod(os.path.join(RELEASE_DIR, 'install.sh'), 0o755)
    
    # Create install.bat (Windows)
    install_bat = """@echo off
echo =====================================
echo      AI LaTeX Installer (Windows)
echo =====================================

:: Detect Python 3.10 executable specifically
set PYTHON_CMD=
py -3.10 --version >nul 2>&1
if %errorlevel% equ 0 (
    set PYTHON_CMD=py -3.10
    echo Found Python 3.10 executable: py -3.10
    goto SkipPython
)

python -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 10) else 1)" >nul 2>&1
if %errorlevel% equ 0 (
    set PYTHON_CMD=python
    echo Found Python 3.10 executable: python
    goto SkipPython
)

python3 -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 10) else 1)" >nul 2>&1
if %errorlevel% equ 0 (
    set PYTHON_CMD=python3
    echo Found Python 3.10 executable: python3
    goto SkipPython
)

echo Python 3.10 is not found. The encrypted application requires exactly Python 3.10.
winget --version >nul 2>&1
if %errorlevel% equ 0 (
    echo Installing Python 3.10 automatically via winget...
    winget install -e --id Python.Python.3.10 --accept-package-agreements --accept-source-agreements --override "/quiet InstallAllUsers=1 PrependPath=1 Include_pip=1"
    echo ---------------------------------------------------------
    echo Python 3.10 has been installed.
    echo PLEASE RESTART YOUR TERMINAL for the PATH changes to take effect!
    echo After restarting, run install.bat again.
    echo ---------------------------------------------------------
    pause
    exit /b
) else (
    echo Winget is not installed. Please install Python 3.10 manually from python.org and ensure you check "Add Python to PATH" during installation.
    pause
    exit /b
)

:SkipPython

:: Check LaTeX
pdflatex --version >nul 2>&1
if %errorlevel% equ 0 (
    echo LaTeX is already installed. Skipping installation.
    goto SkipLatex
)

echo ========================================================
echo LaTeX is not installed.
echo Downloading the Official TeX Live Windows Installer...
echo This installer will allow you to install the FULL 7GB
echo Complete LaTeX module so you never miss a package.
echo ========================================================
curl.exe -L -o install-tl-windows.exe "https://mirror.ctan.org/systems/texlive/tlnet/install-tl-windows.exe"

echo Launching TeX Live Installer...
echo Please ensure you select "full scheme (all programs and packages)" in the installer window.
echo This terminal will pause until you finish the installation.
start /wait install-tl-windows.exe
if exist install-tl-windows.exe del install-tl-windows.exe

echo TeX Live installation finished. 
echo IMPORTANT: You MUST restart this terminal after installation for LaTeX to work!
pause

:SkipLatex

:: The backend's compiler (backend/app/latex/compiler.py) looks for a local
:: backend\\tectonic.exe FIRST, before falling back to a much less resilient
:: three-pass pdflatex compile with no recovery from a missing .cls/.sty file
:: and classic 8-bit font encoding that chokes on many Unicode math symbols a
:: PDF's math font can produce. Without this step, EVERY Windows install
:: silently used that pdflatex fallback (macOS's install.sh gets tectonic via
:: Homebrew separately) -- this brings Windows onto the same, more robust
:: compile path. Pinned to a specific version (0.17.0), matching the same
:: exact-version convention already used throughout requirements.txt, rather
:: than a "latest" URL whose asset naming could change without notice.
if exist backend\\tectonic.exe (
    echo Tectonic is already installed. Skipping installation.
    goto SkipTectonic
)

echo ========================================================
echo Installing Tectonic (a modern, self-contained LaTeX engine)...
echo This gives compilation a more resilient path than pdflatex alone.
echo ========================================================
powershell -Command "try { Invoke-WebRequest -Uri 'https://github.com/tectonic-typesetting/tectonic/releases/download/tectonic%%400.17.0/tectonic-0.17.0-x86_64-pc-windows-msvc.zip' -OutFile 'tectonic.zip' } catch { exit 1 }"
if exist tectonic.zip (
    powershell -Command "Expand-Archive -Path 'tectonic.zip' -DestinationPath 'tectonic_extracted' -Force"
    if exist tectonic_extracted\\tectonic.exe (
        move /Y tectonic_extracted\\tectonic.exe backend\\tectonic.exe >nul
        echo Tectonic installed successfully.
    ) else (
        echo WARNING: Tectonic download succeeded but the executable was not found after extraction. Compilation will fall back to pdflatex.
    )
    del tectonic.zip
    if exist tectonic_extracted rmdir /s /q tectonic_extracted
) else (
    echo WARNING: Could not download Tectonic ^(no internet access, or GitHub unreachable^). Compilation will fall back to pdflatex, which needs the full TeX Live installation above.
)

:SkipTectonic

echo Installing Backend dependencies...
cd backend
%PYTHON_CMD% -m venv venv
call venv\\Scripts\\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

:: citeproc-py-styles bundles ~10,000 CSL style files (~15MB wheel) --
:: large enough that a flaky connection can fail just this one package
:: while the rest of requirements.txt installs fine, which would otherwise
:: surface later as a confusing error the first time someone uses the
:: citation-style picker in the LaTeX editor rather than here, right after
:: install, where it's actually actionable.
python -c "import citeproc, citeproc_styles" >nul 2>&1
if %errorlevel% equ 0 (
    echo Citation style engine ^(citeproc-py^) installed successfully.
) else (
    echo WARNING: citeproc-py / citeproc-py-styles did not install correctly -- the citation-style picker in the LaTeX editor will not work until this is fixed ^(try: pip install citeproc-py citeproc-py-styles^).
)
cd ..

echo Starting Application...
:: Start Backend (which also serves the frontend on port 5000)
cd backend
python run.py
pause
"""
    with open(os.path.join(RELEASE_DIR, 'install.bat'), 'w') as f:
        f.write(install_bat)

def create_zip():
    print("Creating Zip Archive...")
    zip_path = os.path.join(PROJECT_ROOT, '..', ZIP_NAME)
    if os.path.exists(zip_path):
        os.remove(zip_path)
        
    try:
        # The native zip command on macOS/Linux preserves permissions perfectly
        # and avoids the "Undefined error: 0" in macOS Archive Utility
        run_command(['zip', '-ry', zip_path, '.'], cwd=RELEASE_DIR)
    except Exception as e:
        print(f"Native zip failed, falling back to shutil.make_archive: {e}")
        base_name = os.path.join(PROJECT_ROOT, '..', 'Release')
        shutil.make_archive(base_name, 'zip', RELEASE_DIR)
        
    print(f"Release successfully created at: {zip_path}")

if __name__ == '__main__':
    clean_directories()
    copy_source()
    obfuscate_frontend()
    obfuscate_backend()
    prepare_release()
    create_zip()
    print("Done!")
