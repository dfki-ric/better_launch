"""A plain ROS2 launchfile."""

import os

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    return LaunchDescription(
        [
            DeclareLaunchArgument("greeting", default_value="default"),
            Node(
                executable=os.path.join(
                    os.environ["BL_TEST_LAUNCHFILES"], "probe_node.py"
                ),
                name="ros2_probe",
                namespace="ros2ns",
                parameters=[{"greeting": LaunchConfiguration("greeting")}],
                additional_env={
                    "PROBE_PRINT": "TOKEN_ROS2_PRINT",
                    "PROBE_LOG": "TOKEN_ROS2_LOG",
                    "PROBE_SAY_BYE": "TOKEN_ROS2_BYE",
                },
            ),
        ]
    )
