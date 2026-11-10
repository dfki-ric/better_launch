import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report, PROBE  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


@launch_this
def main(keeper: bool = True, exit_after: float = 1.0, stop_after: float = 0.0):
    """A short-lived node that is respawned twice. Unless disabled, a second long-running node
    keeps the launcher alive. If stop_after is set, the node is deliberately shut down then."""
    bl = BetterLaunch()

    if keeper:
        bl.node("", PROBE, "keeper", ros_waittime=None)

    phoenix = bl.node(
        "",
        PROBE,
        "phoenix",
        env={"PROBE_EXIT_AFTER": str(exit_after)},
        max_respawns=2,
        on_exit=lambda *args: report(event="on_exit"),
        ros_waittime=None,
    )

    if stop_after > 0.0:
        bl.run_later(stop_after, phoenix.shutdown, "deliberate stop", 3.0)
