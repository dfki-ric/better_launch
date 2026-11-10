# Overview
This is better_launch, a ROS2 package that completely replaces the standard launch system. Its main goals are to make writing launch file execution deterministic, simple, and intuitive. It also introduces many (convenience) features that don't exist in the ROS2 launch system.

The main API is comprised from two modules: 
- [`launch_this`](better_launch/wrapper.py) is a function decorator that will setup the better_launch machinery and run the decorated function through it.
- the [`BetterLaunch` class](better_launch/launcher.py) is a singleton that can be used inside a launchfile to interact with better_launch and ROS2, e.g. to start new nodes, call services, or change lifecycle states.

Most of the process handling, as well as specialized handlers for different node types and functionalities are implemented in the [`elements` subpackage](better_launch/elements/), with some more general functionality inside [`utils`](better_launch/utils/).

better_launch also comes with a mostly self-contained [TUI](better_launch/tui/better_tui.py) and introduces a [TOML-based launchfile format](better_launch/toml/toml_parser.py).

Launchfiles written for better_launch automatically expose a `generate_launch_description` function to allow running them using the standard ROS2 launch system. They can also include and be included from standard ROS2 launchfiles. To avoid stacking multiple launch systems on top of each other, the [`bl` launch script](bin/bl) is the preferred way of running launchfiles when better_launch is installed.

# Style
- Maintain existing code and documentation style conventions
- Use `ruff` for formatting code
- Any new features must be covered by at least one python and one toml [example launch file](examples/)
- Changes to [docs/](docs/) should be sparse, meaningful, and must be reviewed by me before committing

# Conventions
- The minimum supported ROS2 version is Jazzy, support for Humble is desirable but no longer mandatory
- Avoid em-dashes, unicode arrows and similar non-standard characters
- Add short comments where code addresses specific pitfalls
- Never add comments describing how some previous iteration of the code had failed
- Inner functions are preferrable for e.g. callback wrappers that are only needed by a single function

# Build & Test
- Running tests requires a ROS2 installation in the current environment
- The ROS2 workspace is usually symlinked, so while changes to existing files are immediately live, adding or deleting files will require a rebuild of the package in question
- If there is a `build.sh` or `ws-build.sh` script it should be used, otherwise use `colcon build --packages-select <package>` from the workspace root
- Run tests via `colcon test --packages-select better_launch`
- Examine test results with `colcon test-result --all`

# Important
- better_launch must remain cross-platform compatible
