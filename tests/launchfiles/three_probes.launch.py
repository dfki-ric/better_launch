import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report, PROBE  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


@launch_this
def main(stubborn: bool = False):
    """Starts three probe nodes in order. If stubborn, the second one ignores SIGINT/SIGTERM."""
    bl = BetterLaunch()

    for name in ("first", "second", "third"):
        env = {"PROBE_IGNORE_SIGNALS": "1"} if stubborn and name == "second" else {}
        # DDS discovery can take several seconds, so don't rely on the default waittime
        node = bl.node("", PROBE, name, env=env, ros_waittime=15.0)

        # What is true at the moment node() returns
        report(
            event="node_returned",
            name=name,
            running=node.is_running,
            connected=node.is_ros2_connected(0.0),
        )
