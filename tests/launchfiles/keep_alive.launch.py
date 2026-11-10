import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report, PROBE  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


@launch_this(keep_alive=True)
def main():
    """Like exit_after, but the launcher should stay alive after the node exits."""
    bl = BetterLaunch()
    bl.node(
        "",
        PROBE,
        "short_lived",
        env={"PROBE_EXIT_AFTER": "1"},
        on_exit=lambda *args: report(event="on_exit"),
    )
