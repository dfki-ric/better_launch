"""Nodes and groups can be queried from a launchfile, and nodes are shut down in the reverse
order of creation even when they are spread across groups."""

import signal

import pytest

from harness import PYTHON, Launch, launchfile


@pytest.fixture(scope="module")
def queries(tmp_path_factory) -> Launch:
    lp = Launch([PYTHON, launchfile("queries.launch.py")], tmp_path_factory.mktemp("q"))
    try:
        lp.wait_for_event(timeout=60, event="queries")
        lp.signal(signal.SIGINT)
        lp.wait()
        lp.wait_for_no_processes()
        yield lp
    finally:
        lp.kill_all()


@pytest.fixture(scope="module")
def results(queries) -> dict:
    return queries.events(event="queries")[0]


# Root cause of the two failures below
GROUPED_ORDER_BUG = (
    "get_nodes collects nodes group by group instead of in order of creation, which shutdown "
    "relies on"
)


@pytest.mark.xfail(strict=True, reason=GROUPED_ORDER_BUG)
def test_get_nodes_returns_nodes_in_order_of_creation(results):
    assert results["get_nodes"] == ["/first", "/g/second", "/g/inner/idle", "/third"]


@pytest.mark.xfail(strict=True, reason=GROUPED_ORDER_BUG)
def test_nodes_are_shut_down_in_reverse_order_across_groups(queries):
    stopped = [e["fullname"] for e in queries.events(event="stopped")]
    assert stopped == ["/third", "/g/second", "/first"]


def test_query_node(results):
    assert results["query_by_name"] == "/g/second"
    assert results["query_by_pattern"] == "/g/second"
    assert results["query_missing"] is None
    assert results["query_nodes_deep"] == ["/g/second", "/g/inner/idle"]


def test_does_node_exist(results):
    assert results["exists"] is True
    assert results["exists_in_ns"] is True
    assert results["exists_in_wrong_ns"] is False
    # Not started, so ROS2 doesn't know it
    assert results["exists_not_started"] is False


def test_all_ros2_node_names(results):
    assert {"/first", "/g/second", "/third"} <= set(results["ros2_names"])


def test_groups(results):
    assert sorted(results["groups"]) == ["/", "/g", "/g/inner"]
    assert results["group_relative"] == "/g/inner"
    assert results["group_missing"] is None


@pytest.mark.xfail(
    strict=True,
    reason="a leading '/' yields an empty first segment, so absolute namespaces are not found "
    "(and create=True adds a group with an empty namespace)",
)
def test_find_group_for_absolute_namespace(results):
    assert results["group_absolute"] == "/g/inner"
    assert results["group_created"] == "/new/branch"


def test_unique_names(results):
    names = results["unique_names"]
    assert len(set(names)) == len(names)
    assert all(n.startswith("x_") for n in names)
