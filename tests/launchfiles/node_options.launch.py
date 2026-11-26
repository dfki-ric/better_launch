import os
import sys
import logging

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report, PROBE, LAUNCHFILES  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


PARAMS_YAML = os.path.join(LAUNCHFILES, "params.yaml")
OVERRIDE_YAML = os.path.join(LAUNCHFILES, "params_override.yaml")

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


@launch_this
def main():
    """Starts probe nodes with various node options. Probes are identified by PROBE_ID."""
    bl = BetterLaunch()

    def probe(probe_id, name, env=None, **kwargs):
        env = {"PROBE_ID": probe_id} | (env or {})
        bl.node("", PROBE, name, env=env, ros_waittime=None, **kwargs)

    probe("plain", "plain")
    # A string is loaded with load_params, qualified by the node's full name
    probe("str_params", "loaded", params=PARAMS_YAML)
    # Later files override earlier ones
    probe("files", "from_file", param_files=[PARAMS_YAML, OVERRIDE_YAML])
    probe("args", "args", cmd_args=["--custom", "value"])
    probe("prefix", "prefixed", prefix_args=["env", "PROBE_FROM_PREFIX=1"])
    probe("raw", "raw", raw=True, cmd_args=["--ros-args", "-r", "__node:=raw_custom"])
    probe("debug", "debugged", log_level=logging.DEBUG)

    isolated_env = {k: os.environ[k] for k in ESSENTIAL_ENV if k in os.environ}
    probe("isolated", "isolated", env=isolated_env, isolate_env=True)

    with bl.group("q"):
        # The probe's own node name is "probe"
        probe(
            "qualified",
            "qualified",
            remap_qualifier="probe",
            qualify_all_remaps=True,
            remaps={"chatter": "/qualified_chatter"},
        )
        # Qualified remaps for another node don't apply, unqualified remaps still do
        probe(
            "misqualified",
            "misqualified",
            remap_qualifier="nobody",
            remaps={"chatter": "/unqualified_chatter"},
        )

    report(event="done", count=10)
