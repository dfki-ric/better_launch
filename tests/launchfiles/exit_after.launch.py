import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import PROBE  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


@launch_this
def main():
    """A single probe node that exits by itself after one second."""
    bl = BetterLaunch()
    bl.node("", PROBE, "short_lived", env={"PROBE_EXIT_AFTER": "1"})
