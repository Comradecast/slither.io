from __future__ import annotations

import argparse
import shutil
from pathlib import Path


DEFAULT_EXTENSION_DIR = Path(r"C:\dev\slither_extension")
REPO_ROOT = Path(__file__).resolve().parents[2]
SOURCE_RUNTIME = REPO_ROOT / "sandbox" / "extension_runtime" / "inject.js"


def sync_extension_runtime(extension_dir: Path = DEFAULT_EXTENSION_DIR) -> Path:
    destination = extension_dir / "inject.js"
    if not SOURCE_RUNTIME.exists():
        raise FileNotFoundError(f"Runtime source not found: {SOURCE_RUNTIME}")
    if not (extension_dir / "manifest.json").exists():
        raise FileNotFoundError(f"Extension manifest not found: {extension_dir / 'manifest.json'}")
    shutil.copyfile(SOURCE_RUNTIME, destination)
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync repo inject.js into the loaded browser extension.")
    parser.add_argument(
        "--extension-dir",
        type=Path,
        default=DEFAULT_EXTENSION_DIR,
        help="Directory containing the Firefox/Chromium unpacked extension manifest.",
    )
    args = parser.parse_args()
    destination = sync_extension_runtime(args.extension_dir)
    print(f"Synced {SOURCE_RUNTIME} -> {destination}")


if __name__ == "__main__":
    main()
