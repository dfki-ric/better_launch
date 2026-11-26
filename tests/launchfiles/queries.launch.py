import os
import sys

sys.path.insert(0, os.environ["BL_TEST_LAUNCHFILES"])
from report import report, PROBE  # noqa: E402

from better_launch import BetterLaunch, launch_this  # noqa: E402


@launch_this
def main():
    """Nodes interleaved across groups, then reports what the query functions return."""
    bl = BetterLaunch()

    # DDS discovery can take several seconds, so don't rely on the default waittime
    bl.node("", PROBE, "first", ros_waittime=15.0)
    with bl.group("g"):
        bl.node("", PROBE, "second", ros_waittime=15.0)
        with bl.group("inner"):
            bl.node("", PROBE, "idle", autostart_process=False)
    bl.node("", PROBE, "third", ros_waittime=15.0)

    def names(nodes):
        return [n.fullname for n in nodes]

    def group_ns(group):
        return group.assemble_namespace() if group else None

    report(
        event="queries",
        get_nodes=names(bl.get_nodes()),
        query_by_name=bl.query_node("second").fullname,
        query_by_pattern=bl.query_node("/g/*").fullname,
        query_missing=bl.query_node("missing"),
        query_nodes_deep=names(bl.query_nodes("/g/**")),
        exists=bl.does_node_exist("second"),
        exists_in_ns=bl.does_node_exist("second", "/g"),
        exists_in_wrong_ns=bl.does_node_exist("second", "/other"),
        exists_not_started=bl.does_node_exist("idle"),
        ros2_names=bl.all_ros2_node_names(),
        groups=[group_ns(g) for g in bl.get_groups()],
        group_relative=group_ns(bl.find_group_for_namespace("g/inner")),
        group_absolute=group_ns(bl.find_group_for_namespace("/g/inner")),
        group_missing=group_ns(bl.find_group_for_namespace("/nope")),
        group_created=group_ns(bl.find_group_for_namespace("/new/branch", create=True)),
        unique_names=[bl.get_unique_name("x") for _ in range(5)],
        groups_after_create=sorted(group_ns(g) for g in bl.get_groups()),
    )
