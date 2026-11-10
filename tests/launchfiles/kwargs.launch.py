import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report  # noqa: E402

from better_launch import launch_this  # noqa: E402


@launch_this
def main(known: int = 1, **kwargs):
    """Accepts arbitrary extra launch arguments."""
    report(event="args", known=known, extra=kwargs)
