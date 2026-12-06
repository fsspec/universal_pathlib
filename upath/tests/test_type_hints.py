"""tests for resolving type hints of the public UPath API at runtime

Tools like pydantic, cattrs, tyro or typer call `typing.get_type_hints()`
on classes and their methods. With `from __future__ import annotations`
all annotations are strings, which get evaluated in the namespace of the
defining module, so every name used in a public annotation needs to be
importable at runtime and not only under `TYPE_CHECKING`.

Not covered on purpose: dunder hooks for optional third-party libraries,
like `__get_pydantic_core_schema__`, keep their annotations unresolvable
to avoid importing those libraries at runtime.
"""

import inspect
import subprocess
import sys
import typing

import pytest

from upath import UPath
from upath.extensions import ProxyUPath
from upath.implementations.cloud import CloudPath
from upath.implementations.local import LocalPath
from upath.implementations.local import PosixUPath
from upath.implementations.local import WindowsUPath
from upath.registry import available_implementations
from upath.registry import get_upath_class
from upath.types import storage_options


def _upath_classes():
    classes = {UPath, CloudPath, LocalPath, PosixUPath, WindowsUPath, ProxyUPath}
    for protocol in available_implementations():
        cls = get_upath_class(protocol)
        if cls is not None and cls.__module__.startswith("upath."):
            classes.add(cls)
    return sorted(classes, key=lambda c: f"{c.__module__}.{c.__qualname__}")


def _public_members(cls):
    """yield (name, function) for public methods and property getters"""
    for name in dir(cls):
        if name.startswith("_") and name not in {"__init__", "__new__"}:
            continue
        for base in cls.__mro__:
            if name in base.__dict__:
                break
        else:
            continue
        if not base.__module__.startswith("upath"):
            # members inherited from stdlib pathlib or pathlib_abc
            continue
        attr = base.__dict__[name]
        if isinstance(attr, property):
            func = attr.fget
        elif isinstance(attr, (classmethod, staticmethod)):
            func = attr.__func__
        elif inspect.isfunction(attr):
            func = attr
        else:
            continue
        yield name, func


_CASES = [
    pytest.param(func, id=f"{cls.__qualname__}.{name}")
    for cls in _upath_classes()
    for name, func in _public_members(cls)
]


def test_public_members_are_collected():
    ids = {p.id for p in _CASES}
    assert {
        "UPath.__init__",
        "UPath.joinpath",
        "UPath.fs",
        "UPath.copy",
        "S3Path.__init__",
        "PosixUPath.__new__",
        "ProxyUPath.with_segments",
    } <= ids


@pytest.mark.parametrize("func", _CASES)
def test_get_type_hints_public_members(func):
    typing.get_type_hints(func)


@pytest.mark.parametrize("cls", _upath_classes(), ids=lambda c: c.__qualname__)
def test_get_type_hints_class(cls):
    typing.get_type_hints(cls)


@pytest.mark.parametrize("name", storage_options.__all__)
def test_get_type_hints_storage_options(name):
    typing.get_type_hints(getattr(storage_options, name))


def test_import_without_typing_extensions():
    # typing_extensions is not a runtime dependency of universal_pathlib
    code = "\n".join(
        [
            "import sys",
            "sys.modules['typing_extensions'] = None",
            "import upath.extensions",
            "import upath.types.storage_options",
            "from upath.registry import available_implementations",
            "from upath.registry import get_upath_class",
            "for protocol in available_implementations():",
            "    get_upath_class(protocol)",
        ]
    )
    subprocess.run([sys.executable, "-c", code], check=True)
