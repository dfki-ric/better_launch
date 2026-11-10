# Tests

Run everything with `python3 -m pytest tests` from the package root (a sourced ROS2 environment is required), or via `colcon test --packages-select better_launch`. The full suite takes about 3 minutes; `tests/unit` alone runs in under a second.

## Layout
- `unit/`: pure logic, run in-process: TOML parser, substitutions, launch arg handling, parameters, settings.
- `integration/`: every test runs real launchfiles from `launchfiles/` in a subprocess and observes the result from the outside.
- `harness.py`: the `Launch` process wrapper and the `RosObserver` used by integration tests.
- `conftest.py`: environment isolation and fixtures.

## How integration tests observe launches
Most launchfiles start `launchfiles/probe_node.py`, a ROS2 node that reports what it actually received (name, namespace, remapped topic, parameters, env) and how it stopped (signal, or exit by itself). Launchfiles can report their own facts through `launchfiles/report.py`. Reports are JSON lines in a per-launch file, available as `Launch.events()`.

Every process started by a launch inherits a unique marker in its environment. `Launch.wait_for_no_processes()` uses it to detect orphans even after they have been reparented, and the `launch` fixture uses it to kill leftovers when a test fails.

## Isolation
`conftest.py` forces `rmw_fastrtps_cpp`, localhost-only discovery and a random `ROS_DOMAIN_ID` (override with `BL_TEST_DOMAIN_ID`), and clears `ZENOH_*` and `BL_*` variables. Tests must never reach other ROS2 systems on the machine or network.

## Known defects
Tests for documented behaviour that is currently broken are marked `xfail(strict=True)` with the root cause as reason. Once a defect is fixed the test passes unexpectedly and fails the run, so remove the marker together with the fix. See [COVERAGE_GAPS.md](COVERAGE_GAPS.md) for these defects and for what is not covered.
