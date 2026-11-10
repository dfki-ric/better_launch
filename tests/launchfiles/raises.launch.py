import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import PROBE  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


@launch_this
def main():
    """Starts a node, then fails."""
    bl = BetterLaunch()
    bl.node("", PROBE, "bystander")
    raise RuntimeError("launchfile failure")
