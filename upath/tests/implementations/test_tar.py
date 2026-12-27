import tarfile

import pytest

from upath import UPath
from upath.implementations.tar import TarPath

from ..cases import JoinablePathTests
from ..cases import NonWritablePathTests
from ..cases import ReadablePathTests
from ..utils import OverrideMeta
from ..utils import extends_base
from ..utils import overrides_base


@pytest.fixture(scope="function")
def tarred_testdir_file(pathlib_base, tmp_path_factory):
    base = tmp_path_factory.mktemp("tarpath")
    tar_path = base / "test.tar"
    (pathlib_base / "folder1" / "empty").mkdir()
    with tarfile.TarFile(tar_path, "w") as tf:
        tf.add(pathlib_base, arcname="", recursive=True)
    return str(tar_path)


class TestTarPath(
    JoinablePathTests,
    ReadablePathTests,
    NonWritablePathTests,
    metaclass=OverrideMeta,
):

    @pytest.fixture(autouse=True)
    def path(self, tarred_testdir_file):
        self.path = UPath("tar://", fo=tarred_testdir_file)
        # self.prepare_file_system()  done outside of UPath

    @overrides_base
    def test_is_correct_class(self):
        assert isinstance(self.path, TarPath)

    @extends_base
    def test_iterdir_empty_directory(self):
        empty = self.path / "folder1" / "empty"
        assert empty.is_dir()
        assert list(empty.iterdir()) == []


@pytest.fixture(scope="function")
def tarred_testdir_file_in_memory(tarred_testdir_file, clear_fsspec_memory_cache):
    p = UPath(tarred_testdir_file, protocol="file")
    t = p.move(UPath("memory:///mytarfile.tar"))
    assert t.protocol == "memory"
    assert t.exists()
    yield t.as_uri()


class TestChainedTarPath(TestTarPath):

    @pytest.fixture(autouse=True)
    def path(self, tarred_testdir_file_in_memory):
        self.path = UPath("tar://::memory:///mytarfile.tar")


@pytest.mark.parametrize("prefix", [".", "./."])
def test_tar_dot_root(tmp_path, prefix):
    # tar -cf archive.tar . stores paths as ./folder/file.
    source = tmp_path / "source"
    (source / "folder").mkdir(parents=True)
    (source / "folder" / "file").write_bytes(b"nested")
    (source / "top").write_bytes(b"root")
    archive = tmp_path / "archive.tar"
    with tarfile.open(archive, "w") as tar:
        tar.add(source, arcname=prefix)

    root = UPath("tar://", fo=str(archive))
    assert {p.name for p in root.iterdir()} == {"folder", "top"}
    for top_down in (True, False):
        assert {
            name: (parent / name).read_bytes()
            for parent, _, files in root.walk(top_down=top_down)
            for name in files
        } == {"top": b"root", "file": b"nested"}

    target = tmp_path / "copy"
    root.copy(target)
    assert (target / "folder" / "file").read_bytes() == b"nested"
    assert (target / "top").read_bytes() == b"root"


def test_tar_dot_join_must_advance(tmp_path, monkeypatch):
    class DotTarPath(TarPath):
        joined = False

        def with_segments(self, *segments):
            if segments[-1:] == (".",):
                assert not self.joined, "repeated the same TAR directory"
                self.joined = True
                return self
            return super().with_segments(*segments)

    archive = tmp_path / "archive.tar"
    with tarfile.open(archive, "w") as tar:
        tar.addfile(tarfile.TarInfo("./file"))

    monkeypatch.setattr("upath.core.get_upath_class", lambda protocol: DotTarPath)
    root = UPath("tar://", fo=str(archive))
    if "." in root.fs.ls("", detail=False):
        with pytest.raises(ValueError, match="Cannot safely traverse TAR member"):
            list(root.iterdir())
    else:
        assert [p.name for p in root.iterdir()] == ["file"]


def test_tar_empty_dot_root(tmp_path):
    archive = tmp_path / "archive.tar"
    with tarfile.open(archive, "w") as tar:
        tar.add(tmp_path, arcname=".", recursive=False)

    root = UPath("tar://", fo=str(archive))
    assert list(root.iterdir()) == []
    assert list(root.walk()) == [(root, [], [])]


def test_tar_dot_marker_with_plain_member(tmp_path):
    archive = tmp_path / "archive.tar"
    source = tmp_path / "source"
    source.write_bytes(b"file")
    with tarfile.open(archive, "w") as tar:
        tar.add(tmp_path, arcname=".", recursive=False)
        tar.add(tmp_path, arcname="./folder", recursive=False)
        tar.add(source, arcname="folder/file")

    root = UPath("tar://", fo=str(archive))
    assert [p.name for p in root.iterdir()] == ["folder"]
    target = tmp_path / "copy"
    root.copy(target)
    assert (target / "folder" / "file").read_bytes() == b"file"


@pytest.mark.parametrize("member", ["folder/./file", "./file", "./empty/file"])
def test_tar_mixed_dot_directory(tmp_path, member):
    archive = tmp_path / "archive.tar"
    source = tmp_path / "source"
    source.write_bytes(b"file")
    with tarfile.open(archive, "w") as tar:
        tar.add(source, arcname=member)
        tar.add(tmp_path, arcname="empty", recursive=False)

    root = UPath("tar://", fo=str(archive))
    target = tmp_path / "copy"
    parent = "folder" if member.startswith("folder/") else ""
    dot = f"{parent}/." if parent else "."
    if dot in root.fs.ls(parent, detail=False):
        with pytest.raises(ValueError, match="Cannot safely traverse TAR member"):
            root.copy(target)
    else:
        root.copy(target)
        assert (target / member).read_bytes() == b"file"


def test_tar_missing_archive(tmp_path):
    root = UPath("tar://", fo=str(tmp_path / "missing.tar"))
    with pytest.raises(FileNotFoundError):
        list(root.iterdir())
    assert list(root.walk()) == []
    errors = []
    assert list(root.walk(on_error=errors.append)) == []
    assert len(errors) == 1
    assert isinstance(errors[0], FileNotFoundError)


def test_tar_not_directory_with_dot_member(tmp_path):
    archive = tmp_path / "archive.tar"
    source = tmp_path / "source"
    source.write_bytes(b"file")
    with tarfile.open(archive, "w") as tar:
        tar.add(source, arcname="a")
        tar.add(source, arcname="a/./file")

    path = UPath("tar://", fo=str(archive)) / "a"
    with pytest.raises(NotADirectoryError):
        list(path.iterdir())
    errors = []
    assert list(path.walk(on_error=errors.append)) == []
    assert len(errors) == 1
    assert isinstance(errors[0], NotADirectoryError)
