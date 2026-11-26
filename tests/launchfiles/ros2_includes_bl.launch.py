"""A plain ROS2 launchfile including a better_launch launchfile."""

import os

from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource


def generate_launch_description():
    entry = os.path.join(os.environ["BL_TEST_LAUNCHFILES"], "entry.launch.py")
    return LaunchDescription(
        [
            IncludeLaunchDescription(
                PythonLaunchDescriptionSource(entry),
                launch_arguments={"name": "nested", "count": "3"}.items(),
            )
        ]
    )
