"""Nodes receive their names, namespaces, remaps and parameters as declared, with natural python
types surviving the trip through the command line."""

import signal
import logging

import pytest

from harness import PYTHON, Launch, launchfile, wait_until


@pytest.fixture(scope="module")
def nodes(tmp_path_factory) -> dict[str, dict]:
    """Run the node_config launchfile once and return the probes' "up" reports by full name."""
    lp = Launch(
        [PYTHON, launchfile("node_config.launch.py")], tmp_path_factory.mktemp("cfg")
    )
    try:
        done = lp.wait_for_event(event="done")
        wait_until(
            lambda: len(lp.events(event="up")) == done["count"],
            30,
            lambda: f"all probes to come up\n{lp.describe()}",
        )
        lp.signal(signal.SIGINT)
        lp.wait()
        lp.wait_for_no_processes()
        return {e["fullname"]: e for e in lp.events(event="up")}
    finally:
        lp.kill_all()


def test_params_keep_their_python_types(nodes):
    params = nodes["/typed"]["params"]
    expected = {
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
        "nested.a.b": 1,
    }
    for key, value in expected.items():
        assert params[key] == value, key
        assert type(params[key]) is type(value), key


def test_remaps_and_env(nodes):
    assert nodes["/typed"]["topic"] == "/remapped"
    assert nodes["/outer/grouped"]["topic"] == "/outer/talk"
    assert nodes["/typed"]["env"]["PROBE_CUSTOM"] == "custom"


@pytest.mark.parametrize(
    "fullname",
    [
        "/outer/grouped",
        "/outer/inner/deep/deep",
        "/absolute/rooted",
        "/outer/back_in_outer",
        "/sim/simulated",
    ],
)
def test_groups_define_namespaces(nodes, fullname):
    assert fullname in nodes


def test_use_sim_time_is_inherited_from_group(nodes):
    assert nodes["/sim/simulated"]["params"]["use_sim_time"] is True
    assert nodes["/typed"]["params"]["use_sim_time"] is False


def test_qualified_params_only_reach_matching_nodes(nodes):
    params = nodes["/qualified"]["params"]
    assert params["mine"] == 1
    assert "theirs" not in params

    params = nodes["/outer/ns_qualified"]["params"]
    assert params["p"] == 1
    assert params["everyone"] is True


def test_param_files_are_passed_to_the_node(nodes):
    assert nodes["/from_file"]["params"]["file_param"] == 42
    assert "not_mine" not in nodes["/from_file"]["params"]


def test_load_params_selects_and_parses_a_section(nodes):
    params = nodes["/loaded"]["params"]
    assert params["loaded_param"] == "yes"
    assert params["sci"] == 1000.0 and isinstance(params["sci"], float)
    assert params["nested.deeper"] is True
    assert "not_mine" not in params


def test_hidden_and_anonymous_names(nodes):
    assert "/_hidden" in nodes
    anon = [n for n in nodes if n.startswith("/anon_")]
    assert len(anon) == 1, sorted(nodes)


@pytest.fixture(scope="module")
def options(tmp_path_factory) -> dict[str, dict]:
    """Run the node_options launchfile once and return the probes' "up" reports by PROBE_ID."""
    lp = Launch(
        [PYTHON, launchfile("node_options.launch.py")],
        tmp_path_factory.mktemp("options"),
        # Must not reach the probe started with isolate_env
        env={"PROBE_HOST_ONLY": "1"},
    )
    try:
        done = lp.wait_for_event(event="done")
        wait_until(
            lambda: len(lp.events(event="up")) == done["count"],
            30,
            lambda: f"all probes to come up\n{lp.describe()}",
        )
        lp.signal(signal.SIGINT)
        lp.wait()
        lp.wait_for_no_processes()
        return {e["env"]["PROBE_ID"]: e for e in lp.events(event="up")}
    finally:
        lp.kill_all()


def test_string_params_are_loaded_for_the_node(options):
    params = options["str_params"]["params"]
    assert params["loaded_param"] == "yes"
    assert params["nested.deeper"] is True
    assert "not_mine" not in params


def test_later_param_files_override_earlier_ones(options):
    params = options["files"]["params"]
    assert params["file_param"] == 43
    assert params["override_only"] is True


def test_cmd_and_prefix_args(options):
    argv = options["args"]["argv"]
    assert argv[:2] == ["--custom", "value"]
    assert argv.index("--ros-args") == 2

    assert options["prefix"]["env"]["PROBE_FROM_PREFIX"] == "1"
    assert options["prefix"]["fullname"] == "/prefixed"


def test_raw_nodes_only_get_their_cmd_args(options):
    raw = options["raw"]
    assert raw["argv"] == ["--ros-args", "-r", "__node:=raw_custom"]
    assert raw["fullname"] == "/raw_custom"


def test_log_level(options):
    assert options["debug"]["log_level"] == logging.DEBUG
    assert options["plain"]["log_level"] == logging.INFO


def test_isolated_env(options):
    assert options["plain"]["env"]["PROBE_HOST_ONLY"] == "1"
    assert "PROBE_HOST_ONLY" not in options["isolated"]["env"]
    assert options["isolated"]["env"]["PROBE_ID"] == "isolated"


@pytest.mark.xfail(
    strict=True,
    reason="rcl matches qualified remaps against the node's remapped name, so qualifying __ns "
    "and other remaps with the original name has no effect once __node is remapped",
)
def test_remap_qualifiers(options):
    qualified = options["qualified"]
    assert qualified["fullname"] == "/q/qualified"
    assert qualified["topic"] == "/qualified_chatter"

    # Name and namespace remaps target a node named "nobody", the topic remap is unqualified
    misqualified = options["misqualified"]
    assert misqualified["fullname"] == "/probe"
    assert misqualified["topic"] == "/unqualified_chatter"
