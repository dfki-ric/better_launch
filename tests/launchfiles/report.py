"""Helpers for test launchfiles. Launchfiles import this after adding $BL_TEST_LAUNCHFILES to
sys.path, since included launchfiles cannot rely on their own __file__."""

import os
import json
import time

# Absolute path of the probe node executable
PROBE = os.path.join(os.environ["BL_TEST_LAUNCHFILES"], "probe_node.py")
LAUNCHFILES = os.environ["BL_TEST_LAUNCHFILES"]


def report(**facts) -> None:
    """Append a JSON line to the test's report file."""
    facts.setdefault("source", "launchfile")
    facts.setdefault("pid", os.getpid())
    facts.setdefault("time", time.monotonic())
    with open(os.environ["BL_TEST_REPORT"], "a") as f:
        f.write(json.dumps(facts) + "\n")
