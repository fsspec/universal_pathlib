import uuid
import warnings

import pytest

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
 

def test_memory_rename_into_existing_dir_warns():
    root = UPath(f"memory:///test_rename_{uuid.uuid4().hex}")
    try:
        src = root / "source.txt"
        dst = root / "destination"
        src.parent.mkdir(parents=True)
        src.write_text("payload")
        dst.mkdir(parents=True)

        with pytest.warns(FutureWarning, match="existing directory"):
            returned = src.rename(dst)

        assert returned == dst
        assert not src.exists()
        assert (dst / "source.txt").read_text() == "payload"
    finally:
        if root.exists():
            root.rmdir(recursive=True)


def test_memory_rename_dir_into_existing_dir_warns():
    root = UPath(f"memory:///test_rename_{uuid.uuid4().hex}")
    try:
        src = root / "source_dir"
        dst = root / "destination"
        src.mkdir(parents=True)
        (src / "a.txt").write_text("a")
        dst.mkdir(parents=True)

        with pytest.warns(FutureWarning, match="existing directory"):
            returned = src.rename(dst)

        assert returned == dst
        assert not src.exists()
        assert (dst / "a.txt").read_text() == "a"
    finally:
        if root.exists():
            root.rmdir(recursive=True)


def test_memory_rename_non_dir_target_does_not_warn():
    root = UPath(f"memory:///test_rename_{uuid.uuid4().hex}")
    try:
        src = root / "source.txt"
        dst = root / "renamed.txt"
        src.parent.mkdir(parents=True)
        src.write_text("payload")

        with warnings.catch_warnings():
            warnings.simplefilter("error", FutureWarning)
            returned = src.rename(dst)

        assert returned == dst
        assert dst.read_text() == "payload"
    finally:
        if root.exists():
            root.rmdir(recursive=True)


def test_memory_rename_dir_to_same_dir_does_not_warn():
    root = UPath(f"memory:///test_rename_{uuid.uuid4().hex}")
    try:
        target = root / "same_dir"
        target.mkdir(parents=True)
        dotdot_target = root / "same_dir" / ".." / "same_dir"

        with warnings.catch_warnings():
            warnings.simplefilter("error", FutureWarning)
            assert target.rename(target) == target
            assert target.rename(dotdot_target) == dotdot_target
    finally:
        if root.exists():
            root.rmdir(recursive=True)

