import os
import sys
import time

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


@launch_this
def main(count: int = 3):
    """Starts a few non-ROS processes."""
    bl = BetterLaunch()

    start = time.monotonic()
    for i in range(count):
        bl.process(["sleep", "60"], f"sleeper{i}")

    report(
        event="started",
        elapsed=time.monotonic() - start,
        ros_node_created=bl._ros_adapter is not None,
    )
