import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report, LAUNCHFILES  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


@launch_this
def main():
    """Includes a plain ROS2 launchfile."""
    bl = BetterLaunch()
    bl.include(
        None, os.path.join(LAUNCHFILES, "ros2_child.launch.py"), greeting="hello"
    )
    report(event="marker", step="after")
