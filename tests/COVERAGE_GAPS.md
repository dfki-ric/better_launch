# Coverage gaps

Tests run on Linux with ROS2 Jazzy and `rmw_fastrtps_cpp`.

## What the suite proves
- Nodes are running and discoverable when `node()` returns, and are started in order.
- SIGINT and SIGTERM stop nodes gracefully in reverse order, also when they are spread across groups. Like ROS2 launch, nodes are always stopped with SIGINT, also by `shutdown()` (e.g. when quitting the TUI). Tracebacks of nodes interrupted by a shutdown are condensed unless `quiet_shutdown` is disabled. Neither they, a SIGKILL of the launcher, nor exceptions in the launch function leave processes behind.
- Unresponsive nodes are force killed after `--bl-force-kill-delay`. `Node.shutdown()` with its default timeout of 0 lets the node stop gracefully.
- The launcher exits with its last node, or stays up with `keep_alive`. Node exits are logged, nodes are respawned (also when they are the last node), and `on_exit` is called once all respawns are used up. Deliberately stopped nodes and nodes stopped during shutdown are not respawned.
- Nodes outlive the thread that started them (e.g. `run_later` callbacks).
- Nodes receive names, namespaces (including nested and absolute groups), remaps, env (merged or isolated), `use_sim_time`, param files (later files override earlier ones), params given as a file path, `load_params` results, qualified params, `cmd_args`, `prefix_args`, raw command lines, log levels and qualified remaps as declared. Python types survive the trip, including strings that look like numbers or bools.
- `find` resolves packages, files, executables, subdirs and the launchfile's own package through the ament index.
- Nodes and groups can be queried (`query_node(s)`, `does_node_exist`, `all_ros2_node_names`, `get_groups`, `find_group_for_namespace`), and unique names are unique.
- Launch args are typed, defaulted, required and validated from the function signature, and `--help` is generated from it and the docstring. They work identically through `python3 file.py`, `bl` and `ros2 launch`.
- Settings resolve with priority CLI > env > launchfile, end to end.
- better_launch can include python and TOML better_launch files (declared args passed, includer's settings and groups apply, executed before `include()` returns) and plain ROS2 files. It can also be included by ROS2 files.
- TOML launchfiles work with launch args (including required ones), substitutions (`${key}`, `${env: }`, `${eval: }`, nesting), `if`/`unless` and context children (as subtables or arrays of tables).
- Lifecycle nodes reach `active` by default or the requested stage. Components are loaded into new and reused containers.
- All output reaches better_launch: python loggers of launchfiles and libraries, and attributed to its node: ROS logs, prints, non-ROS processes (tracebacks stay together), nodes with their own log format or an isolated env, and nodes from included ROS2 launchfiles (their output goes where ROS2 launch wanted it, ends up in better_launch's log files, and is not lost on shutdown). Components are told apart from their container. Output sinks are exact: by default output goes to the screen and the common log file, `log` only to the log file, `own_log` only to the node's own file, `none` nowhere. Screen and file log levels apply to the severity of ROS log messages, output of unknown severity is never filtered, `print_limit` only affects the screen, log files contain no color codes, and `colormode none` produces none on screen either.
- The TOML parser keeps comments as docstrings and supports bare types for required args on top of `tomllib`, without changing the parsed values.

## Known defects (strict xfails)

None at the moment. When a test for documented behaviour fails because of a defect that is not fixed right away, mark it `xfail(strict=True)` with the root cause as reason and list it here:

| Area | Defect | Tests |
|---|---|---|

## Risks found but not tested
- **Default wait times are too short for DDS discovery.** fastrtps discovery took up to 3.6s on the test machine, but `ros_waittime` defaults to 3.0s. `lifecycle_waittime` defaults to 0.01s, so lifecycle nodes may silently not be transitioned. The tests pass explicit larger values; with defaults "interact right after starting" is unreliable.
- **Service calls have no timeout.** `call_service` only applies its timeout to waiting for the service; `srv.call(req)` blocks forever if a response is lost. Component loading and lifecycle transitions use this path. Not observed in the test runs.
- **Included python launchfiles run with `launcher.py`'s globals**, so their `__file__` is wrong. From code reading; the test launchfiles avoid `__file__` for this reason.
- **Wrapping a foreign container once raised a `TypeError`** in `compose()` while duplicate node names existed. Not reproduced since.
- **Undeclared launch configurations reach the launch function.** `generate_launch_description` passes all launch configurations to it, including ones it didn't declare, so a parent ROS2 launchfile with additional configurations would raise a `TypeError` unless the function takes `**kwargs`. From code reading.
- **`load_params` has global side effects and inconsistent docs.** It adds a yaml resolver to the global `yaml.SafeLoader` on every call. Its docstring both says it raises and that it returns `{}` for unmatched qualifiers (it returns `{}`). A stripped qualifier matching several sections merges them, so later sections win for params of the same name.
- **ROS2 launch may still create its own log directory** if launch actions are created by user code before handing them to `bl.ros2_actions()`, which also repoints `latest`. better_launch only redirects ROS2 launch's logs before creating launch actions itself.
- **Tracebacks of nodes started by ROS2 launch are split into one record per line**, since ROS2 launch forwards each line separately. They are not condensed by `quiet_shutdown` either.
- **The TOML docs show the wrong substitution syntax.** `docs/howto/toml.md` documents `${env X}`, but the code requires `${env: X}`, as the examples use.
- **`find_process_for_node` builds regexes from unescaped names.**

## Not covered
- **TUI**: needs a terminal; nothing is tested.
- **Platforms**: only Linux. Windows process groups, job objects and `CTRL_BREAK_EVENT` handling are untested, as are macOS, Humble and any RMW other than fastrtps (including zenoh).
- **ROS helpers on `BetterLaunch`**: publishers, subscribers, services, actions, `wait_for_topic`/`wait_for_service`, `qos_profile`, live params, the `${param: }` substitution and node introspection (`get_published_services` etc.).
- **`convenience` and `gazebo` modules.**
- **Foreign node management** (`manage_foreign_nodes`, `get_foreign_nodes`, `query_nodes` with foreign nodes).
- **`bl` package and launchfile selection**, and shell completion.
- **Node options**: `process()`/`exec()`, `use_shell`, niceness, `hidden`/`anonymous` combined with groups.
- **Logging details**: colormodes other than `none`, custom log formats as rendered, the TUI's log filter.
- **Shutdown details**: lifecycle FINALIZED transition, component unloading order, shutdown callbacks.
- **Composition variants**: multithreaded and isolated containers, component remaps and params, intra-process comms.
- **Include variants**: `pass_launch_func_args=False`, nested includes, includes of TOML from TOML.
- **Smaller features**: `--use-sim-time` CLI switch, `short_unique_names`, `run_later`, `sleep`, `ros2_launch_service` options, `bin/launch_graph.py`.
