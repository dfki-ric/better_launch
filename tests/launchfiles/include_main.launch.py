import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report, LAUNCHFILES  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


@launch_this(print_limit=10)
def main(shared: str = "from_main", target: str = "include_child.launch.py"):
    """Includes another launchfile inside a group."""
    bl = BetterLaunch()

    report(event="marker", step="before")
    with bl.group("inc"):
        bl.include(None, os.path.join(LAUNCHFILES, target), extra=5)
    report(event="marker", step="after")
