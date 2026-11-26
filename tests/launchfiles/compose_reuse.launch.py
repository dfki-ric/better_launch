import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


@launch_this
def main():
    """Loads a component into a container started by another launch."""
    bl = BetterLaunch()
    with bl.group("shared"):
        with bl.compose("container", reuse_existing=True):
            bl.component("composition", "composition::Talker", "reused_talker")
    report(event="done")
