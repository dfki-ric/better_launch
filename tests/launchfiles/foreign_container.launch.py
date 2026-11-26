import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


@launch_this
def main():
    """Starts a plain component container that another launch can reuse."""
    bl = BetterLaunch()
    with bl.group("shared"):
        bl.node(
            "rclcpp_components", "component_container", "container", ros_waittime=15.0
        )
    report(event="done")
