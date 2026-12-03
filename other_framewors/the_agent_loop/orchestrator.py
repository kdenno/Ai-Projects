"""The orchestrator: a Google ADK agent that runs the agent loop

The orchestrator is not a python loop that calls the workers. It is itself an ADK agent, 
given a goal (build a language arcade with this team) and tools for the mechanical parts: author the shared
look, kick off each framework's builder, wait for the team, play each finished game in a real browser to check it, 
and send a builder back once to fix a game that does not work. The agent owns the decisions;
the tools own the mechanics

The whole run lives on one event loop. The launch and wait tools spawn workers with plain 
subprocess.Popen (no asyncio transports to outlive the loop), and the browser QA closes its MCP
toolset in-loop, so there is no "event loop is closed" teardown.
"""

from __future__ import annotations

import asyncio
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

from quiet import silence

silence()

from google.adk.agents import LlmAgent
from google.adk.agents.invocation_context import LlmCallsLimitExceededError
from google.adk.agents.run_config import RunConfig
from google.adk.runners import InMemoryRunner
from google.genai import types
from rich.live import Live

import board
import catalog
import config
import css_agent
import live_board
import prompts
import qa_agent

_APP = "agent_loop"
_MAX_TURNS = 80 #bounds the outer loop so it can not thrash
GAME_FILES = ("game.html", "game.css", "game.js")
WORKER_TIMEOUT = int(os.environ.get("WORKER_TIMEOUT_S", "300")) # a worker hung past this is stopped so that runner never stalls
QA_TIMEOUT = int(os.environ.get("QA_TIMEOUT_S", "150"))  # a browser QA wedged past this is given up on so the run never stalls
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)

def _read_title(game_html: Path) -> str:
    """The title the builder gave its game, read from game.html (empty if not found)."""
    try:
        match = _TITLE_RE.search(game_html.read_text(encoding="utf-8"))
    except OSError:
        return ""
    return match.group(1).strip if match else ""

def is_built(folder: Path) -> bool:
    """True if all three game files exist in the folder and are non-empty"""
    return all((folder / f).exists() and (folder / f).stat().st_size for f in GAME_FILES)

def _launch(goal_id: int, worker: dict, board_path: Path) -> subprocess.Popen:
    """Start one worker as a subprocess against the shared board.

    stdout and stderr go to DEVNULL: a worker's framework banner would otherwise tear
    the live board, and the worker only ever talks to us through the board. On POSIX,
    start_new_session puts the worker and its uv/npx/MCP tree in their own session so a
    timeout can stop the whole tree at once; on Windows the same job is done by
    taskkill /T in _terminate, so no new group is needed at launch.
    """
    argv = catalog.launch_argv(worker, goal_id, board_path)
    cwd = str((catalog.HERE / worker["file"]).resolve().parent)
    group = {} if sys.platform == "win32" else {"start_new_session": True}
    return subprocess.Popen(
        argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=cwd, **group
    )

def _terminate(proc: subprocess.Popen) -> None:
    """Stop a worker and its uv/npx/MCP child tree (used only when a worker overruns its timeout)
    On Windows taskkill /T kills the whole tree by pid; on POSIX a SIGTERM to
    the process group does the same."""
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except (ProcessLookupError, OSError):
        pass

class Team:
    """The Orchestrator's working state: the discovered workers and what has been lauched so far.
    The tools read and mutate this; the agent never sees this"""

    def __init__(self, language: str, workers: list[dict], site_dir: Path, board_path: Path) -> None:
        self.language = language
        self.workers = workers
        self.site_dir = site_dir
        self.board_path = board_path
        self.by_key = { w['key']: w for w in workers}
        self.by_slug = {w['slug']: w for w in workers}
        self.objectives: dict[str, str] = {}  # slug -> the objective the orchestrator assigned
        self.registry: dict[int, dict] = {}  # goal id -> worker (with its objective), colours the live board
        self.pending: list[subprocess.Popen] = []  # launched but not yet waited for
        self.fixed: set[str] = set()  # slugs that have had their one fix

    def _built(self, slug: str) -> bool:
        return is_built(self.site_dir / slug)

    def status(self) -> bool:
        lines = []
        for w in self.workers:
            slug = w['slug']
            objective = self.objectives.get(slug)
            who = f"{w['name']} ({objective})" if objective else w['name']
            lines.append(f"  {who} [{slug}/]: {'built' if self._built(slug) else 'NOT built'}")
        
        return "Team status:\n" + "\n".join(lines)

    def finished_games(self) -> list[dict]:
        """The built games as [{label, slug}] each labelled by the title its builder gave it"""
        games = []
        for worker in self.workers:
            slug = worker['slug']
            if not self._built(slug):
                continue
            label = _read_title(self.site_dir / slug / "game.html") or self.objectives.get(slug) or worker["name"]
            games.append({"label": label, "slug": slug})
        return games


