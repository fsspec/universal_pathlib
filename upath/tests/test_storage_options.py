from __future__ import annotations

import json
import pickle
from collections.abc import Mapping

import pytest

from upath import StorageOptions
from upath import UPath


def test_storage_options_mapping_interface_and_immutability():
    p = UPath("memory://bucket/file.txt", anon=True, timeout=30)
    so = p.storage_options
    assert isinstance(so, StorageOptions)
    assert isinstance(so, Mapping)
    assert so["anon"] is True
    assert so["timeout"] == 30
    assert len(so) == 2
    assert "anon" in so
    assert list(so) == ["anon", "timeout"]
    assert so == {"anon": True, "timeout": 30}
    assert {"anon": True, "timeout": 30} == so
    assert (so | {"extra": 1}) == {"anon": True, "timeout": 30, "extra": 1}
    assert ({"extra": 1} | so) == {"extra": 1, "anon": True, "timeout": 30}
    assert so.copy() == {"anon": True, "timeout": 30}
    assert isinstance(so.copy(), dict)

    with pytest.raises(TypeError):
        so["anon"] = False  # type: ignore[index]

    roundtripped = pickle.loads(pickle.dumps(so))
    assert roundtripped == so


def test_storage_options_repr():
    empty = StorageOptions()
    assert repr(empty) == "StorageOptions({})"
    populated = StorageOptions(
        {"anon": True, "client_kwargs": {"region_name": "us-east-1"}}
    )
    text = repr(populated)
    assert text.startswith("StorageOptions(")
    assert "'anon': True" in text
    assert "'region_name': 'us-east-1'" in text


def test_to_unchained_chained_urlpath():
    p = UPath(
        "zip://inner.txt::file:///tmp/archive.zip",
        zip={"some": "option"},
        file={"another": "option"},
    )
    assert p.storage_options.to_unchained() == {
        "zip": {"some": "option"},
        "file": {"another": "option"},
    }


def test_to_unchained_deep_chain_and_single_protocol():
    p = UPath(
        "simplecache::zip://inner.txt::memory:///archive.zip",
        simplecache={"cache_storage": "/tmp/cache"},
        zip={"mode": "r"},
        memory={"skip_instance_cache": True},
    )
    assert p.storage_options.to_unchained() == {
        "simplecache": {"cache_storage": "/tmp/cache"},
        "zip": {"mode": "r"},
        "memory": {"skip_instance_cache": True},
    }

    single = UPath("memory://bucket/file.txt", skip_instance_cache=True)
    assert single.storage_options.to_unchained() == {
        "memory": {"skip_instance_cache": True}
    }

    empty_local = StorageOptions({}, protocol="")
    assert empty_local.to_unchained() == {}


def test_to_object_store_s3():
    so = StorageOptions(
        {
            "anon": True,
            "key": "AKIA123",
            "secret": "SECRET",
            "token": "SESSION",
            "profile": "dev",
            "requester_pays": True,
            "use_ssl": False,
            "client_kwargs": {
                "region_name": "us-west-2",
                "endpoint_url": "http://localhost:9000",
            },
            "config_kwargs": {
                "signature_version": "unsigned",
                "s3": {"addressing_style": "virtual"},
            },
        },
        protocol="s3",
    )
    assert so.to_object_store() == {
        "aws_skip_signature": "true",
        "aws_access_key_id": "AKIA123",
        "aws_secret_access_key": "SECRET",
        "aws_session_token": "SESSION",
        "aws_profile": "dev",
        "aws_endpoint_url": "http://localhost:9000",
        "aws_allow_http": "true",
        "aws_region": "us-west-2",
        "aws_virtual_hosted_style_request": "true",
        "aws_request_payer": "true",
    }


def test_to_object_store_gcs():
    so_anon = StorageOptions(
        {"token": "anon", "endpoint_url": "http://localhost:4443"},
        protocol="gs",
    )
    assert so_anon.to_object_store() == {
        "google_skip_signature": "true",
        "google_base_url": "http://localhost:4443",
        "allow_http": "true",
    }

    sa_dict = {"type": "service_account", "project_id": "demo"}
    so_dict = StorageOptions({"token": sa_dict}, protocol="gcs")
    assert (
        json.loads(so_dict.to_object_store()["google_service_account_key"]) == sa_dict
    )

    so_path = StorageOptions({"token": "/etc/gcp/key.json"}, protocol="gs")
    assert so_path.to_object_store() == {"google_service_account": "/etc/gcp/key.json"}

    so_default = StorageOptions({"token": "google_default"}, protocol="gs")
    assert so_default.to_object_store() == {}


def test_to_object_store_azure():
    so = StorageOptions(
        {
            "account_name": "mystorage",
            "account_key": "KEY==",
            "sas_token": "sv=2022",
            "client_id": "cid",
            "client_secret": "csec",
            "tenant_id": "tid",
            "account_host": "http://127.0.0.1:10000",
            "anon": True,
        },
        protocol="abfs",
    )
    assert so.to_object_store() == {
        "azure_skip_signature": "true",
        "azure_storage_account_name": "mystorage",
        "azure_storage_account_key": "KEY==",
        "azure_storage_sas_key": "sv=2022",
        "azure_storage_client_id": "cid",
        "azure_storage_client_secret": "csec",
        "azure_storage_tenant_id": "tid",
        "azure_storage_endpoint": "http://127.0.0.1:10000",
        "allow_http": "true",
    }


def test_to_object_store_unwraps_chained_and_rejects_unsupported():
    chained = StorageOptions(
        {
            "cache_storage": "/tmp/cache",
            "target_protocol": "s3",
            "target_options": {"anon": True, "endpoint_url": "https://s3.example.com"},
        },
        protocol="simplecache",
    )
    assert chained.to_object_store() == {
        "aws_skip_signature": "true",
        "aws_endpoint_url": "https://s3.example.com",
    }

    with pytest.raises(NotImplementedError, match="ftp"):
        StorageOptions({"host": "example.com"}, protocol="ftp").to_object_store()
