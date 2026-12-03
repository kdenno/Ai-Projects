The orchestrator is itself a Google ADK agent. You give it a goal, build a language arcade with this team, and a handful of tools: author the shared look, kick off each framework's worker, wait for the team, play a finished game in a real browser to check it, and send a builder back to fix one that does not work. Then you let it run. It hands each worker a small game, launches them all at once against a single shared board, paints that board live while five agents write in parallel, authors a themed home page, plays each game to judge it, and reorders any repairs itself. What you get at the end is a little arcade that teaches a language, assembled by five frameworks and run by a sixth.

### How it all works

The orchestrator is `agent_loop.py`, and the games it builds are written to a `site/` folder while you watch. Read this file for the story, open the modules it points at to see how the pieces fit, then run it from a terminal and watch the board fill in.

## Setup

- **`OPENAI_API_KEY`** and **`GOOGLE_API_KEY`** in the repo-root `.env`, The orchestrator and the workers read them with `dotenv`.

Run everything below from a terminal in **this folder**, `other_frameworks/the_agent_loop`.

## The orchestrator

Open `agent_loop.py` and `orchestrator.py`. `agent_loop.py` is the thin entry point: it discovers which workers we built and starts the agent. `orchestrator.py` is the agent and its tools. The agent itself decides the order of play; its goal-focused prompt lives in `prompts.py`. The tools are where the brittle, deterministic work lives, so the agent owns the decisions and the tools own the mechanics:

- **`author_style`** writes the shared `common.css`, the house style every game inherits, fitted to the language you chose and it runs once up front before the builders start. If the call fails, a plain built-in template is written instead, so the site always has a look.
- **`launch_worker(framework, objective)`** gives that framework's builder a learning objective and starts its worker as a subprocess, then returns straight away. The orchestrator invents a distinct objective for each builder and each builder invents its own game for it. The agent calls `launch_worker` once per framework, so all the workers build at the same time. The task text and all the prompts live in `prompts.py`, kept out of the code.
- **`wait_for_team`** blocks until every worker the agent started has exited, painting the shared board live the whole time with `live_board.py`: each game in its own color, with the steps that worker writes for itself appearing beneath. This is the part to watch. A worker that hangs is given a time limit and then stopped, so the wait always returns.
- **`test_game(slug)`** plays one finished game to judge it. It hands the game to a short-lived QA agent that picks up a browser through the Playwright MCP server, opens the game, clicks around, watches the console, and reports whether it works. A fresh agent per game keeps each browser session small and focused.
- **`relaunch_worker(framework, problem)`** drops a fix task naming the symptom and relaunches just that one worker. Each game gets at most one fix attempt; a game still broken after its repair is left visible rather than retried forever.
- **`build_hub`** writes the themed `index.html` home page at the end, once the games are built and checked, linking each one by the title its builder gave it. As with the style, a plain template is written if the call fails, so there is always a front door.

## Run it

```bash
uv run agent_loop.py
```

Watch the board: five games light up in five colours and fill in as the agents work, then the orchestrator plays each one to check it. When it finishes it prints a link to `site/index.html`. Open it and play.

A few flags:

- `uv run agent_loop.py --language French` builds the whole arcade in another language. Any language works; it goes straight into the prompts.
- `uv run agent_loop.py --skip agno mastra` leaves workers out.
- `uv run agent_loop.py --dry-run` prints the team it would assemble and stops, without running the agent or spending anything.
- `uv run agent_loop.py --no-open` builds the arcade but does not open it in your browser at the end.

## Choosing the models

Open `config.py`. Two lines set the models: one for the ADK orchestrator, one for the workers. The demo uses the larger models for the best-looking result. To run cheaply, swap them for the lighter ones named in the comments. That is the only place models are set.
