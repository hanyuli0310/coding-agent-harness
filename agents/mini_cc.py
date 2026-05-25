#!/usr/bin/env python3
"""Compatibility entrypoint for the packaged agent harness."""

from agent_harness.cli import *  # noqa: F401,F403


if __name__ == "__main__":
    main()
