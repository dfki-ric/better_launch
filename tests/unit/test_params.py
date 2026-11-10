"""Parameters: conversion of python values for ROS2, flattening and qualifier matching of node
params, and loading params from yaml files."""

import logging
from types import SimpleNamespace

import pytest

from better_launch.launcher import BetterLaunch
from better_launch.elements.abstract_node import AbstractNode


def flat_params(params: dict, namespace: str = "/", name: str = "talker", **kwargs):
    node = AbstractNode("pkg", "exe", name, namespace, params=params)
    return node._flat_params(**kwargs)


@pytest.mark.parametrize(
    "value, expected",
    [
        (True, "true"),
        (False, "false"),
        (5, "5"),
        (2.5, "2.5"),
        (float("nan"), ".NaN"),
        (float("inf"), ".inf"),
        (float("-inf"), "-.inf"),
        ("text", "text"),
        (None, ""),
        ([1, "a"], '[1, "a"]'),
        ({"a": [1]}, '{"a": [1]}'),
    ],
)
def test_values_for_ros2_launch_args(value, expected):
    assert BetterLaunch._value_to_yaml(None, value) == expected


def test_values_for_ros2_launch_args_rejects_unserializable():
    with pytest.raises(ValueError):
        BetterLaunch._value_to_yaml(None, [object()])


def test_nested_params_are_flattened():
    assert flat_params({"a": {"b": {"c": 1}}, "d": [1, 2]}) == {"a.b.c": 1, "d": [1, 2]}


def test_lists_of_dicts_are_rejected():
    with pytest.raises(ValueError):
        flat_params({"a": [{"b": 1}]})


def test_qualified_params_keep_node_qualifiers_for_root_nodes():
    params = flat_params(
        {
            "talker": {"ros__parameters": {"rate": 1}},
            "other": {"ros__parameters": {"rate": 2}},
        }
    )
    # ROS2 itself matches the node name qualifier
    assert params == {"talker:rate": 1, "other:rate": 2}


def test_namespace_qualifiers_are_matched():
    params = flat_params(
        {
            "/robot/talker": {"ros__parameters": {"a": 1}},
            "/other/talker": {"ros__parameters": {"b": 2}},
            "/robot/*": {"ros__parameters": {"c": 3}},
            "/**": {"ros__parameters": {"d": 4}},
        },
        namespace="/robot",
        # Node.start drops qualifiers for namespaced nodes
        drop_qualifiers=True,
    )
    assert params == {"a": 1, "c": 3, "d": 4}


@pytest.mark.xfail(
    strict=True,
    reason="when qualifiers are dropped (always for namespaced nodes) the node name is not "
    "matched, so params meant for other nodes leak in",
)
def test_dropped_qualifiers_still_match_node_names():
    params = flat_params(
        {
            "talker": {"ros__parameters": {"rate": 1}},
            "other": {"ros__parameters": {"rate": 2}},
        },
        namespace="/robot",
        drop_qualifiers=True,
    )
    assert params == {"rate": 1}


@pytest.fixture
def load_params(tmp_path):
    """Calls BetterLaunch.load_params on yaml content without a BetterLaunch instance."""
    fake_bl = SimpleNamespace(find=lambda pkg, f, sub: f, logger=logging.getLogger())

    def load(content: str, **kwargs):
        path = tmp_path / "params.yaml"
        path.write_text(content)
        return BetterLaunch.load_params(fake_bl, None, str(path), **kwargs)

    return load


NODE_PARAMS = """
robot:
  talker:
    ros__parameters:
      rate: 10
  listener:
    ros__parameters:
      rate: 20
"""


def test_load_plain_params(load_params):
    assert load_params("rate: 5\nnested:\n  value: true\n") == {
        "rate": 5,
        "nested": {"value": True},
    }


@pytest.mark.parametrize("value", ["1e3", "1.5e2", "-2E-3", "1_000.5"])
def test_load_params_parses_scientific_notation_as_float(load_params, value):
    res = load_params(f"x: {value}")["x"]
    assert isinstance(res, float)
    assert res == float(value.replace("_", ""))


def test_load_node_params_without_qualifier(load_params):
    assert load_params(NODE_PARAMS) == {
        "robot/talker/ros__parameters": {"rate": 10},
        "robot/listener/ros__parameters": {"rate": 20},
    }


def test_load_params_qualifier_selects_sections(load_params):
    assert load_params(NODE_PARAMS, qualifier="robot/talker") == {
        "ros__parameters": {"rate": 10}
    }
    assert load_params(
        NODE_PARAMS, qualifier="robot/talker", strip_qualifiers=False
    ) == {"robot/talker/ros__parameters": {"rate": 10}}
    assert load_params(NODE_PARAMS, qualifier="robot/*", strip_qualifiers=False) == {
        "robot/talker/ros__parameters": {"rate": 10},
        "robot/listener/ros__parameters": {"rate": 20},
    }


@pytest.mark.xfail(strict=True, reason="a leading '**' does not match any tokens")
def test_load_params_double_star_matches_any_prefix(load_params):
    assert load_params(
        NODE_PARAMS, qualifier="**/listener", strip_qualifiers=False
    ) == {"robot/listener/ros__parameters": {"rate": 20}}


@pytest.mark.xfail(
    strict=True,
    reason="stripping the qualifier from plain params leaves an empty key instead of the "
    "inner dict",
)
def test_load_params_strips_qualifier_from_plain_params(load_params):
    assert load_params("nested:\n  value: 1\n", qualifier="nested") == {"value": 1}
