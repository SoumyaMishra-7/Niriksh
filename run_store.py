"""Local-only launcher. Run python run_store.py --setup once."""

import argparse
import shutil
import subprocess
import sys
import venv
from pathlib import Path

root = Path(__file__).resolve().parent
env = root / ".store-env"
python = env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
args = argparse.ArgumentParser()
args.add_argument("--setup", action="store_true")
args.add_argument("--sample", action="store_true")
opt = args.parse_args()


def run(*command, folder=root):
    subprocess.run(command, check=True, cwd=folder)


if opt.setup:
    npm = shutil.which("npm")
    if not npm:
        args.error("Install Node.js and npm first")
    venv.create(env, with_pip=True)
    run(
        python,
        "-m",
        "pip",
        "install",
        "-r",
        "backend/requirements.txt",
        "-r",
        "edge/requirements.txt",
    )
    run(npm, "ci")
    run(npm, "run", "build")
if not python.exists() or not (root / "dist/index.html").exists():
    args.error("First run python run_store.py --setup")
if opt.sample:
    run(python, "tools/sample_shelf.py", folder=root / "edge")
    run(
        python,
        "-m",
        "niriksh_edge.main",
        "--source",
        "sample.avi",
        "--realtime",
        folder=root / "edge",
    )
else:
    print("Open http://127.0.0.1:8000/operations", flush=True)
    run(
        python,
        "-m",
        "uvicorn",
        "app.store:app",
        "--host",
        "127.0.0.1",
        folder=root / "backend",
    )
