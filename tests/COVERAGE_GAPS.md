# Coverage gaps

State of the test suite as of 2026-11-10: 142 passing tests, 25 strict xfails. Tests run on Linux with ROS2 Jazzy and `rmw_fastrtps_cpp`.

## What the suite proves
- Nodes are running and discoverable when `node()` returns, and are started in order.
- SIGINT stops nodes in reverse order. SIGINT, SIGTERM, SIGKILL of the launcher and exceptions in the launch function leave no processes behind.
- Unresponsive nodes are force killed after `--bl-force-kill-delay`.
- The launcher exits with its last node, or stays up with `keep_alive`.
- Nodes receive names, namespaces (including nested and absolute groups), remaps, env, `use_sim_time`, param files, `load_params` results and qualified params as declared. Python types survive the trip, including strings that look like numbers or bools.
- Launch args are typed, defaulted, required and validated from the function signature. They work identically through `python3 file.py`, `bl` and `ros2 launch`.
- Settings resolve with priority CLI > env > launchfile, end to end.
- better_launch can include better_launch files (args passed, includer's settings and groups apply, executed before `include()` returns) and plain ROS2 files. It can also be included by ROS2 files.
- TOML launchfiles work with launch args (including required ones), substitutions (`${key}`, `${env: }`, `${eval: }`, nesting), `if`/`unless` and context children.
- Lifecycle nodes reach `active` by default or the requested stage. Components are loaded into new and reused containers.
- Node output reaches the screen attributed to its node.
- The TOML parser matches `tomllib` for standard TOML.

## Known defects (strict xfails)

| Area | Defect | Tests |
|---|---|---|
| Processes | `Node._watch_process` never sees EOF (`read_stream` does not enqueue `None`), so a process exit is never handled: no respawn, no `on_exit`, no exit log message | `test_process_management.py::test_node_is_respawned`, `::test_on_exit_is_called_once_after_respawns`, `::test_only_node_is_respawned` |
| Processes | `on_exit` is called on every termination, while `process()` documents it is called once after respawns | `::test_on_exit_is_called_once_after_respawns` |
| Processes | `spin()` shuts down as soon as no node is running, which races the respawn of a lone node | `::test_only_node_is_respawned` |
| Processes | SIGTERM shuts down with timeout 0, which SIGKILLs every node immediately; nodes get no graceful shutdown (e.g. `docker stop`, systemd) | `::test_sigterm_lets_nodes_stop_gracefully` |
| Launch args | `--help` crashes for launch functions with a docstring (a parsed `Docstring` object is passed as click help) | `test_entry_points.py::test_help_is_generated_from_signature_and_docstring` |
| Launch args | `**kwargs` becomes a required `--kwargs` option, so such launchfiles cannot run | `::test_extra_kwargs_are_passed_through` |
| Launch args | `bl`'s static signature parser raises `UnboundLocalError` on parameters without a default, so `bl` cannot run python launchfiles with required args | `::test_bl_runs_launchfiles_with_required_args`, `unit/test_launch_args.py::test_static_parser_handles_required_args` |
| Launch args | Values from `ros2 launch` are `literal_eval`'d regardless of the declared type (`name:=42` gives an int for a `str` arg, `3` stays int for a `float` arg) | `unit/test_launch_args.py::test_ros2_conversion_respects_declared_type` |
| Includes | `include()` of a TOML file calls `_execute_toml` with a path instead of the parsed dict, without `eval_mode`, and `_execute_toml` refuses to run with an existing instance | `test_includes.py::test_toml_include` |
| TOML | `sanitize` iterates the root table instead of the child, so comments in child tables become function arguments | `test_toml_launch.py::test_comments_in_child_tables_are_ignored` |
| TOML | Arrays of tables (`[[x.children]]`) are documented but rejected by the parser | `unit/test_toml_parser.py::test_arrays_of_tables` |
| TOML | A comment inside a multiline array turns the value into a garbage string | `::test_comments_inside_multiline_arrays` |
| TOML | Quoted keys containing dots are split like dotted keys | `::test_quoted_keys_containing_dots` |
| TOML | Unparseable values (unterminated strings, unclosed arrays) silently become strings | `::test_malformed_values_are_rejected` |
| TOML | Any `}` in a call table string raises, even without `${` (JSON, format strings) | `unit/test_substitutions.py::test_braces_without_substitutions_are_unchanged` |
| Params | With dropped qualifiers (always the case for namespaced nodes) the node name part is not matched, so params meant for other nodes leak in | `unit/test_params.py::test_dropped_qualifiers_still_match_node_names` |
| Params | A leading `**` in a `load_params` qualifier does not match | `::test_load_params_double_star_matches_any_prefix` |
| Params | Stripping a qualifier from plain (non-`ros__parameters`) params leaves an empty key | `::test_load_params_strips_qualifier_from_plain_params` |
| Logging | `output="none"` (and `log`/`own_log` alone) cannot suppress screen output, since `roslog.get_logger` always attaches the screen handler | `test_ros_features.py::test_node_output_can_be_suppressed` |

## Risks found but not tested
- **Default wait times are too short for DDS discovery.** fastrtps discovery took up to 3.6s on the test machine, but `ros_waittime` defaults to 3.0s. `lifecycle_waittime` defaults to 0.01s, so lifecycle nodes may silently not be transitioned. The tests pass explicit larger values; with defaults "interact right after starting" is unreliable.
- **Service calls have no timeout.** `call_service` only applies its timeout to waiting for the service; `srv.call(req)` blocks forever if a response is lost. Component loading and lifecycle transitions use this path. Not observed in the test runs.
- **`PR_SET_PDEATHSIG` is tied to the spawning thread, not the process.** Processes started from a thread other than the main thread (respawns from the watcher thread, possibly the TUI) would receive SIGTERM when that thread ends. This can't be verified until respawn works.
- **Included python launchfiles run with `launcher.py`'s globals**, so their `__file__` is wrong. From code reading; the test launchfiles avoid `__file__` for this reason.
- **Wrapping a foreign container once raised a `TypeError`** in `compose()` while duplicate node names existed. Not reproduced since.
- **Undeclared launch configurations reach the launch function.** `generate_launch_description` passes all launch configurations to it, including ones it didn't declare, so a parent ROS2 launchfile with additional configurations would raise a `TypeError` unless the function takes `**kwargs`. From code reading.
- **`bl` loses `Literal` choices.** The static parser drops them, so `bl` neither shows nor validates them.
- **`load_params` has global side effects and inconsistent docs.** It adds a yaml resolver to the global `yaml.SafeLoader` on every call. Its docstring both says it raises and that it returns `{}` for unmatched qualifiers (it returns `{}`). A stripped qualifier matching several sections collapses them into one key.
- **The TOML docs show the wrong substitution syntax.** `docs/howto/toml.md` documents `${env X}`, but the code requires `${env: X}`, as the examples use.
- **`find_process_for_node` builds regexes from unescaped names.**

## Not covered
- **TUI**: needs a terminal; nothing is tested.
- **Platforms**: only Linux. Windows process groups, job objects and `CTRL_BREAK_EVENT` handling are untested, as are macOS, Humble and any RMW other than fastrtps (including zenoh).
- **ROS helpers on `BetterLaunch`**: publishers, subscribers, services, actions, `wait_for_topic`/`wait_for_service`, `qos_profile`, live params, the `${param: }` substitution and node introspection (`get_published_services` etc.).
- **`convenience` and `gazebo` modules.**
- **Foreign node management** (`manage_foreign_nodes`, `get_foreign_nodes`, `query_nodes` with foreign nodes).
- **`find()` package resolution**: the tests only use absolute paths. `bl` package and launchfile selection, and shell completion, are untested.
- **Node options**: `process()`/`exec()`, `use_shell`, `isolate_env`, `prefix_args`, `cmd_args`, `log_level`, `remap_qualifier`, niceness.
- **Output to log files** (`log`, `own_log`); colormodes, `print_limit` and log formats as rendered.
- **Shutdown details**: lifecycle FINALIZED transition, component unloading order, shutdown callbacks.
- **Composition variants**: multithreaded and isolated containers, component remaps and params, intra-process comms.
- **Include variants**: `pass_launch_func_args=False`, nested includes, includes of TOML from TOML.
- **Smaller features**: `--use-sim-time` CLI switch, `short_unique_names`, `run_later`, `sleep`, `ros2_launch_service` options, `bin/launch_graph.py`.
