from typing import Any, Iterable
import os
import sys
import queue
import platform
import signal
import logging
import asyncio  # keep this so we can use await and async def
import threading
from multiprocessing import Process, Queue, get_context
import subprocess
import psutil
import osrf_pycommon.process_utils
from setproctitle import setproctitle, getproctitle

from better_launch.utils.better_logging import (
    LogSink,
    DEFAULT_OUTPUT,
    get_log_dir,
    get_log_file_handler,
    get_screen_handler,
    ROS_LOG_ENV,
    RecordForwarder,
    StubbornHandler,
)
from better_launch.utils import settings
from better_launch.utils.processes import send_signal_to_ptree, FORCE_KILL
from .abstract_node import AbstractNode


def redirect_ros2_launch_logs() -> None:
    """Make ROS2 launch write its own log files to a subdirectory of ours. Otherwise it would
    create a log directory of its own and point "latest" to it. Must be called before ROS2
    launch creates any loggers, e.g. when the first launch action is created.
    """
    import launch

    if not launch.logging.launch_config.file_handlers:
        ros2_log_dir = os.path.join(get_log_dir(), "ros2_launch")
        os.makedirs(ros2_log_dir, exist_ok=True)
        launch.logging.launch_config.log_dir = ros2_log_dir


def _launchservice_worker(
    name: str,
    launchservice_args: list[Any],
    launch_action_queue: Queue,
    log_queue: Queue,
    config: settings.BetterLaunchSettings,
) -> None:
    """This function will run in a child process and will not have access to any objects already in memory UNLESS they are passed to it as arguments. See the comments for further details."""
    # Makes it easier to tell what's going on in the process table
    setproctitle(f"{getproctitle()} ({name})")

    if platform.system() != "Windows":
        # On unix-based systems this will make this process independent from the host process. This
        # way we can terminate it and its child processes without affecting the host process. Since
        # it's not supported on windows, we handle this in our shutdown function instead.
        os.setsid()

    # The child process will have clones of the host process' signal handlers installed (i.e. those
    # defined in launch_this), so we should rewire these, otherwise we'll get parallel calls
    def _on_sigint(signum: int, frame):
        # Let ROS2 launch shut down its processes, after which we exit normally so that all
        # output is forwarded. Shutting down from another thread is the thread-safe way.
        threading.Thread(target=launch_service.shutdown, daemon=True).start()

    def _on_sigterm(signum: int, frame):
        # Recommended to use this special _exit call in child processes
        os._exit(os.EX_OK)

    signal.signal(signal.SIGINT, _on_sigint)
    signal.signal(signal.SIGTERM, _on_sigterm)

    # Late import to avoid adding ROS2 launch as a dependency - we are committed here!
    import launch

    # Synchronize the settings from the host process
    settings._settings = config

    # LaunchService is a little stubborn about log formatting and always prepends the node's
    # name and then appends the output format, but this also allows us to capture the actual
    # source of the message
    # NOTE this must be compatible with ROSLOG_PATTERN
    os.environ.update(ROS_LOG_ENV)

    def handle_record(record: logging.LogRecord) -> None:
        try:
            log_queue.put_nowait(record)
        except Exception:
            # drop if parent not listening; prevents child spin
            pass

    std_handler = RecordForwarder()
    std_handler.add_listener(handle_record)

    # The ROS2 launch system will set new formatters for each node and source, so our formatter
    # wouldn't be used. We either have to make our formatter more stubborn, or we run ROS2
    # in a proper subprocess and create a small launch file to load our actions. However,
    # there is no easy way to serialize a launch description...
    launch.logging.launch_config.screen_handler = StubbornHandler(std_handler)

    redirect_ros2_launch_logs()
    logger = launch.logging.get_logger(name)

    # ROS2 launch decides per process whether its output goes to the screen and/or log files.
    # Instead of writing to its own files, we forward all process output together with these
    # sinks, so that it ends up in our log files.
    get_output_loggers = launch.logging.get_output_loggers

    def forward_output_loggers(process_name, output_config):
        loggers = get_output_loggers(process_name, output_config)
        screen = launch.logging.launch_config.get_screen_handler()
        common_log = launch.logging.launch_config.get_log_file_handler()

        for logger in loggers:
            sinks = set()
            for handler in logger.handlers:
                if handler is screen:
                    sinks.add(LogSink.SCREEN)
                elif handler is common_log:
                    sinks.add(LogSink.LOG)
                else:
                    sinks.add(LogSink.OWN_LOG)

            forwarder = RecordForwarder(sinks)
            forwarder.add_listener(handle_record)
            logger.handlers = [forwarder]

        return loggers

    launch.logging.get_output_loggers = forward_output_loggers

    launch_service = launch.LaunchService(argv=launchservice_args, noninteractive=True)

    # This feels highly illegal and I love it! :>
    setattr(
        launch_service,
        f"_{launch_service.__class__.__name__}__logger",
        logger,
    )

    # Handle the queue through which we are receiving new launch actions
    loop = osrf_pycommon.process_utils.get_loop()

    def queue_watcher():
        while True:
            # multiprocessing.Queue cannot be awaited, so instead we are using a thread to block
            # indefinitely until we either receive something or the queue is closed.
            ld = launch_action_queue.get()

            if ld is None:
                # Most launch_service functions are thread safe and in fact DON'T seem
                # to work when called using loop.call_soon_threadsafe
                launch_service.shutdown()
                break

            launch_service.include_launch_description(ld)

    async def run():
        logger.info("Starting ROS2 launch service")

        # Start queue_watcher AFTER the event loop is running
        def start_queue_watcher():
            threading.Thread(target=queue_watcher, daemon=True).start()

        # Schedule queue_watcher to start after a brief delay
        loop.call_soon(start_queue_watcher)

        await launch_service.run_async(shutdown_when_idle=False)
        logger.info("ROS2 launch service has terminated")

    task = loop.create_task(run())

    try:
        loop.run_until_complete(task)
    except Exception as e:
        logger.warning(f"Error while running ROS2 launch service: {e}")
        raise
    finally:
        # Tells the host that all records have been sent
        log_queue.put(None)


