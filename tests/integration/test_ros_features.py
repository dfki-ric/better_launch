"""Lifecycle nodes are brought into their target stage, components are loaded into composers, and
node output is routed as requested. Verified from outside the launch process."""

import re
import signal
from pathlib import Path

import pytest

from harness import PYTHON, Launch, launchfile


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


def test_node_output_is_routed(launch):
    lp = launch(PYTHON, launchfile("logging.launch.py"))
    assert lp.wait() == 0

    lines = lp.output.splitlines()
    token_line = next(
        i for i, line in enumerate(lines) if "probe says TOKEN_SCREEN" in line
    )
    # The message is attributed to its node
    assert any(
        "/loud" in line for line in lines[max(0, token_line - 2) : token_line + 1]
    )


def test_output_sinks_are_exact(launch):
    lp = launch(PYTHON, launchfile("logging.launch.py"))
    assert lp.wait() == 0

    # The launcher tells us where its logs are on exit
    log_dir = re.search(r"log files were saved at (\S+)", lp.output).group(1)
    common_log = (Path(log_dir) / "launch.log").read_text()

    # Default: screen and the common log file
    assert "probe says TOKEN_SCREEN" in lp.output
    assert "probe says TOKEN_SCREEN" in common_log
    # "log": only the common log file
    assert "probe says TOKEN_LOG" not in lp.output
    assert "probe says TOKEN_LOG" in common_log
    # "none": nowhere
    assert "probe says TOKEN_NONE" not in lp.output + common_log
