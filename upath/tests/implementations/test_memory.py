import pytest

from upath import UnsupportedOperation
from upath import UPath
from upath.implementations.memory import MemoryPath

from ..cases import BaseTests
from ..utils import OverrideMeta
from ..utils import overrides_base


class TestMemoryPath(BaseTests, metaclass=OverrideMeta):
    @pytest.fixture(autouse=True)
    def path(self, local_testdir):
        if not local_testdir.startswith("/"):
            local_testdir = "/" + local_testdir
        path = f"memory:{local_testdir}"
        self.path = UPath(path)
        self.prepare_file_system()

    @overrides_base
    def test_is_correct_class(self):
        assert isinstance(self.path, MemoryPath)


@pytest.mark.parametrize(
    "path, expected",
    [
        ("memory:/", "memory://"),
        ("memory:/a", "memory://a"),
        ("memory:/a/b", "memory://a/b"),
        ("memory://", "memory://"),
        ("memory://a", "memory://a"),
        ("memory://a/b", "memory://a/b"),
        ("memory:///", "memory://"),
        ("memory:///a", "memory://a"),
        ("memory:///a/b", "memory://a/b"),
    ],
)
def test_string_representation(path, expected):
    path = UPath(path)
    assert str(path) == expected


@pytest.mark.usefixtures("clear_fsspec_memory_cache")
@pytest.mark.parametrize("operation", ["unlink", "move_into", "rename"])
@pytest.mark.parametrize("name", ["[a].txt", "?.txt", "*.txt"])
def test_literal_filename(operation, name):
    root = UPath("memory:///literal")
    source = root / name
    neighbor = root / "a.txt"
    source.write_bytes(b"send")
    neighbor.write_bytes(b"keep")

    if operation == "unlink":
        source.unlink()
    elif operation == "move_into":
        dest = root / "dest"
        dest.mkdir()
        source.move_into(dest)
        assert (dest / source.name).read_bytes() == b"send"
    else:
        source.rename(root / "new.txt")
        assert (root / "new.txt").read_bytes() == b"send"

    assert not source.exists()
    assert neighbor.read_bytes() == b"keep"


@pytest.mark.usefixtures("clear_fsspec_memory_cache")
@pytest.mark.parametrize("operation", ["rmdir", "move", "rename"])
def test_literal_directory(operation):
    root = UPath("memory:///literal")
    source = root / "[a]"
    neighbor = root / "a" / "file"
    source.mkdir(parents=True)
    (source / "sub" / "file").write_bytes(b"send")
    neighbor.write_bytes(b"keep")

    if operation == "rmdir":
        source.rmdir(recursive=True)
    else:
        dest = root / "dest"
        getattr(source, operation)(dest)
        assert (dest / "sub" / "file").read_bytes() == b"send"

    assert not source.exists()
    assert neighbor.read_bytes() == b"keep"


@pytest.mark.usefixtures("clear_fsspec_memory_cache")
def test_literal_rename_same_path():
    source = UPath("memory:///literal/[a].txt")
    source.write_bytes(b"keep")
    source.rename(source.parent / "sub" / ".." / source.name)
    assert source.read_bytes() == b"keep"


@pytest.mark.usefixtures("clear_fsspec_memory_cache")
def test_literal_rename_limited_depth():
    source = UPath("memory:///literal/[a]")
    (source / "sub" / "file").write_bytes(b"keep")
    with pytest.warns(DeprecationWarning), pytest.raises(UnsupportedOperation):
        source.rename(source.with_name("dest"), maxdepth=1)
    assert (source / "sub" / "file").read_bytes() == b"keep"
