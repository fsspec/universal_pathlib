from __future__ import annotations

from glob import has_magic
from typing import TYPE_CHECKING
from typing import Any

from upath.core import UnsupportedOperation
from upath.core import UPath
from upath.types import JoinablePathLike

if TYPE_CHECKING:
    from typing import Literal
    from typing import Unpack

    from upath._chain import FSSpecChainParser
    from upath.types.storage_options import MemoryStorageOptions

__all__ = ["MemoryPath"]


class MemoryPath(UPath):
    __slots__ = ()

    if TYPE_CHECKING:

        def __init__(
            self,
            *args: JoinablePathLike,
            protocol: Literal["memory"] | None = ...,
            chain_parser: FSSpecChainParser = ...,
            **storage_options: Unpack[MemoryStorageOptions],
        ) -> None: ...

    def _remove(self, *, recursive: bool) -> None:
        # MemoryFileSystem.rm expands globs even for a single path.
        if not has_magic(self.path):
            return super()._remove(recursive=recursive)
        if not recursive:
            return self.fs.rm_file(self.path)
        # Implicit directories disappear when their last child is removed.
        for entry in reversed(self.fs.find(self.path, withdirs=True)):
            if self.fs.isfile(entry):
                self.fs.rm_file(entry)
            elif self.fs.isdir(entry):
                self.fs.rmdir(entry)

    def _rename(self, target: UPath, **kwargs: Any) -> None:
        # The default fsspec mv expands the source in both copy and rm.
        if not has_magic(self.path):
            return super()._rename(target, **kwargs)
        if self.is_dir() and (
            kwargs.get("recursive") is False or kwargs.get("maxdepth") is not None
        ):
            raise UnsupportedOperation("Cannot partially rename a directory literally")
        target = self.with_segments(target.path)
        if target.is_dir() and self.is_file():
            target = target / self.name
        if self.path != target.path:
            self.move(target)

    @property
    def path(self) -> str:
        path = super().path
        return "/" if path in {"", "."} else path

    def is_absolute(self) -> bool:
        if self._relative_base is None and self.__vfspath__() == "/":
            return True
        return super().is_absolute()

    def __str__(self) -> str:
        s = super().__str__()
        if s.startswith("memory:///"):
            s = s.replace("memory:///", "memory://", 1)
        return s
