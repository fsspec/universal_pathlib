import os
import random
import string
import subprocess
import sys
import threading
import warnings
from concurrent.futures import ThreadPoolExecutor

import pytest
from fsspec.implementations.local import LocalFileSystem
from fsspec.registry import _registry as fsspec_registry_private
from fsspec.registry import known_implementations as fsspec_known_implementations
from fsspec.registry import register_implementation as fsspec_register_implementation
from fsspec.registry import registry as fsspec_registry

from upath import UPath
from upath.registry import available_implementations
from upath.registry import get_upath_class
from upath.registry import register_implementation

IMPLEMENTATIONS = {
    "abfs",
    "abfss",
    "adl",
    "az",
    "data",
    "file",
    "ftp",
    "gcs",
    "gs",
    "hdfs",
    "hf",
    "http",
    "https",
    "local",
    "memory",
    "root",
    "s3",
    "s3a",
    "s3+http",
    "s3+https",
    "simplecache",
    "sftp",
    "smb",
    "ssh",
    "webdav",
    "webdav+http",
    "webdav+https",
    "github",
    "zip",
    "tar",
}


@pytest.fixture(autouse=True)
def reset_registry():
    from upath.registry import _registry

    try:
        yield
    finally:
        _registry._m.maps[0].clear()  # type: ignore


@pytest.fixture()
def fake_entrypoint():
    from importlib.metadata import EntryPoint

    from upath.registry import _registry

    ep = EntryPoint(
        name="myeps",
        value="upath.core:UPath",
        group="universal_pathlib.implementations",
    )
    old_registry = _registry._entries.copy()

    try:
        _registry._entries["myeps"] = ep
        yield
    finally:
        _registry._entries.clear()
        _registry._entries.update(old_registry)


def test_available_implementations():
    impl = available_implementations()
    assert len(impl) == len(set(impl))
    assert set(impl) == IMPLEMENTATIONS


@pytest.fixture
def fake_registered_proto():
    fake_proto = "".join(random.choices(string.ascii_lowercase, k=8))

    class FakeRandomFS(LocalFileSystem):
        protocol = fake_proto

    fsspec_register_implementation(fake_proto, FakeRandomFS)
    try:
        yield fake_proto
    finally:
        fsspec_registry_private.pop(fake_proto, None)


def test_available_implementations_with_fallback(fake_registered_proto):
    impl = available_implementations(fallback=True)
    assert fake_registered_proto in impl
    assert set(impl) == IMPLEMENTATIONS.union(
        {
            *fsspec_known_implementations,
            *fsspec_registry,
        }
    )


def test_available_implementations_with_entrypoint(fake_entrypoint):
    impl = available_implementations()
    assert set(impl) == IMPLEMENTATIONS.union({"myeps"})


def test_register_implementation():
    class MyProtoPath(UPath):
        pass

    register_implementation("myproto", MyProtoPath)

    assert get_upath_class("myproto") is MyProtoPath


def test_register_implementation_after_failed_lookup():
    class LateProtoPath(UPath):
        pass

    assert get_upath_class("lateproto", fallback=False) is None
    with pytest.raises(ValueError, match="Did you forget to register"):
        LateProtoPath("/a/b")

    register_implementation("lateproto", LateProtoPath)

    assert get_upath_class("lateproto", fallback=False) is LateProtoPath
    assert LateProtoPath("/a/b").protocol == "lateproto"


def test_register_implementation_same_class_keeps_cached_lookups(
    fake_registered_proto,
):
    class SameProtoPath(UPath):
        pass

    register_implementation("sameproto", SameProtoPath)
    # the fallback warning is only emitted when the lookup isn't cached
    with pytest.warns(UserWarning, match="not explicitly implemented"):
        get_upath_class(fake_registered_proto)

    register_implementation("sameproto", SameProtoPath, clobber=True)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        get_upath_class(fake_registered_proto)


