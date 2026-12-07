import pytest

from upath import UPath
from upath._flavour import WrappedFileSystemFlavour
from upath._flavour_sources import flavour_registry
from upath.implementations.xrootd import XRootDPath

from ..cases import BaseTests
from ..utils import OverrideMeta
from ..utils import overrides_base


class TestUPathXRootD(BaseTests, metaclass=OverrideMeta):
    @pytest.fixture(autouse=True, scope="function")
    def path(self, xrootd_fixture):
        self.path = UPath(xrootd_fixture)

    @overrides_base
    def test_is_correct_class(self):
        assert isinstance(self.path, XRootDPath)


@pytest.mark.parametrize(
    "url,path,hostid",
    [
        ("root://localhost//", "/", "localhost"),
        ("root://localhost//data/file.txt", "/data/file.txt", "localhost"),
        ("root://localhost//data/file.txt?a=1", "/data/file.txt?a=1", "localhost"),
        ("root://user:pw@host:1094//data", "/data", "user:pw@host:1094"),
    ],
)
def test_generated_flavour_parses_urls(url, path, hostid):
    # the tests above import fsspec-xrootd, which UPath would then use instead
    flavour = WrappedFileSystemFlavour(flavour_registry["root"])
    assert flavour.strip_protocol(url) == path
    assert flavour.get_kwargs_from_url(url) == {"hostid": hostid}
    assert flavour.unstrip_protocol(path, "root", {"hostid": hostid}) == url
