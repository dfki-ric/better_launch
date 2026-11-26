import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report, PROBE, LAUNCHFILES  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


PARAMS_YAML = os.path.join(LAUNCHFILES, "params.yaml")


@launch_this
def main():
    """Starts probe nodes with various configurations. Nodes are not awaited."""
    bl = BetterLaunch()

    def probe(name, **kwargs):
        return bl.node("", PROBE, name, ros_waittime=None, **kwargs)

    probe(
        "typed",
        params={
            "int": 1,
            "float": 2.5,
            "whole_float": 3.0,
            "str": "text",
            "str_with_spaces": "hello world: yes",
            "numeric_str": "5",
            "bool_str": "true",
            "bool": True,
            "int_list": [1, 2],
            "float_list": [1.5, 2.5],
            "str_list": ["a", "b"],
            "nested": {"a": {"b": 1}},
        },
        remaps={"chatter": "/remapped"},
        env={"PROBE_CUSTOM": "custom"},
    )

    with bl.group("outer"):
        probe("grouped", remaps={"chatter": "talk"})
        with bl.group("inner/deep"):
            probe("deep")
        with bl.group("/absolute"):
            probe("rooted")
        probe("back_in_outer")
        probe(
            "ns_qualified",
            params={
                "/outer/ns_qualified": {"ros__parameters": {"p": 1}},
                "/other/ns_qualified": {"ros__parameters": {"p": 2}},
                "**": {"ros__parameters": {"everyone": True}},
            },
        )

    with bl.group("sim", use_sim_time=True):
        probe("simulated")

    probe(
        "qualified",
        params={
            "qualified": {"ros__parameters": {"mine": 1}},
            "someone_else": {"ros__parameters": {"theirs": 2}},
        },
    )
    probe("from_file", param_files=PARAMS_YAML)
    probe("loaded", params=bl.load_params(None, PARAMS_YAML, qualifier="loaded"))
    probe("hidden", hidden=True)
    probe("anon", anonymous=True)

    report(event="done", count=12)
