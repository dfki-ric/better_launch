"""Shared test configuration.

Every test run is isolated from any ROS2 system on this machine or network: we force the default
DDS middleware, restrict discovery to localhost, and pick a random domain id. This must happen
before rclpy is imported anywhere.
"""

import os
import sys
import random

# Use rmw_fastrtps_cpp regardless of the user's setup, as e.g. rmw_zenoh_cpp would require a
# router and might connect to other machines
os.environ["RMW_IMPLEMENTATION"] = "rmw_fastrtps_cpp"
os.environ["ROS_AUTOMATIC_DISCOVERY_RANGE"] = "LOCALHOST"
os.environ["ROS_DOMAIN_ID"] = os.environ.get(
    "BL_TEST_DOMAIN_ID", str(random.randint(30, 99))
)
for key in list(os.environ):
    if key.startswith("ZENOH_") or key.startswith("BL_"):
        del os.environ[key]

# Make the harness importable from the test subdirectories
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

from harness import Launch, RosObserver  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def ros_log_dir(tmp_path_factory):
    os.environ["ROS_LOG_DIR"] = str(tmp_path_factory.mktemp("roslog"))


@pytest.fixture
def launch(tmp_path):
    """Factory for starting launch processes. Anything still alive is killed on teardown."""
    started: list[Launch] = []

    def start(*cmd: str, env: dict[str, str] = None) -> Launch:
        lp = Launch(list(cmd), tmp_path, env)
        started.append(lp)
        return lp

    yield start

    for lp in started:
        lp.kill_all()


@pytest.fixture(scope="session")
def ros():
    """An rclpy node for observing the ROS2 graph from outside the launch processes."""
    observer = RosObserver()
    yield observer
    observer.close()
