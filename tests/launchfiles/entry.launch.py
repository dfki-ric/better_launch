import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report, PROBE  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402
from better_launch.utils.settings import get_settings  # noqa: E402


@launch_this
def main(name: str = "entry", count: int = 1, flag: bool = False):
    """Reports its launch arguments and starts a probe.

    Parameters
    ----------
    count : int
        How many things to count.
    """
    report(
        event="args",
        args=dict(name=name, count=count, flag=flag),
        print_limit=get_settings().print_limit,
    )
    BetterLaunch().node("", PROBE, name)
