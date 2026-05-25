#!/usr/bin/env python3
"""Backward-compatible entrypoint for older scripts."""

from agent_harness.base import *  # noqa: F401,F403
from agent_harness.cli import main


if __name__ == "__main__":
    main()
