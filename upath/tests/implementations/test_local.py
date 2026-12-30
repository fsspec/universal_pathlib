import os
import sys
import warnings
from pathlib import Path

import pytest

from upath import UPath
from upath.implementations.local import LocalPath

from ..cases import BaseTests
from ..utils import OverrideMeta
from ..utils import only_on_windows
from ..utils import overrides_base
from ..utils import skip_on_windows


class TestFSSpecLocal(BaseTests, metaclass=OverrideMeta):
    @pytest.fixture(autouse=True)
    def path(self, local_testdir):
        path = f"file://{local_testdir}"
        self.path = UPath(path)

    @overrides_base
    def test_is_correct_class(self):
        assert isinstance(self.path, LocalPath)

    @overrides_base
    def test_cwd(self):
        # .cwd() is implemented for local filesystems
        cwd = type(self.path).cwd()
        assert isinstance(cwd, LocalPath)
        assert cwd.path == Path.cwd().as_posix()

    @overrides_base
    def test_home(self):
        # .home() is implemented for local filesystems
        cwd = type(self.path).home()
        assert isinstance(cwd, LocalPath)
        assert cwd.path == Path.home().as_posix()

    @overrides_base
    def test_chmod(self):
        # .chmod() works for local filesystems
        self.path.joinpath("file1.txt").chmod(777)


class TestRayIOFSSpecLocal(TestFSSpecLocal):
    @pytest.fixture(autouse=True)
    def path(self, local_testdir):
        path = f"local://{local_testdir}"
        self.path = UPath(path)


@pytest.mark.parametrize("name", ["file.txt", "a b#%é?.txt"])
def test_local_from_uri_roundtrip(tmp_path, name):
    pth = UPath(tmp_path).joinpath(name)
    uri = pth.as_uri()
    assert type(pth).from_uri(uri) == pth
    assert type(type(pth).from_uri(uri)) is type(pth)


@pytest.mark.parametrize("uri", ["s3://bucket/file.txt", "file:relative/file.txt"])
def test_local_from_uri_invalid(uri):
    with pytest.raises(ValueError):
        type(UPath(".")).from_uri(uri)


@only_on_windows
@pytest.mark.parametrize(
    "uri", ["file://server/share/file.txt", "file:////server/share/file.txt"]
)
def test_local_from_uri_unc_paths(uri):
    # https://github.com/fsspec/universal_pathlib/issues/557
    from upath.implementations.local import WindowsUPath

    pth = WindowsUPath.from_uri(uri)
    assert pth == WindowsUPath(r"\\server\share\file.txt")
    assert WindowsUPath.from_uri(pth.as_uri()) == pth


@pytest.mark.parametrize(
    "protocol,path",
    [
        (None, "/tmp/somefile.txt"),
        ("file", "file:///tmp/somefile.txt"),
        ("local", "local:///tmp/somefile.txt"),
    ],
)
def test_local_paths_are_pathlike(protocol, path):
    assert isinstance(UPath(path, protocol=protocol), os.PathLike)


@skip_on_windows
def test_local_mkdir_parent_mode(tmp_path):
    umask = os.umask(0)
    try:
        pth = UPath(tmp_path).joinpath("a", "b", "c")
        pth.mkdir(mode=0o700, parents=True, parent_mode=0o750)
    finally:
        os.umask(umask)
    assert pth.stat().st_mode & 0o777 == 0o700
    assert pth.parent.stat().st_mode & 0o777 == 0o750
    assert pth.parent.parent.stat().st_mode & 0o777 == 0o750


def test_local_is_reserved():
    pth = UPath("file.txt")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        assert pth.is_reserved() is False
    if sys.version_info >= (3, 13):
        with pytest.warns(DeprecationWarning):
            pth.is_reserved()


def test_file_rename_into_existing_dir_warns(tmp_path):
    root = UPath(tmp_path.resolve().as_uri())
    src = root / "source.txt"
    dst = root / "destination"
    src.write_text("payload")
    dst.mkdir()

    with pytest.warns(FutureWarning, match="existing directory"):
        returned = src.rename(dst)

    assert returned == dst
    assert not src.exists()
    assert (dst / "source.txt").read_text() == "payload"


def test_file_rename_into_existing_dir_str_target_warns(tmp_path):
    root = UPath(tmp_path.resolve().as_uri())
    src = root / "source.txt"
    dst = root / "destination"
    src.write_text("payload")
    dst.mkdir()

    with pytest.warns(FutureWarning, match="existing directory"):
        returned = src.rename(str(dst))

    assert returned == dst
    assert not src.exists()
    assert (dst / "source.txt").read_text() == "payload"


def test_file_rename_dir_into_existing_dir_warns(tmp_path):
    root = UPath(tmp_path.resolve().as_uri())
    src = root / "source_dir"
    dst = root / "destination"
    src.mkdir()
    (src / "a.txt").write_text("a")
    dst.mkdir()

    with pytest.warns(FutureWarning, match="existing directory"):
        returned = src.rename(dst)

    assert returned == dst
    assert not src.exists()
    assert (dst / "source_dir" / "a.txt").read_text() == "a"


def test_file_rename_non_dir_target_does_not_warn(tmp_path):
    root = UPath(tmp_path.resolve().as_uri())
    src = root / "source.txt"
    dst = root / "renamed.txt"
    src.write_text("payload")

    with warnings.catch_warnings():
        warnings.simplefilter("error", FutureWarning)
        returned = src.rename(dst)

    assert returned == dst
    assert dst.read_text() == "payload"


def test_file_rename_into_existing_file_does_not_warn(tmp_path):
    root = UPath(tmp_path.resolve().as_uri())
    src = root / "source.txt"
    dst = root / "existing.txt"
    src.write_text("new")
    dst.write_text("old")

    with warnings.catch_warnings():
        warnings.simplefilter("error", FutureWarning)
        returned = src.rename(dst)

    assert returned == dst
    assert not src.exists()
    assert dst.read_text() == "new"


def test_file_rename_dir_to_same_dir_does_not_warn(tmp_path, monkeypatch):
    resolved_tmp = tmp_path.resolve()
    root = UPath(resolved_tmp.as_uri())
    target = root / "same_dir"
    target.mkdir()
    dotdot_source = root / "same_dir" / ".." / "same_dir"
    monkeypatch.chdir(resolved_tmp)

    with warnings.catch_warnings():
        warnings.simplefilter("error", FutureWarning)
        assert target.rename(target) == target
        returned = target.rename("same_dir")
        assert returned.resolve() == target.resolve()
        returned_dotdot = dotdot_source.rename(target)
        assert returned_dotdot == target


def test_file_rename_missing_source_into_existing_dir_does_not_warn(tmp_path):
    root = UPath(tmp_path.resolve().as_uri())
    src = root / "missing.txt"
    dst = root / "destination"
    dst.mkdir()

    with warnings.catch_warnings():
        warnings.simplefilter("error", FutureWarning)
        with pytest.raises(FileNotFoundError):
            src.rename(dst)


def test_file_rename_ignores_oserror_during_target_is_dir_check(tmp_path, monkeypatch):
    root = UPath(tmp_path.resolve().as_uri())
    src = root / "source.txt"
    dst = root / "renamed.txt"
    src.write_text("payload")

    def raise_permission_error(self, *, follow_symlinks=True):
        raise PermissionError("access denied")

    monkeypatch.setattr(type(dst), "is_dir", raise_permission_error)

    with warnings.catch_warnings():
        warnings.simplefilter("error", FutureWarning)
        returned = src.rename(dst)

    assert returned == dst
    assert dst.read_text() == "payload"