class Ros2LaunchWrapper(AbstractNode):
    def __init__(
        self,
        name: str = "LaunchService",
        launchservice_args: list[str] = None,
        output: LogSink | Iterable[LogSink] | Iterable[str] | str = DEFAULT_OUTPUT,
    ):
        """Hosts a separate process running a ROS2 `LaunchService` instance (the main entrypoint of the ROS2 launch system).

        Note that although the ROS2 launch service may start an arbitrary number of nodes they will not be accessible for interaction beyond showing log output. Output on stdout and stderr from the process (and its nodes) will be captured, reformatted and separated by source.

        While this is a node-like object, it does not represent a node in ROS. This was done so that e.g. the TUI can be used to interact with the ROS2 launch system to e.g. include regular ROS2 launch files. Running a full process and a separate launch system is fairly resource heavy, however, `LaunchService` insists on running on the main thread.

        .. seealso::

            `ROS2 LaunchService <https://github.com/ros2/launch/blob/rolling/launch/launch/launch_service.py>`_

        Parameters
        ----------
        name : str, optional
            The name that will be used for the logger and the child process.
        launchservice_args : list[str], optional
            Additional arguments to pass to the ROS2 launch service. These will show up in the ROS2 `LaunchContext`.
        output : LogSink | Iterable[LogSink] | Iterable[str] | str, optional
            How log output from the launch service should be handled. This will also include the output from all nodes launched by this launch service. Common choices are `screen` to print to terminal, `log` to write to a common log file, `own_log` to write to a node-specific log file, and `none` to not write any output anywhere. See [configure_logger][utils.better_logging.configure_logger] for details.
        """
        super().__init__(
            "ros2/launch",
            "launch_service.py",
            name,
            "/",
            remaps=None,
            params=None,
            output=output,
        )

        redirect_ros2_launch_logs()

        self._launchservice_args = launchservice_args

        self._mproc: Process = None
        self._launch_action_queue = Queue()
        self._process_log_queue = Queue()
        self._loaded_launch_descriptions = []

    @property
    def pid(self) -> int:
        """The process ID of the node process. Will be -1 if the process is not running."""
        if self._mproc:
            return self._mproc.pid
        return -1

    @property
    def launchservice_args(self) -> list[str]:
        """Additional arguments that are passed to the launch service."""
        return self._launchservice_args

    @property
    def is_running(self) -> bool:
        try:
            return self._mproc and self._mproc.is_alive()
        except ValueError:
            # For some reason we can't call is_alive when the process was closed
            return False

    def is_ros2_connected(self, timeout: float = None) -> bool:
        """Equal to [is_running][AbstractNode.is_running] for this class."""
        return self.is_running

    def is_lifecycle_node(self, timeout: float = None) -> bool:
        """This is never a lifecycle node."""
        return False

    def queue_ros2_actions(self, *actions) -> None:
        """Add ROS2 actions that will be loaded asynchronously by the launch service once it is running. Actions are bundled as a `LaunchDescription` before sending them off."""
        import launch

        ld = launch.LaunchDescription(list(actions))
        self._launch_action_queue.put(ld)
        self._loaded_launch_descriptions.append(ld)

    def join(self, timeout: float = None) -> None:
        """Wait for the underlying process to terminate and return its exit code. Returns immediately if the process is not running.

        Parameters
        ----------
        timeout : float, optional
            How long to wait for the process to finish. Wait forever if None.

        Returns
        -------
        int
            The exit code of the process, or None if it is already terminated.

        Raises
        ------
        TimeoutError
            If a timeout was specified and the process is still running by the time the timeout expires.
        """
        proc = self._mproc
        if proc:
            try:
                proc.join(timeout)
            except subprocess.TimeoutExpired as e:
                raise TimeoutError from e

    def start(self) -> None:
        if self.is_running:
            self.logger.warning(f"LaunchService {self.name} is alrady running")
            return

        # Fix for https://github.com/dfki-ric/better_launch/issues/69
        # Python 3.14+ is switching to spawn as the default start method which means that our
        # is-included guard in launch_this won't work anymore. Even if we used the env to pass
        # flags across spawn boundaries we still need to maintain the BetterLaunch singleton,
        # so for now fork is required.
        # TODO check if we can handle this in @launch_this instead
        ctx = get_context("fork")

        # Note that passing loggers will not work for the TUI, as they would have to communicate
        # across the process boundaries. In general, only basic values and instances from the
        # multiprocessing module should be passed to the process
        self._mproc = ctx.Process(
            target=_launchservice_worker,
            args=(
                self.name,
                self.launchservice_args,
                self._launch_action_queue,
                self._process_log_queue,
                settings.get_settings(),
            ),
            name=self.name,
            daemon=True,
        )
        self._mproc.start()

        threading.Thread(target=self._process_watcher, daemon=True).start()

    def _process_watcher(self):
        q = self._process_log_queue

        while True:
            try:
                record: logging.LogRecord = q.get(timeout=0.5)
            except queue.Empty:
                # The process may have been killed before it could tell us it's done
                if not self.is_running:
                    break
                continue

            if record is None:
                break

            try:
                self._handle_record(record)
            except Exception as e:
                self.logger.error(f"Receiving log record failed: {e}")

        self._mproc.close()

    def _handle_record(self, record: logging.LogRecord) -> None:
        sinks = getattr(record, "bl_sinks", None)
        if sinks is None:
            self.logger.handle(record)
            return

        # Process output goes where ROS2 launch wanted it, as far as our output allows
        handlers = []
        if LogSink.SCREEN in sinks and get_screen_handler() in self.logger.handlers:
            handlers.append(get_screen_handler())
        if LogSink.LOG in sinks and get_log_file_handler() in self.logger.handlers:
            handlers.append(get_log_file_handler())
        if LogSink.OWN_LOG in sinks:
            logfile = record.name.strip("/").replace("/", os.path.sep) + ".log"
            handlers.append(get_log_file_handler(logfile))

        for handler in handlers:
            handler.handle(record)

    def shutdown(
        self, reason: str, timeout: float = 0.0, signum: int = signal.SIGINT
    ) -> int:
        mproc = self._mproc
        if not mproc:
            return 0

        if not self.is_running:
            return mproc.exitcode or 0

        signame = signal.Signals(signum).name
        self.logger.info(f"Sending signal {signame} to {self!r}")

        # This is a multiprocessing.Process, so we can't use shutdown_process here
        if sys.platform == "win32":
            send_signal_to_ptree(self.pid, signum)
        else:
            # ROS2 launch shuts down its processes itself. If we signalled its whole process
            # group, its nodes would be interrupted twice.
            os.kill(self.pid, signum)

        # Not waiting means the process gets no time to react, so we must not force kill it either
        if timeout is not None and timeout <= 0.0:
            return mproc.exitcode

        mproc.join(timeout)

        if mproc.is_alive():
            print(f"ROS2 launcher {mproc.pid} failed to shutdown in time, force killing")
            send_signal_to_ptree(mproc.pid, FORCE_KILL)
            while mproc.is_alive():
                mproc.join(0.5)

        if sys.platform != "win32":
            # Kill anything the launch service left behind in its process group
            try:
                os.killpg(mproc.pid, FORCE_KILL)
            except ProcessLookupError:
                pass
        
        return self._mproc.exitcode or 0    

    def _get_info_section_general(self) -> str:
        return (
            super()._get_info_section_general()
            + f"""\
\x1b[1mLaunch Service\x1b[0m
  PID:       {self.pid}
"""
        )

    def _get_info_section_ros(self) -> str:
        return f"""\
\x1b[1mLoaded Actions\x1b[0m
{self.describe_launch_actions()}
"""

    def describe_launch_actions(self) -> str:
        """Returns a best-effort summary of all `LaunchDescriptions` that have been loaded so far.

        Since ROS2 does not provide a way to serialize its slew of launch actions (beyond *maybe* pickle), it is not possible to create a full representation without special handlers. However, *most* launch actions expose their relevant data as properties. This function will look for these and recurse into them if they return launch actions.

        Returns
        -------
        str
            A formatted and indented representation of the launch descriptions scheduled for loading thus far.
        """
        descriptions = []

        for idx, ld in enumerate(self._loaded_launch_descriptions):
            info = f"({idx}) LaunchDescription(["
            for entity in ld.describe_sub_entities():
                info += "\n  " + self._format_properties(entity, 1) + ","
            info += "\n])"

            descriptions.append(info)

        return "\n".join(descriptions)

    def _format_properties(self, entity, depth: int = 0):
        indent = "    "
        description = f"{entity.__class__.__name__}("

        for param in dir(entity.__class__):
            if param == "self":
                continue

            if param.startswith("_"):
                continue

            val = getattr(type(entity), param)
            if not isinstance(val, property):
                continue

            val = val.fget(entity)

            # TODO some substitutions like LaunchDescriptionSource will only be resolved after
            # they have been executed by ROS2 launch, but we need to do this on the side of the
            # process, NOT in the host process where they are never run
            if val is None:
                val = "None"
            elif val.__class__.__module__.startswith("launch"):
                val = self._format_properties(val, depth + 1)
            elif isinstance(val, str):
                val = "'" + val + "'"

            description += f"\n{indent * (depth + 1)}{param} = {val},"

        description += f"\n{indent * depth})"
        return description
