"""Lifecycle nodes are brought into their target stage and components are loaded into composers.
Verified from outside the launch process."""

import re
import signal

import pytest

from harness import PYTHON, Launch, launchfile, wait_until


@pytest.fixture(scope="module")
def features(tmp_path_factory, ros):
    """A single launch shared by this module's tests, since its node names must be unique."""
    lp = Launch(
        [PYTHON, launchfile("ros_features.launch.py")], tmp_path_factory.mktemp("ros")
    )
    try:
        lp.wait_for_event(timeout=60, event="done")
        yield lp
    finally:
        lp.kill_all()


def test_lifecycle_node_reaches_active_by_default(features, ros):
    assert ros.lifecycle_state("/lc_default") == "active"


def test_lifecycle_node_reaches_requested_stage(features, ros):
    assert ros.lifecycle_state("/lc_configured") == "inactive"


@pytest.mark.parametrize(
    "fullname", ["/comp/container", "/comp/talker", "/comp/listener"]
)
def test_components_are_loaded(features, ros, fullname):
    ros.wait_for_node(fullname)


def test_component_output_is_attributed_to_the_component(features):
    """Components share their container's process and output."""
    wait_until(
        lambda: "Publishing: 'Hello World" in features.output,
        15,
        lambda: features.describe(),
    )
    lines = re.sub(r"\x1b\[[0-9;]*m", "", features.output).splitlines()
    idx = next(i for i, line in enumerate(lines) if "Publishing: 'Hello World" in line)
    assert "[/comp/talker]" in lines[idx - 1]


# NOTE must remain the last test using the features fixture
def test_shutdown_removes_lifecycle_nodes_and_components(features, ros):
    features.signal(signal.SIGINT)
    features.wait()
    features.wait_for_no_processes()

    for fullname in (
        "/lc_default",
        "/lc_configured",
        "/comp/talker",
        "/comp/container",
    ):
        ros.wait_for_node_gone(fullname)


def test_compose_reuses_existing_container(launch, ros):
    owner = launch(PYTHON, launchfile("foreign_container.launch.py"))
    owner.wait_for_event(timeout=30, event="done")

    user = launch(PYTHON, launchfile("compose_reuse.launch.py"))
    user.wait_for_event(timeout=30, event="done")
    ros.wait_for_node("/shared/reused_talker")
