# Distribution Pipeline

This folder contains the scripts needed to build and package the AI-Powered Journal platform into a small, standalone Windows `.exe` setup file.

## Prerequisites
Before compiling, you need to install the following on your Windows machine:
1. Python (3.10+)
2. Node.js & npm (for building Vite frontend)
3. Inno Setup (Download from: https://jrsoftware.org/isinfo.php)
4. PyInstaller (`pip install pyinstaller`)

## Compilation Steps

### Step 1: Build the Executable
Open your terminal inside this `distribution` folder and run:
```bash
python build.py
```
This script will:
1. Compile the React frontend into static files.
2. Copy them into the backend.
3. Run PyInstaller to compress the entire Python backend and frontend into an encrypted standalone application.

### Step 2: Generate the Setup Installer
1. Open the **Inno Setup Compiler** application on your Windows machine.
2. Go to **File -> Open** and select the `installer.iss` file located in this `distribution` folder.
3. Click the **Compile** button (the green play arrow).

### Done!
Inno Setup will gather the compiled PyInstaller files and generate a highly compressed, professional setup wizard called `Setup_AI_Journal.exe` in the `dist_installer` folder (created next to your project root).

You can now distribute this small `.exe` to your users! During installation, it will extract the app and when they open it, it will auto-launch the browser and intelligently manage their Ollama and AI model downloads based on their specific hardware.
