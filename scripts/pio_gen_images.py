# PlatformIO pre-build hook: embed adapter .bins + manifest into base image.
Import("env")
import subprocess
from pathlib import Path

root = Path(env["PROJECT_DIR"])
gen = Path(env["PROJECT_BUILD_DIR"]) / env["PIOENV"] / "generated"
gen.mkdir(parents=True, exist_ok=True)
subprocess.run([
    "python3", str(root / "../../../scripts/gen_adapter_manifest.py"),
    "--adapters-dir", str(root / "../../../build/firmware/adapters"),
    "--out-cpp", str(gen / "adapter_images.cpp"),
    "--out-json", str(root / "../../../build/firmware/manifest.json"),
], check=True)
