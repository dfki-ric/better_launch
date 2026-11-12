from typing import Callable, Any, Literal
import sys
import threading
import ast
import inspect
import builtins


def find_function_frame(func: Callable) -> inspect.FrameInfo:
    """Find the most recent stack frame the specified function is called in.

    Note that the function **must** be part of the current stack frame that led to the invocation of this function.

    Parameters
    ----------
    func : Callable
        A defined function. 

    Returns
    -------
    inspect.FrameInfo
        The frame the specified function was called from.

    Raises
    ------
    ValueError
        If no such frame could be found.
    """
    for frame_info in inspect.stack():
        if frame_info.frame.f_code is func.__code__:
            return frame_info

    raise ValueError(f"Could not find frame of function {func}")


def get_stack(thread_id: int = -1) -> list[inspect.FrameInfo]:
    """Returns a stack of frame info for the specified thread_id.

    Parameters
    ----------
    thread_id : int, optional
        ID of the thread to get the frame info for. -1 will return for the caller's frame, -2 for the caller's caller, and so on. Return for the main thread if 0.

    Returns
    -------
    list
        A list of `inspect.FrameInfo` objects.

    Raises
    ------
    IndexError
        If the specified thread_id does not identify a valid frame.
    """
    if thread_id < 0:
        frame = sys._getframe(-thread_id)
        return inspect.getouterframes(frame, 1)

    if thread_id == 0:
        thread_id = threading.main_thread().ident

    frames = sys._current_frames()
    return inspect.getouterframes(frames[thread_id], 1)


def find_calling_frame(func: Callable, thread_id: int = -1) -> inspect.FrameInfo:
    """Find the most recent stack frame the specified function is called in that is NOT in the same file as the function. This is useful to e.g. identify the python file a function is imported from and called in.

    Parameters
    ----------
    func : Callable
        A defined function.
    thread_id : int, optional
        The ID of the thread to search in. Search the main thread if 0, or the current thread if -1.

    Returns
    -------
    inspect.FrameInfo
        A frame which called the provided function but lives in a different file than the function itself.

    Raises
    ------
    ValueError
        If no such frame could be found.
    """
    # NOTE: be careful with this, not using the correct thread_id can cause very subtle issues.
    # See https://github.com/dfki-ric/better_launch/issues/53 for details
    stack = get_stack(thread_id)
    func_frame = None

    for frame_info in stack:
        if frame_info.frame.f_code is func.__code__:
            func_frame = frame_info

        if func_frame and func_frame.filename != frame_info.filename:
            return frame_info

    raise ValueError(f"Could not find the module calling {func}")


def get_bound_arguments(func: Callable, with_defaults: bool = True) -> dict[str, Any]:
    """Retrieve the arguments that were passed to the specified function.

    Note that the function **must** be part of the current stack frame that led to the invocation of this function.

    Parameters
    ----------
    func : Callable
        A defined function.
    with_defaults : bool
        If True the returned dict will include defaults according to the function's signature for arguments that were not passed to it.

    Returns
    -------
    dict[str, Any]
        The arguments that were used to invoke the function.

    Raises
    ------
    ValueError
        If the function frame could not be identified.
    """
    frame_info = find_function_frame(func)
    sig = inspect.signature(func)

    relevant_keys = set(sig.parameters.keys())
    kwargs = {k: v for k, v in frame_info.frame.f_locals.items() if k in relevant_keys}
    bound_args = sig.bind(**kwargs)

    if with_defaults:
        bound_args.apply_defaults()
    
    return dict(bound_args.arguments)


def find_decorated_function_args(decorator_func: Callable) -> dict[str, Any]:
    """Retrieve the arguments of the function that the specified decorator is wrapping.

    Note that the function **must** be part of the current stack frame that led to the invocation of this function.

    Parameters
    ----------
    decorator_func : Callable
        A decorator function.

    Returns
    -------
    dict[str, Any]
        The arguments that were used to invoke the function decorated by the provided decorator.

    Raises
    ------
    ValueError
        If the function could not be extracted from the decorator or the function frame could not be identified.
    """

    # Find a callable function in the decorator arguments
    decorator_args = get_bound_arguments(decorator_func)

    for val in decorator_args.values():
        if inspect.isfunction(val):
            return get_bound_arguments(val)

    raise ValueError("Could not determine the decorated function")


