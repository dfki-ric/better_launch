import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


@launch_this
def main():
    """Lifecycle nodes and composition with stock ROS2 nodes."""
    bl = BetterLaunch()

    # DDS discovery can take several seconds, so don't rely on the default waittimes. The
    # lifecycle waittime is only spent on nodes that are not lifecycle nodes.
    lc_waits = dict(ros_waittime=15.0, lifecycle_waittime=10.0)
    bl.node("lifecycle", "lifecycle_talker", "lc_default", **lc_waits)
    bl.node(
        "lifecycle",
        "lifecycle_talker",
        "lc_configured",
        lifecycle_target="CONFIGURED",
        **lc_waits,
    )

    with bl.group("comp"):
        with bl.compose("container"):
            bl.component("composition", "composition::Talker", "talker")
            bl.component("composition", "composition::Listener", "listener")

    report(event="done")
