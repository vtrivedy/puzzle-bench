"""Build a portable viewer from public Harbor task files."""

import json
from pathlib import Path
import re
import shutil
import tempfile

from PIL import Image

from ..tasks import validate_task


STATIC = Path(__file__).parent / "static/tasks"
CATALOG_PREFIX = "window.JIGSAW_TASKS = "
VIEWER_FILES = {"index.html", "browser.css", "browser.js", "catalog.js", "tasks", "logo.svg"}


def _public_file(path: Path, root: Path) -> Path:
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(root.resolve(strict=True)) or not resolved.is_file():
        raise ValueError(f"File is outside its public task folder: {path}")
    if path.is_symlink():
        raise ValueError(f"Task assets must be regular files: {path}")
    return resolved


def _organizer_records(tasks_dir: Path, task_dirs: list[Path]) -> dict:
    path = tasks_dir / "catalog.json"
    if not path.exists():
        return {}
    catalog = json.loads(_public_file(path, tasks_dir).read_text())
    if not isinstance(catalog, dict) or not isinstance(catalog.get("tasks"), list):
        raise ValueError("Task catalog must contain a tasks list")
    records = {}
    names = {task.name for task in task_dirs}
    for entry in catalog["tasks"]:
        if (not isinstance(entry, dict) or not isinstance(entry.get("id"), str)
                or entry["id"] not in names or entry["id"] in records
                or entry.get("path") != entry["id"]):
            raise ValueError("Catalog entries must name each task directory once")
        if entry.get("track") not in ("core", "scaling", "choice", "main", "paired"):
            raise ValueError("Catalog track must be core, scaling, or choice")
        if any(not isinstance(entry.get(key), str) for key in ("source", "behavior")):
            raise ValueError("Catalog source and behavior must be text")
        if entry.get("quality", "") not in ("", "draft", "reviewed"):
            raise ValueError("Catalog quality must be draft or reviewed")
        if not isinstance(entry.get("title", ""), str):
            raise ValueError("Catalog title must be text")
        records[entry["id"]] = {key: entry.get(key, "") for key in ("track", "source", "title", "behavior", "quality")}
    if set(records) != names:
        raise ValueError("Catalog does not cover the task directories")
    return records


def _task_record(task_dir: Path, destination: Path, organizer: dict | None = None) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", task_dir.name) or task_dir.is_symlink():
        raise ValueError(f"Invalid task directory: {task_dir.name}")
    public = task_dir / "environment" / "puzzle"
    if any(path.is_symlink() for path in (task_dir / "environment", public, public / "pieces")):
        raise ValueError("Public task directories must not be symlinks")
    task_file = _public_file(public / "task.json", public)
    task = json.loads(task_file.read_text())
    validate_task(task)
    track = "choice" if task["kind"] == "completion" else "core"
    if organizer is not None:
        if ((organizer["track"] == "choice" and task["kind"] != "completion")
                or organizer["track"] == "scaling" and task["kind"] != "assembly"):
            raise ValueError("Catalog track does not match the task type")
    instruction = _public_file(task_dir / "instruction.md", task_dir)
    target = destination / "tasks" / task_dir.name
    (target / "pieces").mkdir(parents=True)
    shutil.copyfile(task_file, target / "task.json")
    shutil.copyfile(instruction, target / "instruction.md")
    for piece_id in task["piece_ids"]:
        source = _public_file(public / "pieces" / f"{piece_id}.png", public)
        with Image.open(source) as image:
            if image.size != (task["canvas_size"], task["canvas_size"]):
                raise ValueError(f"Piece size does not match task.json: {source}")
            piece_size = list(image.size)
        shutil.copyfile(source, target / "pieces" / f"{piece_id}.png")
    reference_size = None
    if task["reference"] is not None:
        source = _public_file(public / task["reference"], public)
        with Image.open(source) as image:
            reference_size = list(image.size)
        shutil.copyfile(source, target / task["reference"])
    return {**task, "id": task_dir.name, "path": f"tasks/{task_dir.name}",
            "instruction": instruction.read_text(), "piece_size": piece_size,
            "reference_size": reference_size,
            "organizer": organizer or {"track": track, "source": "", "title": "", "behavior": ""}}


def build_viewer(tasks_dir: Path, output: Path) -> Path:
    """Copy public inputs and static UI into output; return its index.html path."""
    tasks_dir = Path(tasks_dir).resolve(strict=True)
    output = Path(output).absolute()
    if (output.is_symlink() or output.resolve().is_relative_to(tasks_dir)
            or tasks_dir.is_relative_to(output.resolve())):
        raise ValueError("Viewer output must be outside the task directory")
    task_dirs = sorted(path for path in tasks_dir.iterdir()
                       if path.is_dir() and (path / "task.toml").is_file())
    if not task_dirs:
        raise ValueError(f"No Harbor tasks found in {tasks_dir}")
    organizer = _organizer_records(tasks_dir, task_dirs)
    if output.exists() and any(output.iterdir()):
        catalog = output / "catalog.js"
        if ({path.name for path in output.iterdir()} != VIEWER_FILES
                or not catalog.is_file()
                or not catalog.read_text().startswith(CATALOG_PREFIX)
                or any(path.is_symlink() for path in output.rglob("*"))):
            raise FileExistsError(f"Output is not an existing task viewer: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{output.name}-", dir=output.parent) as temporary:
        stage = Path(temporary)
        records = [_task_record(task, stage, organizer.get(task.name)) for task in task_dirs]
        data = json.dumps(records, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")
        (stage / "catalog.js").write_text(f"{CATALOG_PREFIX}{data};\n")
        for name in ("index.html", "browser.css", "browser.js"):
            shutil.copyfile(STATIC / name, stage / name)
        shutil.copyfile(Path(__file__).parent / "assets/logo.svg", stage / "logo.svg")
        if output.exists():
            shutil.rmtree(output)
        shutil.copytree(stage, output)
    return output / "index.html"