def _is_launch_this(decorator: ast.expr) -> bool:
    # Covers @launch_this, @better_launch.launch_this and calls of either
    if isinstance(decorator, ast.Call):
        decorator = decorator.func

    if isinstance(decorator, ast.Name):
        return decorator.id == "launch_this"

    if isinstance(decorator, ast.Attribute):
        return decorator.attr == "launch_this"

    return False


def _resolve_annotation(node: ast.expr) -> Any:
    """Resolve an annotation without executing any code. Builtin types and `Literal`s of constant values are turned into the actual types, anything else is returned as its source string."""
    if node is None:
        return inspect.Parameter.empty

    if isinstance(node, ast.Name) and isinstance(
        getattr(builtins, node.id, None), type
    ):
        return getattr(builtins, node.id)

    if isinstance(node, ast.Subscript):
        # Literal or typing.Literal
        target = node.value
        name = (
            target.id if isinstance(target, ast.Name) else getattr(target, "attr", None)
        )
        if name == "Literal":
            try:
                values = ast.literal_eval(node.slice)
            except ValueError:
                return ast.unparse(node)

            if not isinstance(values, tuple):
                values = (values,)
            return Literal[values]

    return ast.unparse(node)


def _resolve_default(node: ast.expr) -> Any:
    """Resolve a default value without executing any code. Literal values like `-1` or `[1, 2]` are turned into python objects, anything else is returned as its source string."""
    if node is None:
        return inspect.Parameter.empty

    try:
        return ast.literal_eval(node)
    except ValueError:
        return ast.unparse(node)


def find_launchthis_function(filepath: str) -> ast.FunctionDef:
    """Parses a source file into an AST tree and searches for a function decorated by [better_launch.launch_this][].

    Parameters
    ----------
    filepath : str
        Path to a python source file.

    Returns
    -------
    ast.FunctionDef
        A representation of the function decorated by launch_this, or `None` if it could not be found.
    """
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            source = f.read()

        tree = ast.parse(source)
    except Exception:
        return None

    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue

        if any(_is_launch_this(d) for d in node.decorator_list):
            return node

    return None


def get_launchfunc_signature_from_file(
    filepath: str,
) -> tuple[str, inspect.Signature, str]:
    """Searches for a launch function in the specified source file and returns its name, signature and docstring.

    .. seealso::

        [find_launchthis_function][]

    Parameters
    ----------
    filepath : str
        Path to a python source file

    Returns
    -------
    tuple[str, inspect.Signature]
        The name, signature and docstring of the function decorated by launch_this. If no docstring is defined for the function it will be `None`. Likewise, if no such function could be found all parts of the returned tuple will be `None`.
    """
    func_node = find_launchthis_function(filepath)

    if not func_node:
        return None, None, None

    args = func_node.args
    params = []

    def add_param(arg: ast.arg, kind: inspect._ParameterKind, default: ast.expr = None):
        params.append(
            inspect.Parameter(
                arg.arg,
                kind,
                annotation=_resolve_annotation(arg.annotation),
                default=_resolve_default(default),
            )
        )

    # Defaults belong to the last positional parameters
    positional = [(a, inspect.Parameter.POSITIONAL_ONLY) for a in args.posonlyargs]
    positional += [(a, inspect.Parameter.POSITIONAL_OR_KEYWORD) for a in args.args]
    defaults = [None] * (len(positional) - len(args.defaults)) + args.defaults
    for (arg, kind), default in zip(positional, defaults):
        add_param(arg, kind, default)

    if args.vararg:
        add_param(args.vararg, inspect.Parameter.VAR_POSITIONAL)

    # Required keyword-only parameters have None as their default
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        add_param(arg, inspect.Parameter.KEYWORD_ONLY, default)

    if args.kwarg:
        add_param(args.kwarg, inspect.Parameter.VAR_KEYWORD)

    try:
        doc = ast.get_docstring(func_node)
    except TypeError:
        doc = None

    return (func_node.name, inspect.Signature(params), doc)
