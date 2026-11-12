"""better_launch can include better_launch, TOML and ROS2 launchfiles, and can be included by ROS2
launchfiles. Includes are executed before include() returns."""

import shutil
import signal

import pytest

from harness import PYTHON, launchfile


ROS2 = shutil.which("ros2")


def stop(lp) -> None:
    lp.signal(signal.SIGINT)
    lp.wait()
    lp.wait_for_no_processes()


def test_better_launch_include(launch):
    lp = launch(PYTHON, launchfile("include_main.launch.py"))
    lp.wait_for_event(event="marker", step="after")
    probe = lp.wait_for_event(event="up")
    stop(lp)

    markers = lp.events(event="marker")
    assert [m["step"] for m in markers] == ["before", "child", "after"]

    child = markers[1]
    # Launch args of the includer are passed on, include() kwargs are added
    assert child["args"] == {"shared": "from_main", "extra": 5, "unused": "untouched"}
    # The includer's settings remain in effect
    assert child["print_limit"] == 10
    # Nodes of the included file live in the includer's group
    assert probe["fullname"] == "/inc/child_probe"
    assert lp.events(event="stopped", fullname="/inc/child_probe")


def test_toml_include(launch):
    lp = launch(
        PYTHON,
        launchfile("include_main.launch.py"),
        "--target",
        "include_child.launch.toml",
    )
    lp.wait_for_event(event="marker", step="after")
    probe = lp.wait_for_event(event="up")
    stop(lp)

    assert [m["step"] for m in lp.events(event="marker")] == ["before", "after"]
    assert probe["fullname"] == "/inc/toml_child_probe"
    # Only declared args are passed on, the others keep their defaults
    assert probe["params"]["extra"] == 5
    assert probe["params"]["unused"] == "untouched"


def test_ros2_include(launch):
    lp = launch(PYTHON, launchfile("include_ros2.launch.py"))
    probe = lp.wait_for_event(timeout=30, event="up")
    stop(lp)

    assert probe["fullname"] == "/ros2ns/ros2_probe"
    assert probe["params"]["greeting"] == "hello"
    assert lp.events(event="stopped", fullname="/ros2ns/ros2_probe")


@pytest.mark.skipif(ROS2 is None, reason="ros2 CLI not on PATH")
def test_included_by_ros2(launch):
    # Run the ros2 script with our interpreter, its shebang may point to a different python
    lp = launch(PYTHON, ROS2, "launch", launchfile("ros2_includes_bl.launch.py"))
    probe = lp.wait_for_event(timeout=30, event="up")
    args = lp.events(event="args")[0]["args"]
    stop(lp)

    assert probe["fullname"] == "/nested"
    assert args == {"name": "nested", "count": 3, "flag": False}
    assert lp.events(event="stopped", fullname="/nested")
