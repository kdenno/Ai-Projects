"""The two models the agent loop uses, kept in one place so they are easy to swap.

The orchestrator (Google ADK) authors the shared look and the hub page; the five
workers build the games.
"""

import os

ORCHESTRATOR_MODEL = os.environ.get("ORCHESTRATOR_MODEL", "gemini-3.1-flash-lite")  # pricey:  gemini-3.5-flash
WORKER_MODEL = os.environ.get("WORKER_MODEL", "gpt-5.4-mini")  # pricey: gpt-5.5
