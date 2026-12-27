from __future__ import annotations

import stat
import warnings
from collections.abc import Callable
from collections.abc import Iterator
from typing import TYPE_CHECKING
from typing import Any
from typing import Self

from upath._stat import UPathStatResult
from upath.core import UnsupportedOperation
from upath.core import UPath
from upath.types import JoinablePathLike
from upath.types import StatResultType

if TYPE_CHECKING:
    from typing import Literal
    from typing import Unpack

    from upath._chain import FSSpecChainParser
    from upath.types.storage_options import TarStorageOptions


__all__ = ["TarPath"]


class TarPath(UPath):
    __slots__ = ()

    if TYPE_CHECKING:

        def __init__(
            self,
            *args: JoinablePathLike,
            protocol: Literal["tar"] | None = ...,
            chain_parser: FSSpecChainParser = ...,
            **storage_options: Unpack[TarStorageOptions],
        ) -> None: ...

    def touch(self, mode: int = 0o666, exist_ok: bool = True) -> None:
        raise UnsupportedOperation

    def mkdir(
        self,
        mode: int = 0o777,
        parents: bool = False,
        exist_ok: bool = False,
        *,
        parent_mode: int | None = None,
    ) -> None:
        raise UnsupportedOperation

    def unlink(self, missing_ok: bool = False) -> None:
        raise UnsupportedOperation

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

    def stat(
        self,
        *,
        follow_symlinks: bool = True,
    ) -> StatResultType:
        if not follow_symlinks:
            warnings.warn(
                f"{type(self).__name__}.stat(follow_symlinks=False):"
                " is currently ignored.",
                UserWarning,
                stacklevel=2,
            )
        info = self.fs.info(self.path).copy()
        # convert mode
        if info["type"] == "directory":
            info["mode"] = stat.S_IFDIR
        elif info["type"] == "file":
            info["mode"] = stat.S_IFREG
        return UPathStatResult.from_info(info)

    def _traversal_root(self) -> Self:
        # Older fsspec versions expose the members of `tar -cf x.tar .`
        # under a literal "." directory, which UPath.iterdir skips.
        root = self
        while True:
            path = root.path.rstrip("/")
            dot = f"{path}/." if path else "."
            if not self.fs.isdir(dot) or self.fs.info(dot)["name"] != dot:
                return root
            if not self.fs.isdir(path):
                return root
            children = self.fs.ls(dot)
            if not children:
                return root
            if self.path or set(self.fs.ls(path, detail=False)) - {path, dot}:
                # A redundant ./folder/ marker can accompany folder/file.
                # Other mixed paths cannot be combined without risking data loss.
                for child in children:
                    name = child["name"]
                    if (
                        child["type"] != "directory"
                        or not (root / name.rsplit("/", 1)[-1]).is_dir()
                        or self.fs.ls(name)
                    ):
                        raise ValueError(f"Cannot safely traverse TAR member {name!r}")
                return root
            root = root / "."
            if root.path.rstrip("/") != dot:
                raise ValueError(f"Cannot safely traverse TAR member {dot!r}")

    def iterdir(self) -> Iterator[Self]:
        yield from super(TarPath, self._traversal_root()).iterdir()

    def walk(
        self,
        top_down: bool = True,
        on_error: Callable[[Exception], Any] | None = None,
        follow_symlinks: bool = False,
    ) -> Iterator[tuple[Self, list[str], list[str]]]:
        # walk rebuilds paths from child names, so it needs the same root.
        try:
            root = self._traversal_root()
        except OSError as error:
            if on_error is not None:
                on_error(error)
            return
        yield from super(TarPath, root).walk(top_down, on_error, follow_symlinks)
