"""Run repo commands on Modal with the current checkout.

    uv run --no-sync modal run puzzlebench/tools/modal_jobs.py --cmd "python -m unittest discover -s tests"
    uv run --no-sync modal run puzzlebench/tools/modal_jobs.py --cmds jobs.json --out output/modal/search

--cmds is a JSON list of shell commands; each runs in its own container, in parallel.
Commands run in /repo. Files a command writes under /out come back to <out>/<index>/,
next to log.txt with its output.
"""
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile

import modal

ROOT = Path(__file__).resolve().parents[2]
image = (modal.Image.debian_slim(python_version="3.12")
         .apt_install("g++", "ffmpeg")
         .pip_install("numpy==2.3.5", "Pillow==12.3.0", "mcp==2.3.0", "uvicorn==0.54.0", "httpx==0.28.1",
                      "imageio==2.38.1", "imageio-ffmpeg==0.6.0",
                      "harbor[modal]==0.23.0", "modal==1.6.1", "dockerfile-parse==2.0.1")
         .env({"PYTHONPATH": "/repo", "PYTHONDONTWRITEBYTECODE": "1"})
         .add_local_dir(ROOT, "/repo", ignore=[".git", ".venv", ".claude", "output", "jobs", "build", "dist",
                                               "**/__pycache__", "**/.DS_Store"]))
app = modal.App("puzzlebench-jobs", image=image)


@app.function(cpu=2, memory=4096, timeout=4 * 3600)
def run(cmd: str) -> tuple[int, str, bytes]:
    shutil.rmtree("/out", ignore_errors=True)  # Containers are reused across inputs.
    Path("/out").mkdir()
    process = subprocess.run(["bash", "-c", cmd], cwd="/repo", capture_output=True, text=True)
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        tar.add("/out", arcname=".")
    return process.returncode, (process.stdout + process.stderr)[-200_000:], buffer.getvalue()


@app.local_entrypoint()
def main(cmd: str = "", cmds: str = "", out: str = "output/modal"):
    commands = [cmd] if cmd else json.loads(Path(cmds).read_text())
    for index, result in enumerate(run.map(commands, return_exceptions=True)):
        target = Path(out) / str(index)
        target.mkdir(parents=True, exist_ok=True)
        if isinstance(result, Exception):
            (target / "log.txt").write_text(repr(result))
            print(f"[{index}] failed: {result!r}")
            continue
        code, log, data = result
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            tar.extractall(target, filter="data")
        (target / "log.txt").write_text(log)
        print(f"[{index}] exit {code}: {commands[index].splitlines()[0][:100]}")
