import sys

import pytest

BASE_URL = "https://raw.githubusercontent.com/python/cpython/{}/{}"

# current origin of pathlib tests:
TEST_FILES = {
    "test_pathlib_311.py": (
        "846a23d0b8f08e62a90682c51ce01301eb923f2e",
        "Lib/test/test_pathlib.py",
    ),
    "test_pathlib_312.py": (
        "97a6a418167f1c8bbb014fab813e440b88cf2221",  # 3.12.0b4
        "Lib/test/test_pathlib.py",
    ),
    "test_pathlib_313.py": (
        "cbc944f4bc59639a444dd971c737788ba2283a91",  # v3.13.16
        "Lib/test/test_pathlib/test_pathlib.py",
    ),
    "_test_pathlib_abc_313.py": (
        "cbc944f4bc59639a444dd971c737788ba2283a91",  # v3.13.16
        "Lib/test/test_pathlib/test_pathlib_abc.py",
    ),
    "test_pathlib_314.py": (
        "8e6e75d9102e39bed2a2b279203a396741180f12",  # v3.14.8
        "Lib/test/test_pathlib/test_pathlib.py",
    ),
    "test_pathlib_315.py": (
        "d220409a13b77de7a6c30abe16ea90db01528edc",  # v3.15.0
        "Lib/test/test_pathlib/test_pathlib.py",
    ),
}


def pytest_ignore_collect(collection_path):
    """prevents pathlib tests from other python version than the current to be collected

    (otherwise we see a lot of skipped tests in the pytest output)
    """
    v2 = sys.version_info[:2]
    return {
        "test_pathlib_311.py": v2 != (3, 11),
        "test_pathlib_312.py": v2 != (3, 12),
        "test_pathlib_313.py": v2 != (3, 13),
        "test_pathlib_314.py": v2 != (3, 14),
        "test_pathlib_315.py": v2 != (3, 15),
    }.get(collection_path.name, False)


def pytest_collection_modifyitems(config, items):
    """mark all tests in this folder as pathlib tests"""
    for item in items:
        item.add_marker(pytest.mark.pathlib)
