"""tests for fsspec behavior that universal_pathlib relies on"""

from fsspec.implementations.local import LocalFileSystem
from fsspec.implementations.memory import MemoryFileSystem


def test_glob_double_star_matches_top_level():
    # UPath.glob() and UPath.rglob() rely on "**/" matching zero directories
    fs = type("_M", (MemoryFileSystem,), {"store": {}, "pseudo_dirs": [""]})()
    fs.touch("a.txt")
    fs.touch("f/b.txt")
    assert sorted(fs.glob("**/*.txt")) == ["/a.txt", "/f/b.txt"]


def test_local_ls_on_file_returns_the_file(tmp_path):
    # ls() on a file doesn't raise NotADirectoryError, so UPath.iterdir()
    # needs to check isdir() before listing
    path = str(tmp_path.joinpath("file.txt"))
    open(path, "w").close()
    fs = LocalFileSystem()
    assert fs.ls(path, detail=False) == [fs.info(path)["name"]]
    assert not fs.isdir(path)
