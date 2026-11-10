cmake_minimum_required(VERSION 3.5)
project(better_launch)

find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)

# Run via `colcon test --packages-select better_launch`. 
# Examine results with `colcon test-result --all`
if(BUILD_TESTING)
  find_package(ament_cmake_pytest REQUIRED)

  # Fast tests of pure logic
  ament_add_pytest_test(unit_tests tests/unit
    APPEND_ENV PYTHONPATH=${CMAKE_CURRENT_BINARY_DIR}
    TIMEOUT 120
    WORKING_DIRECTORY ${CMAKE_SOURCE_DIR}
  )

  # Real launches in subprocesses, isolated from other ROS2 systems (see tests/README.md)
  ament_add_pytest_test(integration_tests tests/integration
    APPEND_ENV PYTHONPATH=${CMAKE_CURRENT_BINARY_DIR}
    TIMEOUT 900
    WORKING_DIRECTORY ${CMAKE_SOURCE_DIR}
  )
endif()

install(DIRECTORY examples
        DESTINATION share/${PROJECT_NAME})

# Install the bl script that should be used instead of "ros2 launch/run"
install(PROGRAMS bin/bl DESTINATION bin)

# Shell completion for the bl script
ament_environment_hooks("${CMAKE_CURRENT_SOURCE_DIR}/hooks/bl_shell_completion.bash")
ament_environment_hooks("${CMAKE_CURRENT_SOURCE_DIR}/hooks/bl_shell_completion.zsh")
ament_environment_hooks("${CMAKE_CURRENT_SOURCE_DIR}/hooks/bl_shell_completion.fish")

ament_python_install_package(${PROJECT_NAME})
ament_package()
