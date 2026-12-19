"""Build all documentation GIFs for AutoLaTeX."""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Allow running directly as `python3 scripts/generate_gifs/build_all.py`
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
sys.path.insert(0, str(SCRIPT_DIR))

from render_architecture_gif import build_architecture_assets  # noqa: E402
from render_conversion_gif import build_conversion_gif  # noqa: E402


def main() -> None:
    out_dir = REPO_ROOT / "docs" / "assets"
    print(f"Generating GIF assets into {out_dir} ...")

    arch_info = build_architecture_assets(out_dir)
    print("  [1/2] architecture.gif:", json.dumps(arch_info))

    conv_info = build_conversion_gif(out_dir)
    print("  [2/2] conversion-demo.gif:", json.dumps(conv_info))


if __name__ == "__main__":
    main()

