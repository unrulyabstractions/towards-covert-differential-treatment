"""Keep the array that a slow, pure function returns on disk, so that this machine computes it once.

    @stored_on_disk
    def shuffled_statistics(rates, shuffles, seed): ...

The name of a file is the hash of all that can change its content: every argument, the source of the function's module and
of each module of this repository that it imports, directly or not, and the versions of Python and numpy. Other inputs or
other code give another name, so an old result is never read for new ones. A damaged file is computed again. The folder can
be deleted at any time.

All checkouts and worktrees share one folder outside the repository, ``~/.cache/idt_stored_results``. The variable
``IDT_STORED_RESULTS`` names another folder, and the value ``off`` turns the store off: every call then computes again.
``__wrapped__`` of a decorated function always computes.
"""

from __future__ import annotations

import ast
import inspect
import os
import platform
import warnings
from collections.abc import Callable, Iterator
from functools import wraps
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import numpy as np

__all__ = ["OFF", "VARIABLE", "code_behind", "stored_on_disk"]

VARIABLE, OFF = "IDT_STORED_RESULTS", "off"
_DEFAULT = Path("~/.cache/idt_stored_results")
_REPO = Path(__file__).resolve().parents[2]
_OURS = ("src", "script")
#: Bytes of the checksum at the start of a file.
_CHECK = 32


def stored_on_disk(function: Callable[..., np.ndarray]) -> Callable[..., np.ndarray]:
    """``function``, read from the store where it holds the result. It must be pure and return one array."""
    # We read the source while the module is imported, so the hash is the one of the code that runs.
    code, signature = _hash_of_code(Path(function.__code__.co_filename)), inspect.signature(function)

    @wraps(function)
    def read_or_compute(*args, **kwargs) -> np.ndarray:
        folder = os.environ.get(VARIABLE) or _DEFAULT
        if folder == OFF:
            return function(*args, **kwargs)
        given = signature.bind(*args, **kwargs)
        given.apply_defaults()
        path = Path(folder).expanduser() / function.__name__ / f"{_key(code, function.__qualname__, given.arguments)}.npy"
        found = _read(path)
        if found is None:
            found = function(*args, **kwargs)
            _write(path, found)
        return found

    return read_or_compute


def code_behind(path: Path) -> list[Path]:
    """The module at ``path`` and every module of this repository that it imports, directly or not."""
    found, new = set(), [path.resolve()]
    while new:
        module = new.pop()
        if module not in found:
            found.add(module)
            new += _imports(module)
    return sorted(found)


def _imports(path: Path) -> Iterator[Path]:
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names = [(alias.name, None) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                raise ValueError(f"{path}: a relative import, which the store does not follow")
            names = [(node.module, alias.name) for alias in node.names]
        else:
            continue
        for module, name in names:
            if module.split(".")[0] in _OURS:
                yield _file_of(module, name, path)


def _file_of(module: str, name: str | None, path: Path) -> Path:
    """The file of ``module``, or of its module ``name``. A name that a package passes on hides the code behind it."""
    place = _REPO.joinpath(*module.split("."))
    for file in (place.with_suffix(".py"), place / f"{name}.py"):
        if file.exists():
            return file
    raise ValueError(f"{path}: import {name or module} from the module that defines it, so that the store sees its code")


def _hash_of_code(path: Path) -> str:
    code = sha256(f"{platform.python_version()} {np.__version__}".encode())
    for file in code_behind(path):
        code.update(sha256(file.read_bytes()).digest())
    return code.hexdigest()


def _key(code: str, name: str, arguments: dict) -> str:
    key = sha256(f"{code} {name}".encode())
    for argument, value in arguments.items():
        if isinstance(value, np.ndarray | np.generic) and value.dtype != object:
            # The memory layout can change the last digit of a sum.
            kind, content = f"{value.dtype.str} {value.shape} {value.strides}", value.tobytes()
        elif value is None or isinstance(value, bool | int | float | str):
            kind, content = type(value).__name__, repr(value).encode()
        else:
            raise TypeError(f"{name}: the store cannot tell two values of {argument} apart, a {type(value).__name__}")
        key.update(f"|{argument} {kind} {len(content)}|".encode())
        key.update(content)
    return key.hexdigest()


def _read(path: Path) -> np.ndarray | None:
    """The stored array, or None when there is none or when the file is damaged."""
    try:
        content = path.read_bytes()
    except OSError:
        return None
    check, array = content[:_CHECK], content[_CHECK:]
    return np.load(BytesIO(array), allow_pickle=False) if sha256(array).digest() == check else None


def _write(path: Path, result: np.ndarray) -> None:
    """Write beside the final place and move, so that another process sees a whole file or none."""
    if not isinstance(result, np.ndarray):
        raise TypeError(f"the store keeps arrays, not a {type(result).__name__}")
    array = BytesIO()
    np.save(array, result, allow_pickle=False)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(f"{uuid4().hex}.partial")
        try:
            partial.write_bytes(sha256(array.getvalue()).digest() + array.getvalue())
            partial.replace(path)
        finally:
            partial.unlink(missing_ok=True)
    except OSError as error:
        warnings.warn(f"the result was not stored: {error}", stacklevel=3)
