import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report, PROBE  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


@launch_this
def main(keeper: bool = True):
    """A short-lived node that is respawned twice. Unless disabled, a second long-running node
    keeps the launcher alive."""
    bl = BetterLaunch()

    if keeper:
        bl.node("", PROBE, "keeper", ros_waittime=None)

    bl.node(
        "",
        PROBE,
        "phoenix",
        env={"PROBE_EXIT_AFTER": "1"},
        max_respawns=2,
        on_exit=lambda *args: report(event="on_exit"),
        ros_waittime=None,
    )
