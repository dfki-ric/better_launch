import os
import sys
import logging

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import PROBE  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


# What a probe needs to run and be tracked by the tests in an isolated env
ESSENTIAL_ENV = [
    "PATH",
    "PYTHONPATH",
    "LD_LIBRARY_PATH",
    "AMENT_PREFIX_PATH",
    "RMW_IMPLEMENTATION",
    "ROS_DOMAIN_ID",
    "ROS_AUTOMATIC_DISCOVERY_RANGE",
    "ROS_LOG_DIR",
    "BL_TEST_REPORT",
    "BL_TEST_MARKER",
]

PLAIN_SCRIPT = """
print("plain process prints TOKEN_PLAIN", flush=True)
raise ValueError("TOKEN_TRACEBACK")
"""


@launch_this
def main():
    """Processes producing output in various ways. Everything exits by itself."""
    bl = BetterLaunch()
    env = {"PROBE_EXIT_AFTER": "1"}

    def node(name, **kwargs):
        # Discovery is irrelevant here, so don't wait for it
        bl.node("", PROBE, name, ros_waittime=None, **kwargs)

    # Output sinks
    node(
        "loud",
        env=env | {"PROBE_PRINT": "TOKEN_SCREEN", "PROBE_LOG": "TOKEN_ROSLOG"},
    )
    node("quiet", env=env | {"PROBE_PRINT": "TOKEN_NONE"}, output="none")
    node("logged", env=env | {"PROBE_PRINT": "TOKEN_LOG"}, output="log")
    node("own", env=env | {"PROBE_PRINT": "TOKEN_OWN"}, output="own_log")

    # Nodes that bring their own logging setup
    node(
        "custom_format",
        env=env
        | {
            "PROBE_LOG": "TOKEN_CUSTOM",
            "RCUTILS_CONSOLE_OUTPUT_FORMAT": "CUSTOM {severity}: {message}",
        },
    )
    node(
        "colorized",
        env=env
        | {
            "PROBE_LOG": "TOKEN_COLOR",
            "RCUTILS_CONSOLE_OUTPUT_FORMAT": "[{severity}] {message}",
            "RCUTILS_COLORIZED_OUTPUT": "1",
        },
    )
    isolated_env = {k: os.environ[k] for k in ESSENTIAL_ENV if k in os.environ}
    node(
        "isolated",
        env=isolated_env | env | {"PROBE_LOG": "TOKEN_ISOLATED"},
        isolate_env=True,
    )

    # Not a ROS node at all
    bl.process([sys.executable, "-c", PLAIN_SCRIPT], "plain")

    # Python logging from the launchfile or libraries it uses
    logging.getLogger("user_lib").warning("python logs TOKEN_PYLOG")
