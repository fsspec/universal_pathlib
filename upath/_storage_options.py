"""Read-only StorageOptions mapping with fsspec unchaining and object_store helpers."""

from __future__ import annotations

import json
from collections.abc import Iterator
from collections.abc import Mapping
from pprint import pformat
from typing import Any

__all__ = ["StorageOptions"]

_S3_PROTOCOLS = frozenset({"s3", "s3a"})
_GCS_PROTOCOLS = frozenset({"gs", "gcs"})
_AZURE_PROTOCOLS = frozenset({"abfs", "abfss", "az", "adl"})
_GCS_TOKEN_MODES = frozenset({"google_default", "cache", "anon", "browser", "cloud"})


def _bool_str(val: Any) -> str:
    return "true" if bool(val) else "false"


def _to_s3_object_store(opts: Mapping[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    if opts.get("anon"):
        out["aws_skip_signature"] = "true"

    key = opts.get("key") if opts.get("key") is not None else opts.get("username")
    if key is not None:
        out["aws_access_key_id"] = str(key)

    secret = (
        opts.get("secret") if opts.get("secret") is not None else opts.get("password")
    )
    if secret is not None:
        out["aws_secret_access_key"] = str(secret)

    if opts.get("token") is not None:
        out["aws_session_token"] = str(opts["token"])

    if opts.get("profile") is not None:
        out["aws_profile"] = str(opts["profile"])

    client_kwargs = opts.get("client_kwargs") or {}
    if not isinstance(client_kwargs, Mapping):
        client_kwargs = {}

    endpoint_url = opts.get("endpoint_url") or client_kwargs.get("endpoint_url")
    if endpoint_url is not None:
        endpoint_str = str(endpoint_url)
        out["aws_endpoint_url"] = endpoint_str
        if endpoint_str.startswith("http://"):
            out["aws_allow_http"] = "true"

    if opts.get("use_ssl") is False:
        out["aws_allow_http"] = "true"

    region = client_kwargs.get("region_name")
    if region is not None:
        out["aws_region"] = str(region)

    config_kwargs = opts.get("config_kwargs") or {}
    if isinstance(config_kwargs, Mapping):
        sig_ver = config_kwargs.get("signature_version")
        if sig_ver == "unsigned" or (
            hasattr(sig_ver, "__name__") and str(sig_ver) == "unsigned"
        ):
            out["aws_skip_signature"] = "true"
        s3_cfg = config_kwargs.get("s3")
        if isinstance(s3_cfg, Mapping) and s3_cfg.get("addressing_style") == "virtual":
            out["aws_virtual_hosted_style_request"] = "true"

    if opts.get("requester_pays"):
        out["aws_request_payer"] = "true"

    return out


def _to_gcs_object_store(opts: Mapping[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    token = opts.get("token")
    if token == "anon":
        out["google_skip_signature"] = "true"
    elif isinstance(token, Mapping):
        out["google_service_account_key"] = json.dumps(dict(token))
    elif isinstance(token, str) and token not in _GCS_TOKEN_MODES:
        out["google_service_account"] = token

    endpoint_url = opts.get("endpoint_url")
    if endpoint_url is not None:
        endpoint_str = str(endpoint_url)
        out["google_base_url"] = endpoint_str
        if endpoint_str.startswith("http://"):
            out["allow_http"] = "true"

    return out


def _to_azure_object_store(opts: Mapping[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    if opts.get("anon"):
        out["azure_skip_signature"] = "true"

    direct_map = {
        "account_name": "azure_storage_account_name",
        "account_key": "azure_storage_account_key",
        "sas_token": "azure_storage_sas_key",
        "connection_string": "azure_storage_connection_string",
        "client_id": "azure_storage_client_id",
        "client_secret": "azure_storage_client_secret",
        "tenant_id": "azure_storage_tenant_id",
        "account_host": "azure_storage_endpoint",
    }
    for src_key, dst_key in direct_map.items():
        val = opts.get(src_key)
        if val is not None:
            val_str = str(val)
            out[dst_key] = val_str
            if dst_key == "azure_storage_endpoint" and val_str.startswith("http://"):
                out["allow_http"] = "true"

    if opts.get("use_emulator"):
        out["azure_storage_use_emulator"] = _bool_str(True)

    return out


class StorageOptions(Mapping[str, Any]):
    """Read-only mapping of fsspec storage options with conversion helpers.

    Drop-in replacement for ``types.MappingProxyType`` returned by
    ``UPath.storage_options`` that adds:

    - :meth:`to_unchained` for ``fsspec.open()`` per-protocol option dicts
    - :meth:`to_object_store` for translating ``s3fs`` / ``gcsfs`` / ``adlfs``
      options to Rust ``object_store`` (Polars, Delta-RS, obstore) options
    - Pretty-formatted ``__repr__``
    """

    __slots__ = ("_data", "_protocol")

    def __init__(
        self,
        data: Mapping[str, Any] | None = None,
        *,
        protocol: str | None = None,
    ) -> None:
        self._data: dict[str, Any] = dict(data) if data is not None else {}
        self._protocol: str = protocol or ""

    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def __contains__(self, key: object) -> bool:
        return key in self._data

    def __eq__(self, other: object) -> bool:
        if isinstance(other, StorageOptions):
            return self._data == other._data
        if isinstance(other, Mapping):
            return self._data == dict(other)
        return NotImplemented

    def __or__(self, other: Mapping[str, Any]) -> dict[str, Any]:
        if isinstance(other, Mapping):
            return {**self._data, **other}
        return NotImplemented

    def __ror__(self, other: Mapping[str, Any]) -> dict[str, Any]:
        if isinstance(other, Mapping):
            return {**other, **self._data}
        return NotImplemented

    def __repr__(self) -> str:
        if not self._data:
            return f"{type(self).__name__}({{}})"
        formatted = pformat(self._data, sort_dicts=False)
        return f"{type(self).__name__}({formatted})"

    def copy(self) -> dict[str, Any]:
        """Return a shallow ``dict`` copy of the underlying storage options."""
        return self._data.copy()

    def to_unchained(
        self,
        protocol: str | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Convert nested ``target_protocol``/``target_options`` to per-protocol dicts.

        Returns a mapping suitable for ``fsspec.open()`` on chained URLs, e.g.::

            {"zip": {"some": "option"}, "file": {"another": "option"}}

        Parameters
        ----------
        protocol : str, optional
            Override the top-level protocol name. Defaults to the protocol
            associated with the originating ``UPath`` (or ``"file"`` for local
            paths with an empty protocol).
        """
        cur_proto = self._protocol if protocol is None else protocol
        cur_opts: dict[str, Any] = dict(self._data)

        if not cur_proto and "target_protocol" not in cur_opts:
            if not cur_opts:
                return {}
            cur_proto = "file"

        result: dict[str, dict[str, Any]] = {}
        while True:
            next_proto = cur_opts.pop("target_protocol", None)
            next_opts = cur_opts.pop("target_options", None)
            cur_opts.pop("fo", None)  # codespell:ignore fo
            key = cur_proto or "file"
            result[key] = cur_opts
            if not next_proto:
                break
            cur_proto = str(next_proto)
            cur_opts = dict(next_opts) if isinstance(next_opts, Mapping) else {}

        return result

    def to_object_store(
        self,
        protocol: str | None = None,
    ) -> dict[str, str]:
        """Translate fsspec cloud storage options to Rust ``object_store`` options.

        Supports ``s3``/``s3a`` (``s3fs``), ``gs``/``gcs`` (``gcsfs``), and
        ``abfs``/``abfss``/``az``/``adl`` (``adlfs``). For chained paths
        (e.g. ``simplecache::s3://...``), unwraps to the underlying leaf
        protocol's options automatically.

        Parameters
        ----------
        protocol : str, optional
            Override the protocol used for translation. Defaults to the leaf
            protocol of the originating ``UPath``.
        """
        if protocol is not None:
            leaf_proto = protocol.lower()
            leaf_opts: Mapping[str, Any] = self._data
        else:
            cur_proto = self._protocol
            cur_opts: dict[str, Any] = dict(self._data)
            while "target_protocol" in cur_opts:
                cur_proto = str(cur_opts.pop("target_protocol") or "")
                next_opts = cur_opts.pop("target_options", None)
                cur_opts = dict(next_opts) if isinstance(next_opts, Mapping) else {}
            leaf_proto = cur_proto.lower()
            leaf_opts = cur_opts

        if leaf_proto in _S3_PROTOCOLS:
            return _to_s3_object_store(leaf_opts)
        if leaf_proto in _GCS_PROTOCOLS:
            return _to_gcs_object_store(leaf_opts)
        if leaf_proto in _AZURE_PROTOCOLS:
            return _to_azure_object_store(leaf_opts)
        raise NotImplementedError(
            f"object_store conversion is not supported for protocol {leaf_proto!r}"
        )
