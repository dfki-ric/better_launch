import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report, PROBE  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402
from better_launch.utils.settings import get_settings  # noqa: E402


# Settings of included launchfiles must be ignored
@launch_this(print_limit=99)
def child(shared: str = "default", extra: int = 0, unused: str = "untouched"):
    report(
        event="marker",
        step="child",
        args=dict(shared=shared, extra=extra, unused=unused),
        print_limit=get_settings().print_limit,
    )
    BetterLaunch().node("", PROBE, "child_probe")
