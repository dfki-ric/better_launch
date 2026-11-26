#!/usr/bin/env python3
"""A ROS2 node that reports what it received from its launcher and when it stops.

Reports are appended as JSON lines to the file in $BL_TEST_REPORT. Behaviour is controlled
through env vars so that the launcher's env handling is exercised as well:

- PROBE_EXIT_AFTER: exit by itself after this many seconds
- PROBE_IGNORE_SIGNALS: if set, ignore SIGINT and SIGTERM (requires a force kill)
- PROBE_PRINT: print "probe says <value>" to stdout once up
- PROBE_LOG: log "probe logs <value> info" and "... warn" through the ROS2 logger once up
- PROBE_SAY_BYE: print "probe says bye <value>" to stdout when stopped by a signal
"""

import os
import sys
import json
import time
import signal

import rclpy
from rclpy.node import Node
from rclpy.signals import SignalHandlerOptions
from std_msgs.msg import String


def report(**facts) -> None:
    facts.setdefault("pid", os.getpid())
    facts.setdefault("time", time.monotonic())
    # A single small write with O_APPEND is atomic, so concurrent reporters won't interleave
    with open(os.environ["BL_TEST_REPORT"], "a") as f:
        f.write(json.dumps(facts) + "\n")


def main() -> None:
    stop_signal = None

    def on_signal(signum, frame):
        nonlocal stop_signal
        stop_signal = signal.Signals(signum).name

    if os.environ.get("PROBE_IGNORE_SIGNALS"):
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    else:
        signal.signal(signal.SIGINT, on_signal)
        signal.signal(signal.SIGTERM, on_signal)

    # rclpy must not install its own handlers, otherwise ours would be replaced
    rclpy.init(args=sys.argv, signal_handler_options=SignalHandlerOptions.NO)
    node = Node(
        "probe",
        allow_undeclared_parameters=True,
        automatically_declare_parameters_from_overrides=True,
    )
    pub = node.create_publisher(String, "chatter", 10)

    report(
        event="up",
        name=node.get_name(),
        namespace=node.get_namespace(),
        fullname=node.get_fully_qualified_name(),
        topic=pub.topic_name,
        params={name: p.value for name, p in node._parameters.items()},
        env={k: v for k, v in os.environ.items() if k.startswith("PROBE_")},
        argv=sys.argv[1:],
        log_level=node.get_logger().get_effective_level(),
    )

    if os.environ.get("PROBE_PRINT"):
        print(f"probe says {os.environ['PROBE_PRINT']}", flush=True)

    if os.environ.get("PROBE_LOG"):
        node.get_logger().info(f"probe logs {os.environ['PROBE_LOG']} info")
        node.get_logger().warning(f"probe logs {os.environ['PROBE_LOG']} warn")

    exit_after = float(os.environ.get("PROBE_EXIT_AFTER", "inf"))
    start = time.monotonic()

    while stop_signal is None and time.monotonic() - start < exit_after:
        rclpy.spin_once(node, timeout_sec=0.05)

    if stop_signal and os.environ.get("PROBE_SAY_BYE"):
        print(f"probe says bye {os.environ['PROBE_SAY_BYE']}", flush=True)

    report(
        event="stopped" if stop_signal else "exited",
        signal=stop_signal,
        fullname=node.get_fully_qualified_name(),
    )

    node.destroy_node()
    rclpy.try_shutdown()


if __name__ == "__main__":
    main()