CLOBBER_DURING_LOOKUP = """\
import sys
import threading
import types
from concurrent.futures import ThreadPoolExecutor

from upath import UPath
from upath.registry import get_upath_class
from upath.registry import register_implementation


class OldPath(UPath):
    pass


class NewPath(UPath):
    pass


looked_up = threading.Event()
registered = threading.Event()


def __getattr__(name):
    # the lookup read the registry and imports the class now
    looked_up.set()
    assert registered.wait(timeout=10)
    return OldPath


slow_module = types.ModuleType("slow_module")
slow_module.__getattr__ = __getattr__
sys.modules["slow_module"] = slow_module
if sys.argv[1] == "string":
    register_implementation("raceproto", "slow_module.OldPath")

with ThreadPoolExecutor(1) as executor:
    lookup = executor.submit(get_upath_class, "raceproto")
    assert looked_up.wait(timeout=10)
    register_implementation("raceproto", NewPath, clobber=True)
    registered.set()
    lookup.result()

assert get_upath_class("raceproto") is NewPath
"""


@pytest.mark.parametrize("registered_via", ["string", "entrypoint"])
def test_register_implementation_clobber_during_lookup(tmp_path, registered_via):
    if registered_via == "entrypoint":
        dist_info = tmp_path / "raceproto-0.0.0.dist-info"
        dist_info.mkdir()
        dist_info.joinpath("METADATA").write_text(
            "Metadata-Version: 2.1\nName: raceproto\nVersion: 0.0.0\n"
        )
        dist_info.joinpath("entry_points.txt").write_text(
            "[universal_pathlib.implementations]\nraceproto = slow_module:OldPath\n"
        )
    # entry points are read when upath.registry is imported, so run in a new
    # interpreter, which imports the same upath as this one
    pythonpath = os.pathsep.join([str(tmp_path), *sys.path])
    proc = subprocess.run(
        [sys.executable, "-c", CLOBBER_DURING_LOOKUP, registered_via],
        env={**os.environ, "PYTHONPATH": pythonpath},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr


def test_register_implementation_wrong_input():
    with pytest.raises(TypeError):
        register_implementation(None, UPath)  # type: ignore
    with pytest.raises(ValueError):
        register_implementation("incorrect**protocol", UPath)
    with pytest.raises(ValueError):
        register_implementation("myproto", object, clobber=True)  # type: ignore
    with pytest.raises(ValueError):
        register_implementation("file", UPath, clobber=False)
    assert set(available_implementations()) == IMPLEMENTATIONS


@pytest.mark.parametrize("protocol", sorted(IMPLEMENTATIONS))
def test_get_upath_class(protocol):
    upath_cls = get_upath_class("file")
    assert issubclass(upath_cls, UPath)


def test_get_upath_class_without_implementation(clear_registry):
    with pytest.warns(
        UserWarning, match="UPath 'mock' filesystem not explicitly implemented."
    ):
        upath_cls = get_upath_class("mock")
    assert issubclass(upath_cls, UPath)


@pytest.mark.filterwarnings("ignore:UPath .* filesystem not explicitly implemented")
def test_get_upath_class_without_implementation_threaded(fake_registered_proto):
    import upath.implementations._experimental as upath_experimental

    num_threads = 8
    barrier = threading.Barrier(num_threads)

    def lookup(_):
        barrier.wait()
        return get_upath_class(fake_registered_proto)

    with ThreadPoolExecutor(num_threads) as executor:
        classes = set(executor.map(lookup, range(num_threads)))

    # concurrent first lookups must agree on the class that pickle resolves
    assert len(classes) == 1
    (upath_cls,) = classes
    assert getattr(upath_experimental, upath_cls.__name__) is upath_cls


def test_get_upath_class_without_implementation_no_fallback(clear_registry):
    assert get_upath_class("mock", fallback=False) is None


def test_get_upath_class_unknown_protocol(clear_registry):
    assert get_upath_class("doesnotexist") is None


def test_get_upath_class_from_entrypoint(fake_entrypoint):
    assert issubclass(get_upath_class("myeps"), UPath)


@pytest.mark.parametrize(
    "protocol", [pytest.param("", id="empty-str"), pytest.param(None, id="none")]
)
def test_get_upath_class_falsey_protocol(protocol):
    assert issubclass(get_upath_class(protocol), UPath)
