# Annotations must still be resolved to types
from __future__ import annotations

import os
import sys
from typing import Literal

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402
from better_launch.utils.settings import get_settings  # noqa: E402


@launch_this(print_limit=10)
def main(
    name: str,
    count: int = 3,
    ratio: float = 0.5,
    flag: bool = False,
    mode: Literal["fast", "slow"] = "fast",
):
    """Reports its launch arguments.

    Parameters
    ----------
    name : str
        Who to greet.
    count : int
        How often to greet.
    """
    args = dict(name=name, count=count, ratio=ratio, flag=flag, mode=mode)
    report(
        event="args",
        args=args,
        types={k: type(v).__name__ for k, v in args.items()},
        launch_args=BetterLaunch().launch_args,
        print_limit=get_settings().print_limit,
    )
