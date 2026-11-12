import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import PROBE  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


@launch_this
def main():
    """Node output is captured and routed according to the node's output setting."""
    bl = BetterLaunch()
    env = {"PROBE_EXIT_AFTER": "1"}
    bl.node("", PROBE, "loud", env=env | {"PROBE_PRINT": "TOKEN_SCREEN"})
    bl.node("", PROBE, "quiet", env=env | {"PROBE_PRINT": "TOKEN_NONE"}, output="none")
    bl.node("", PROBE, "logged", env=env | {"PROBE_PRINT": "TOKEN_LOG"}, output="log")
