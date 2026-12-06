from __future__ import annotations

import re
from collections.abc import Iterator
from collections.abc import Sequence
from typing import TYPE_CHECKING
from typing import Self
from urllib.parse import quote_plus

from fsspec import __version__ as fsspec_version

from upath._protocol import get_upath_protocol
from upath.core import UnsupportedOperation
from upath.core import UPath
from upath.types import JoinablePathLike

if TYPE_CHECKING:
    from typing import Literal
    from typing import Unpack

    from upath._chain import FSSpecChainParser
    from upath.types.storage_options import DataStorageOptions

__all__ = ["DataPath"]

# i.e. "2026.9.0.post4+g1a2b3c" -> (2026, 9, 0, 4), sorts after (2026, 9, 0)
_FSSPEC_VERSION = tuple(
    int(x) for x in re.findall(r"\d+", fsspec_version.partition("+")[0])
)


def _strip_data_protocol(path: str) -> str:
    # DataFileSystem._strip_protocol() of fsspec>=2026.6.0 (fsspec#2037)
    if path.startswith("data://"):
        return path[7:]
    return path.removeprefix("data:")


if _FSSPEC_VERSION <= (2026, 9, 0):
    from fsspec.implementations.data import DataFileSystem
    from fsspec.utils import stringify_path

    class _DataFileSystem(DataFileSystem):
        if _FSSPEC_VERSION < (2026, 6, 0):

            @classmethod
            def _strip_protocol(cls, path):
                # backport of fsspec/filesystem_spec#2037
                if isinstance(path, list):
                    return [cls._strip_protocol(p) for p in path]
                return _strip_data_protocol(stringify_path(path))

        def info(self, path, **kwargs):
            # backport of fsspec/filesystem_spec#2175
            path = self._strip_protocol(path)
            pref, name = path.split(",", 1)
            data = self.cat_file(path)
            mime = pref.split(";", 1)[0]
            return {"name": name, "size": len(data), "type": "file", "mimetype": mime}


class DataPath(UPath):
    __slots__ = ()

    if TYPE_CHECKING:

        def __init__(
            self,
            *args: JoinablePathLike,
            protocol: Literal["data"] | None = ...,
            chain_parser: FSSpecChainParser = ...,
            **storage_options: Unpack[DataStorageOptions],
        ) -> None: ...

    if _FSSPEC_VERSION <= (2026, 9, 0):

        @classmethod
        def _fs_factory(cls, urlpath, protocol, storage_options):
            return _DataFileSystem(**storage_options)

    if _FSSPEC_VERSION < (2026, 6, 0):

        @property
        def path(self) -> str:
            # fsspec's DataFileSystem keeps "data:" and strips trailing slashes,
            # so strip the url like fsspec>=2026.6.0 if its class parsed it
            try:
                (urlpath,) = self._raw_urlpaths
            except ValueError:
                return super().path
            return _strip_data_protocol(str(urlpath))

    @property
    def parts(self) -> Sequence[str]:
        return (self.path,)

    def __str__(self) -> str:
        return f"data:{self.path}"

    def with_segments(self, *pathsegments: JoinablePathLike) -> Self:
        try:
            (segment,) = pathsegments
        except ValueError:
            raise UnsupportedOperation("join not supported by DataPath")
        if get_upath_protocol(segment) not in {"data", ""}:
            raise ValueError(f"requires a data URI, got: {segment!r}")
        return type(self)(segment, protocol="data", **self.storage_options)

    @property
    def name(self) -> str:
        return quote_plus(self.path)

    @property
    def stem(self) -> str:
        return quote_plus(self.path)

    @property
    def suffix(self) -> str:
        return ""

    @property
    def suffixes(self) -> list[str]:
        return []

    def with_name(self, name: str) -> Self:
        raise UnsupportedOperation("with_name not supported by DataPath")

    def with_suffix(self, suffix: str) -> Self:
        raise UnsupportedOperation("with_suffix not supported by DataPath")

    def with_stem(self, stem: str) -> Self:
        raise UnsupportedOperation("with_stem not supported by DataPath")

    @property
    def parent(self) -> Self:
        return self

    @property
    def parents(self) -> Sequence[Self]:
        return []

    def full_match(self, pattern, *, case_sensitive: bool | None = None) -> bool:
        return super().full_match(pattern, case_sensitive=case_sensitive)

    def mkdir(
        self,
        mode: int = 0o777,
        parents: bool = False,
        exist_ok: bool = False,
        *,
        parent_mode: int | None = None,
    ) -> None:
        raise FileExistsError(str(self))

    def write_bytes(self, data: bytes) -> int:
        raise UnsupportedOperation("DataPath does not support writing")

    def write_text(
        self,
        data: str,
        encoding: str | None = None,
        errors: str | None = None,
        newline: str | None = None,
    ) -> int:
        raise UnsupportedOperation("DataPath does not support writing")

    def iterdir(self) -> Iterator[Self]:
        raise NotADirectoryError

    def glob(
        self, pattern, *, case_sensitive=None, recurse_symlinks=False
    ) -> Iterator[Self]:
        return iter([])

    def rglob(
        self, pattern, *, case_sensitive=None, recurse_symlinks=False
    ) -> Iterator[Self]:
        return iter([])

    def unlink(self, missing_ok: bool = False) -> None:
        raise UnsupportedOperation
