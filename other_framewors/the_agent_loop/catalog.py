"""The worker manifest: which framework builds which game, how to launch it, and 
the color it flies in on the live board

Discovery is just "is the file there". if its not there(the worker file) its game is quietly left out and the team is smaller. The launch paths are the only place the cross-folder layout is written down, so a folder rename
is a one-line fix here
"""

from __future__ import annotations

import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent

# One record per framework key is also the slug,
# the folder its game is built into; file is relative to this folder; colour is a
# rich colour for the live board; runner picks the launcher (uv run vs npx tsx).
WORKERS = [
    {"key": "strands", "name": "AWS Strands", "colour": "cyan", "file": "../strands/strands_worker.py", "runner": "python"},
    {"key": "pydantic", "name": "Pydantic AI", "colour": "green", "file": "../strands/pydantic_worker.py", "runner": "python"},
    {"key": "maf", "name": "Microsoft Agent Framework", "colour": "magenta", "file": "../agno/maf_worker.py", "runner": "python"},
    {"key": "agno", "name": "Agno", "colour": "yellow", "file": "../agno/agno_worker.py", "runner": "python"},
    {"key": "mastra", "name": "Mastra", "colour": "blue", "file": "../mastra/worker.ts", "runner": "node"},
]

def discover(skip: tuple[str, ...] = ()) -> list[dict]:
    """The worker whose files exist on disk, minus any skipped key. Each result in its manifest 
    record with slug set to its key( the folder its game builds into) 
    the game itself is invented at runtime, so nothing about it is fixed here.
    """
    found = []
    for worker in WORKERS: 
        if worker['key'] in skip:
            continue
        if(HERE / worker["file"]).exists():
            found.append({**worker, "slug": worker['key']})

    return found

def launch_argv(worker: dict, task_id: int, board_path: Path) -> list[str]:
    """The subprocess argv that runs a worker against the shared board.

    The launcher (uv or npx) is resolved to its full path with shutil.which. On Windows
    a bare "npx" is not found by subprocess.Popen, because npx is a .cmd shim and Popen
    does not consult PATHEXT; resolving it first is what the MCP libraries do to spawn
    npx, and on Mac and Linux which returns the same plain path."""
    path = str((HERE / worker["file"]).resolve())
    if worker["runner"] == "python":
        return [shutil.which("uv") or "uv", "run", path, str(task_id), str(board_path)]
    return [shutil.which("npx") or "npx", "tsx", path, str(task_id), str(board_path)]