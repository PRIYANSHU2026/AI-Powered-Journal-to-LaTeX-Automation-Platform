import os
import subprocess
import logging
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

logger = logging.getLogger(__name__)

router = APIRouter()

class PullModelRequest(BaseModel):
    model: str

@router.get("/hardware")
async def get_hardware_info():
    """Detects GPU and recommends AI suite."""
    has_high_end_gpu = False
    gpu_name = "Unknown or CPU"
    
    try:
        if os.name == 'nt':
            output = subprocess.check_output("wmic path win32_VideoController get name", shell=True).decode()
            # typical output has 'Name' on first line, then the GPU names
            lines = [line.strip() for line in output.split('\n') if line.strip() and line.strip() != "Name"]
            if lines:
                gpu_name = lines[0]
                if any(x in gpu_name.upper() for x in ["RTX", "RX 6", "RX 7", "RX 8", "GTX 1080", "GTX 1660"]):
                    has_high_end_gpu = True
        else:
            # Simple check for macOS/Linux for now
            has_high_end_gpu = False 
    except Exception as e:
        logger.error(f"Failed hardware check: {e}")

    # Set recommendations
    if has_high_end_gpu:
        models = ["qwen2.5:32b", "deepseek-r1:32b", "qwen2.5-coder:32b"]
        suite = "High-End Suite"
    else:
        models = ["qwen2.5:4b", "deepseek-coder-v2:lite", "gemma:3b"]
        suite = "Standard Suite"

    return {
        "gpu_detected": gpu_name,
        "is_high_end": has_high_end_gpu,
        "recommended_suite": suite,
        "recommended_models": models
    }

@router.get("/ollama/status")
async def get_ollama_status():
    """Checks if Ollama is installed and running."""
    try:
        # First check if the command exists
        subprocess.run(["ollama", "--version"], capture_output=True, check=True)
        return {"installed": True}
    except (subprocess.CalledProcessError, FileNotFoundError):
        return {"installed": False}

@router.post("/ollama/install")
async def install_ollama():
    """Initiates Ollama installation based on OS."""
    try:
        if os.name == 'nt':
            # Windows: Download and run installer silently
            import urllib.request
            installer_path = os.path.join(os.getenv('TEMP', 'C:\\temp'), 'OllamaSetup.exe')
            urllib.request.urlretrieve("https://ollama.com/download/OllamaSetup.exe", installer_path)
            subprocess.Popen([installer_path, '/SILENT'])
            return {"status": "installing", "message": "Ollama is installing in the background."}
        else:
            subprocess.Popen("curl -fsSL https://ollama.com/install.sh | sh", shell=True)
            return {"status": "installing", "message": "Ollama is installing in the background."}
    except Exception as e:
        logger.error(f"Ollama install failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/ollama/pull")
async def pull_ollama_model(request: PullModelRequest):
    """Pulls an Ollama model in the background."""
    try:
        subprocess.Popen(["ollama", "pull", request.model])
        return {"status": "pulling", "model": request.model}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to pull model: {e}")
