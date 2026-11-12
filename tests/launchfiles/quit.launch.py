import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report, PROBE  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


@launch_this
def main():
    """Shuts down the way the TUI does when quitting. The talker does not handle being
    interrupted and prints a traceback when stopped."""
    bl = BetterLaunch()
    bl.node("", PROBE, "probe", ros_waittime=None)
    bl.node(
        "examples_rclpy_minimal_publisher",
        "publisher_local_function",
        "talker",
        ros_waittime=None,
    )

    def quit():
        report(event="quitting")
        bl.shutdown("user request")

    bl.run_later(2.0, quit)