def make_tools(team: Team) -> list:
    """Build the orchestrator agent's tools as closures over the team state."""

    async def author_style() -> str:
        """Author the arcade's shared house style(common.css). Do this once, before 
        the builders start"""
        await css_agent.author_style(team.language, team.site_dir)
        return "Authored common.css, the shared house style for the arcade."

    def launch_worker(framework: str, objective: str) -> str:
        """Start one framework's builder, giving it a learning objective to build a game
        for. The builder invents the game itself. Returns immediately; it works in the
        background. Start all your builders, then call wait_for_team.

        Args:
            framework: the framework key, one of strands, pydantic, maf, agno, mastra.
            objective: the {language} learning objective this builder's game teaches,
                e.g. "greetings" or "common verbs". Give each builder a different one.
        """
        worker = team.by_key.get(framework)
        if worker is None:
            return f"No builder named '{framework}'. Your team is: {','.join(team.by_key)}"
        slug = worker['slug']
        if slug in team.objectives:
            return f"{worker['name']} is already building a game on {team.objectives[slug]}"
        team.objectives[slug] = objective
        (team.site_dir / slug).mkdir(parents=True, exist_ok=True)
        task = prompts.GAME_TASK.format(language=team.language, objective=objective, slug=slug)
        goal_id = board.add_goal(task)
        team.registry[goal_id] = {**worker, "objective": objective}
        team.pending.append(_launch(goal_id, worker, team.board_path))
        return f"Launched {worker['name']} to invent a {team.language} game teaching {objective} (folder {slug}/)."

    async def wait_for_team() -> str:
        """Wait until every builder you have started has finished, watching the shared 
        board fill in while they work. Returns which games are now built."""
        procs = team.pending
        team.pending = []
        if not procs:
            return team.status()
        started = time.monotonic()
        stopped = False
        with Live(live_board.render(team.registry), console=live_board.console, refresh_per_second=8) as live:
            while any(p.poll() is None for p in procs):
                 
                if not stopped and time.monotonic() - started > WORKER_TIMEOUT:
                    for p in procs:
                        if p.poll() is None:
                            _terminate(p)
                    stopped = True
                await asyncio.sleep(0.15)
            live.update(live_board.render(team.registry))
        return team.status()

    async def test_game(slug: str) -> str:
        """Open one finished game in a real browswer and play it to judge whether it 
        works. Watch the browser to see the game being played

        Args:
        slug: the builder's folder name, which is its framework key e.g strands.
        """
        worker = team.by_slug.get(slug)
        if worker is None:
            return f"No game in folder '{slug}'. Folders: {', '.join(team.by_slug)}."
        
        if not team._built(slug):
            missing = [f for f in GAME_FILES if not (team.site_dir / slug / f).exists() or not (team.site_dir / slug / f).stat().st_size]
            return f"{slug} is not built yet (missing or empty: {', '.join(missing)}). Wait for the team, or fix it."
        uri = (team.site_dir / slug / "game.html").resolve().as_uri()
        live_board.console.print(f"Playing {worker['name']}'s game to check it", style=worker['colour'])
        try:
            verdict = await asyncio.wait_for(
                qa_agent.judge_game(team.language, team.objectives.get(slug, ""), uri),
                timeout=QA_TIMEOUT
            )
        except Exception as exc:
            live_board.console.print(f" could not finish checking {worker['name']} ({type(exec).__name__})", style="dim")
            return f"Could not finish checking {slug} ({type(exec).__name__}); leave it as built."
        if not verdict:
            live_board.console.print(f" could not play {worker['name']} (browser available)", style="dim")
            return f"Could not play {slug} (the browser may be unavailable); leave it as built."
        works = bool(verdict.get("works"))
        note = verdict.get("note", "")
        live_board.console.print(f"  {worker['name']}: {'WORKS' if works else 'BROKEN'}. {note}", style="green" if works else "red")
        return f"{slug}: {'WORKS' if works else 'BROKEN'}. {note}"



