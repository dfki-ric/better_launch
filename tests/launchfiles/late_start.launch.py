import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report, PROBE  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


@launch_this(keep_alive=True)
def main():
    """Starts a node from a short-lived thread."""
    bl = BetterLaunch()

    def start():
        bl.node("", PROBE, "late", ros_waittime=None)
        report(event="started")

    bl.run_later(0.1, start)
