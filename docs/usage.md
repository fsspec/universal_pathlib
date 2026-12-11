

# Usage Guide

Welcome! This guide will help you get started with Universal Pathlib. If you already know Python's `pathlib`, you'll feel right at home—`UPath` works the same way, but for any filesystem.

## Getting Started

First, import what you need:

```python
from upath import UPath
```

That's it! You're ready to work with files anywhere.

---

## Common Tasks

### How do I work with local files?

UPath behaves just like `pathlib.Path` for local files:

```python
import pathlib
from tempfile import NamedTemporaryFile

# Create a local path
tmp = NamedTemporaryFile()
local_path = UPath(tmp.name)

# It's a regular pathlib object!
assert isinstance(local_path, (pathlib.PosixPath, pathlib.WindowsPath))
```

Want to rely on fsspec for local filesystems too? Pass `protocol="file"`:

```python
local_upath = UPath(local_path, protocol="file")
# Now it uses fsspec backend
assert isinstance(local_upath, UPath)
str(local_upath)
# Result: 'file:///tmp/tmpXXXXXX'
```

!!! warning "`as_uri()` returns an RFC 8089 file URI, not an fsspec urlpath"
    `PosixUPath.as_uri()` and `WindowsUPath.as_uri()` behave exactly like
    `pathlib.Path.as_uri()`: special characters are percent-encoded and UNC paths use
    the URI authority (`file://server/share/file`). fsspec, and therefore
    `UPath("file://...")`, treats everything after `file://` literally as a path.
    So `UPath(local_path.as_uri())` points to a different file if the path contains
    characters like spaces, `#` or `%`, or if it's a UNC path. Use
    `type(local_path).from_uri(uri)` to convert a file URI back to a local path.

### How do I move a file into an existing directory?

Use `source.move_into(directory)` to move a file into a directory and get the
path to the moved file back. Use `source.move(target)` when `target` is the
new filename, not a directory. For a file source, `move()` rejects an existing
directory as its target.

On fsspec-backed paths such as `file://` and `memory://`, `rename()` can move a
file into the destination directory but return the path to the directory rather
than the path to the moved file. Plain local paths use `pathlib` behavior and
reject this rename. Use `move_into()` when you intend to move into a directory,
regardless of backend.

### How do I connect to cloud storage or remote filesystems?

Just use the appropriate URI scheme. UPath will automatically connect to the right filesystem:

```python
# Amazon S3
s3path = UPath("s3://my-bucket/data/file.txt")

# Google Cloud Storage
gcs_path = UPath("gs://my-bucket/data.csv")

# Azure Blob Storage
az_path = UPath("az://container/blob.parquet")

# Hugging Face Hub
hf_path = UPath("hf://datasets/username/dataset-name/data.csv")

# GitHub repositories
gh_path = UPath("github://fsspec:universal_pathlib@main/")
```

You can also pass connection options as keyword arguments:

```python
# GitHub with explicit parameters
ghpath = UPath('github:/', org='fsspec', repo='universal_pathlib', sha='main')
```

Or use the `protocol` keyword argument to select the implementation:

```python
# Using protocol kwarg for S3
s3path = UPath('my-bucket/data/file.txt', protocol='s3')

# Using protocol kwarg for Azure with configuration
azpath = UPath(
    'container/blob.parquet',
    protocol='az',
    account_name='myaccount',
    account_key='mykey'
)
```

### How do I read a file?

Same as regular pathlib—just call `read_text()` or `read_bytes()`:

```python
# Read from GitHub
ghpath = UPath('github://fsspec:universal_pathlib@main/')
readme = ghpath / "README.md"
first_line = readme.read_text().splitlines()[0]
print(first_line)
```

For more control, use `open()`:

```python
s3path = UPath("s3://spacenet-dataset/LICENSE.md", anon=True)
with s3path.open("rt", encoding="utf-8") as f:
    print(f.read(22))
```

### How do I list files in a directory?

Use `iterdir()` to iterate through contents:

```python
s3path = UPath("s3://spacenet-dataset", anon=True)

for item in s3path.iterdir():
    if item.is_file():
        print(item)
        break
```

### How do I work with path components?

All the familiar `pathlib` attributes work:

```python
ghpath = UPath('github://fsspec:universal_pathlib@main/')
readme = ghpath / "README.md"

# Get different parts of the path
print(readme.name)     # "README.md"
print(readme.stem)     # "README"
print(readme.suffix)   # ".md"
print(readme.parent)   # The parent directory

# Get the full path as a string
print(str(readme))

# Get just the path without the scheme
print(readme.path)
```

### How do I join paths?

Use the `/` operator, just like pathlib:

```python
base = UPath("s3://my-bucket")
data_dir = base / "data" / "processed"
csv_file = data_dir / "output.csv"
```

### How do I check if a file exists?

Use `exists()`, `is_file()`, or `is_dir()`:

```python
s3path = UPath("s3://spacenet-dataset/LICENSE.md")

if s3path.exists():
    print("File exists!")

if s3path.is_file():
    print("It's a file!")
```

### How does UPath handle S3 prefixes that don't exist?

S3 prefixes aren't traditional POSIX directories. UPath follows `pathlib` conventions—checking a non-existent path returns `False`:

```python
from upath import UPath

# Non-existent bucket returns False, just like pathlib
fake_path = UPath("s3://bucket-that-doesnt-exist/my-dir/")
print(fake_path.is_dir())
# False
```

This matches standard `pathlib` behavior:

```python
import pathlib

# pathlib also returns False for non-existent paths
assert pathlib.Path('/path/that/does/not/exist').is_dir() is False
assert pathlib.Path('/path/that/does/not/exist').exists() is False
```

!!! warning "Authentication Required"
    If the bucket exists but you lack credentials, an authentication exception will be raised:

    ```python
    # This bucket exists but requires authentication
    s3_path = UPath("s3://my-private-bucket/data/")
    s3_path.is_dir()  # Raises authentication exception
    ```

### Why can `is_file()` and `is_dir()` both return `True`?

On a local filesystem a path is either a file or a directory. Many remote filesystems don't make this distinction, so `is_file()` and `is_dir()` are **not mutually exclusive**:

- **HTTP(S)** has no real directories. A "directory" is an HTML page (for example a server generated index page) with links to other resources. It's a file, because you can read the HTML, and a directory, because you can list the linked resources.
- **Object stores** like S3, GCS or Azure Blob Storage emulate directories via common key prefixes. An object `data` and objects below `data/` can exist at the same time. In that case `data` is both a file and a directory.

```python
from upath import UPath

index = UPath("https://data.lsdb.io/hats/")
index.is_dir()   # True: the index page links to the entries in this "directory"
index.is_file()  # True: the index page itself can be read
```

To write code that works across filesystems:

- Don't infer one from the other: `not path.is_dir()` doesn't imply that `path` is a file, and `not path.is_file()` doesn't imply that it's a directory.
- Ask the question your code actually needs answered. Check `is_dir()` before listing children and `is_file()` before reading content. If your code handles directories and files differently, check `is_dir()` first:

    ```python
    def describe(path: UPath) -> str:
        # directories can also be files on http and object stores
        if path.is_dir():
            return "directory"
        elif path.is_file():
            return "file"
        else:
            return "missing"
    ```

- To traverse a directory tree, use `iterdir()`, `walk()`, `glob()` or `rglob()` and let the filesystem report its children, instead of classifying every path yourself.

### How do I search for files matching a pattern?

Use `glob()` for pattern matching:

```python
s3path = UPath("s3://spacenet-dataset")

# Find all .TIF files in a specific directory
paris_data = s3path / "AOIs" / "AOI_3_Paris"
for tif_file in paris_data.glob("**.TIF"):
    print(tif_file)
    break
```

!!! note "Glob Syntax"
    The glob syntax follows [fsspec conventions](https://filesystem-spec.readthedocs.io/en/latest/api.html#fsspec.spec.AbstractFileSystem.glob), which may differ slightly from pathlib's glob.

### How do I copy or move files between filesystems?

Use `copy()`, `copy_into()`, `move()` and `move_into()`. They work for files and directory trees, within one filesystem and across different filesystems. The target can be a `UPath`, a `pathlib.Path`, or a URI string:

```python
from upath import UPath

source = UPath("memory:///project/report.txt")
source.write_text("hello world")

downloads = UPath("downloads")
downloads.mkdir(exist_ok=True)  # like in pathlib, the target's parent must exist

# copy a file to a local directory
local = source.copy(downloads / "report.txt")
assert local.read_text() == "hello world"

# copy a directory tree recursively
UPath("memory:///project/data/2024/january.csv").write_text("a,b\n1,2\n")
UPath("memory:///project/data").copy(downloads / "data")
assert (downloads / "data" / "2024" / "january.csv").exists()

# copy into an existing directory, keeping the name
source.copy_into(downloads / "data")
assert (downloads / "data" / "report.txt").exists()

# move a file to another filesystem, the source is removed afterwards
local.move(UPath("memory:///archive/report.txt"))
assert not local.exists()
```

Copying between different filesystems streams the data through your Python process, so it works for any combination of filesystems, for example `UPath("data.csv").copy(UPath("s3://my-bucket/data.csv"))`. For large transfers between the local filesystem and a remote filesystem, the fsspec methods `path.fs.put()` and `path.fs.get()` can be faster.

---

## Advanced Usage

### How do I pass credentials or configuration?

Pass them as keyword arguments when creating the path:

```python
# S3 with custom endpoint and credentials
s3_path = UPath(
    "s3://my-bucket/file.txt",
    endpoint_url="https://s3.custom-domain.com",
    key="ACCESS_KEY",
    secret="SECRET_KEY"
)

# S3-compatible storage with the endpoint in the url
# (equivalent to the example above)
s3_path = UPath(
    "s3+https://s3.custom-domain.com/my-bucket/file.txt",
    key="ACCESS_KEY",
    secret="SECRET_KEY"
)

# Anonymous access to public buckets
public_s3 = UPath("s3://spacenet-dataset", anon=True)
```

These keyword arguments are called **storage options**. UPath passes them to the fsspec filesystem class (here `s3fs.S3FileSystem`), so check the documentation of your filesystem implementation for the supported options.

### What's the difference between storage options and `open()` keyword arguments?

There are two places to pass fsspec options, and they are not interchangeable:

- **Storage options** are keyword arguments of the `UPath` constructor. They configure the *filesystem*: credentials, endpoints, and filesystem-wide defaults like `default_cache_type` or `default_block_size` for s3fs.
- **`open()` keyword arguments** configure a *single file object*. `UPath.open()` passes additional keyword arguments to the `open()` method of the fsspec filesystem, which forwards them to its file implementation. Examples are `block_size`, `cache_type` or `cache_options`.

```python
from upath import UPath

# configure a single file object via open()
path = UPath("s3://my-bucket/large-file.bin", anon=True)
with path.open("rb", cache_type="first", block_size=2**20) as f:
    header = f.read(1024)

# configure the default for all files via a storage option
path = UPath("s3://my-bucket/large-file.bin", anon=True, default_cache_type="first")
with path.open("rb") as f:
    header = f.read(1024)
```

!!! warning "File options are not storage options"
    `UPath("s3://my-bucket/file.bin", cache_type="first")` passes `cache_type` to `S3FileSystem`, which fails as soon as the filesystem is used with `TypeError: AioSession.__init__() got an unexpected keyword argument 'cache_type'`.

### How do I get precise types from my type checker?

`UPath(...)` returns the implementation registered for the detected protocol at
runtime, but a type checker can't look inside a URI string. If you pass a literal
`protocol` keyword argument, type checkers like mypy, pyright and ty narrow the
return type to the matching implementation:

```python
from upath import UPath
from upath.implementations.cloud import S3Path
from upath.registry import get_upath_class

p0 = UPath("s3://my-bucket/file.txt")  # inferred as UPath
p1 = UPath("my-bucket/file.txt", protocol="s3")  # inferred as S3Path

# to get storage option autocompletion and type checks, use the
# implementation class directly or look it up via the registry
p2 = S3Path("s3://my-bucket/file.txt", anon=True)
p3 = get_upath_class("s3")("s3://my-bucket/file.txt", anon=True)
```

### How do I access the underlying filesystem?

UPath gives you access to the fsspec filesystem when you need lower-level control:

```python
path = UPath("s3://my-bucket/file.txt")

# Access the filesystem object
fs = path.fs

# Get the path string for use with fsspec
path_str = path.path

# Get storage options
options = path.storage_options

# Use fsspec directly if needed
with fs.open(path_str, 'rb') as f:
    data = f.read()
```

### How do I use an existing fsspec filesystem instance?

`UPath` can't be created from a filesystem instance, and there's no `fs=` keyword argument. All keyword arguments are storage options and get passed to the filesystem class, so `UPath(..., fs=my_fs)` doesn't do what you'd expect. For example, for S3 it fails as soon as the filesystem is used with `TypeError: AioSession.__init__() got an unexpected keyword argument 'fs'`.

Instead, pass the storage options of your filesystem instance:

```python
import fsspec
from upath import UPath

fs = fsspec.filesystem("s3", anon=True, endpoint_url="https://s3.example.com")

path = UPath("s3://my-bucket/data.csv", **fs.storage_options)
assert path.storage_options == {"anon": True, "endpoint_url": "https://s3.example.com"}
```

fsspec caches filesystem instances by their storage options, so `path.fs` is usually the same instance as `fs`.

### How do I pass storage options to fsspec, polars, or other libraries?

`path.storage_options` returns a read-only `StorageOptions` mapping. It can be
unpacked like a `dict`, and it provides conversion methods for libraries that
expect storage options in a different format. Values that look like credentials
are redacted in its `repr`:

```python
from upath import UPath

path = UPath("s3://my-bucket/file.txt", key="KEY", secret="SECRET")

path.storage_options
# StorageOptions({'key': '***', 'secret': '***'}, protocol='s3')
dict(path.storage_options)
# {'key': 'KEY', 'secret': 'SECRET'}
```

**fsspec.open with chained urlpaths:** `fsspec.open()` and `fsspec.core.url_to_fs()`
expect the options of every filesystem in a chained urlpath under the corresponding
protocol key. Use `to_unchained()` to get them in this format:

```python
import fsspec
from upath import UPath

path = UPath("zip://data.csv::s3://bucket/archive.zip", s3={"anon": True})

path.storage_options.to_unchained()
# {'s3': {'anon': True}}

with fsspec.open(str(path), "rb", **path.storage_options.to_unchained()) as f:
    data = f.read()
```

**polars and other object_store based tools:** Polars (and other tools built on
the rust [object_store](https://docs.rs/object_store/) crate, like `obstore` or
`deltalake`) use different configuration keys than `s3fs`, `gcsfs`, and `adlfs`.
Use `to_object_store()` to translate the storage options of `s3://`, `gs://`, and
`az://` paths:

```python
import polars as pl
from upath import UPath

path = UPath(
    "s3://my-bucket/data.parquet",
    key="ACCESS_KEY_ID",
    secret="SECRET_ACCESS_KEY",
    client_kwargs={"region_name": "eu-central-1"},
)

path.storage_options.to_object_store()
# {'aws_access_key_id': 'ACCESS_KEY_ID',
#  'aws_secret_access_key': 'SECRET_ACCESS_KEY',
#  'aws_region': 'eu-central-1'}

df = pl.read_parquet(
    path.as_uri(),
    storage_options=path.storage_options.to_object_store(),
)
```

`to_object_store()` raises a `ValueError` for storage options it can't translate
unambiguously (for example `profile` or `client_kwargs={"verify": False}` for s3).
Pass `strict=False` to skip them with a warning instead. Options that only
configure fsspec's caching behavior (like `use_listings_cache`) are dropped.

### How do I store a path together with its storage options?

A resource on an fsspec filesystem is defined by three pieces of information: the `protocol`, the `storage_options` and the `path`. The string representation (`str(path)` or `path.as_uri()`) only contains the protocol and the path. Storage options like credentials, endpoints or account names are not part of it, and in general they can't be encoded in a URL without ambiguity.

To persist a path, store all three and recreate the UPath from them:

```python
from upath import UPath

path = UPath("s3://my-bucket/data.csv", endpoint_url="https://s3.example.com", anon=True)

record = {
    "protocol": path.protocol,
    "path": path.path,
    "storage_options": dict(path.storage_options),
}

restored = UPath(record["path"], protocol=record["protocol"], **record["storage_options"])
assert restored == path
assert restored.storage_options == path.storage_options
```

UPath instances can also be pickled, and if you use [pydantic](https://docs.pydantic.dev/), UPath fields serialize to the same structure:

```python
from pydantic import BaseModel

class Config(BaseModel):
    data: UPath

config = Config(data=path)
print(config.model_dump_json())
# {"data":{"path":"my-bucket/data.csv","protocol":"s3","storage_options":{"endpoint_url":"https://s3.example.com","anon":true}}}
assert Config.model_validate_json(config.model_dump_json()).data == path
```

!!! warning "Storage options can contain secrets"
    Credentials are storage options too. Be careful where you store or log them.

### How do I create a custom UPath for a new filesystem?

Let's say you have an fsspec filesystem with protocol `myproto` and the default
implementation does not correctly work for `.is_dir()`. You can then subclass
`UPath` and register your implementation:

```python
from upath import UPath
from upath.registry import register_implementation

class MyCustomPath(UPath):

    # fix specific methods if the filesystem is a bit non-standard
    def is_dir(self, *, follow_symlinks=True):
        # some special way to check if it's a dir
        is_dir = ...
        return is_dir

# Register for your protocol
register_implementation("myproto", MyCustomPath)

# Now it works!
my_path = UPath("myproto://server/path")
```

!!! warning "A UPath subclass needs an fsspec filesystem"
    A UPath implementation doesn't access the storage on its own. All filesystem methods delegate to `self.fs`, the fsspec filesystem registered for the protocol, and the fsspec filesystem class also defines how URIs of the protocol are parsed. Without a registered fsspec filesystem, path parsing falls back to a generic implementation, and every method using the filesystem raises `ValueError: Protocol not known: myproto`.

If you need a new protocol that behaves like an existing filesystem, subclass the fsspec filesystem and the matching UPath implementation, and register both. For example, an in-memory `untitled://` protocol, separate from `memory://`:

```python
from fsspec.implementations.memory import MemoryFileSystem
from fsspec.registry import register_implementation as fsspec_register_implementation

from upath import UPath
from upath.implementations.memory import MemoryPath
from upath.registry import register_implementation as upath_register_implementation


class UntitledFileSystem(MemoryFileSystem):
    store = {}  # don't share the store with the memory filesystem
    pseudo_dirs = [""]
    protocol = "untitled"
    root_marker = "/"

    @classmethod
    def _strip_protocol(cls, path):
        if path.startswith("untitled://"):
            path = path[len("untitled://") :]
        return super()._strip_protocol(path)


class UntitledPath(MemoryPath):
    pass


fsspec_register_implementation("untitled", UntitledFileSystem)
upath_register_implementation("untitled", UntitledPath)

path = UPath("untitled:///notes/todo.txt")
assert isinstance(path, UntitledPath)
assert isinstance(path.fs, UntitledFileSystem)

path.write_text("write docs")
assert path.read_text() == "write docs"
assert not UPath("memory:///notes/todo.txt").exists()
```

!!! note "don't extend the API in your subclass"

    You should not extend the API in your UPath subclass.
    If you want to add new methods please use `upath.extensions.ProxyUPath` as a base class

### How do I add custom methods to UPath?

If you need to add domain-specific methods (like `.download()` or `.upload()`), use `ProxyUPath` instead of subclassing `UPath` directly:

```python
from upath import UPath
from upath.extensions import ProxyUPath

class MyCustomPath(ProxyUPath):
    """A path with extra convenience methods."""

    def download(self, local_path):
        """Download this remote file to a local path."""
        local = UPath(local_path)
        local.write_bytes(self.read_bytes())
        return local

    def get_metadata(self):
        """Get custom metadata for this file."""
        stat = self.stat()
        return {
            'size': stat.st_size,
            'modified': stat.st_mtime,
            'name': self.name,
        }

# Use it like a regular UPath
path = MyCustomPath("s3://my-bucket/data.csv", anon=True)

# Access standard UPath methods
print(path.exists())
print(path.name)

# Use your custom methods
metadata = path.get_metadata()
path.download("/tmp/data.csv")
```

The key difference: `ProxyUPath` wraps a `UPath` instance and delegates to it, while keeping your custom methods separate from the core pathlib API.

If your methods only work with some filesystems, set `supported_protocols = ("s3", "gcs")` on your class. Creating an instance for any other protocol then raises a `TypeError`. See [Extensions](api/extensions.md#restricting-supported-protocols) for details.

!!! note "Replaces `_protocol_dispatch = False`"
    Subclassing `UPath` and setting `_protocol_dispatch = False` to get your class for all protocols is deprecated. Subclass `ProxyUPath` instead, see the [migration guide](migration.md#extending-upath-via-_protocol_dispatchfalse).

---

## Supported Filesystems

Universal Pathlib works with any [fsspec](https://filesystem-spec.readthedocs.io/) filesystem. Here are some popular ones:

| Protocol | Filesystem | Install Package |
|----------|-----------|-----------------|
| `file://` | Local files | _(built-in)_ |
| `s3://` | Amazon S3 | `s3fs` |
| `gs://`, `gcs://` | Google Cloud Storage | `gcsfs` |
| `az://`, `abfs://` | Azure Blob Storage | `adlfs` |
| `hf://` | Hugging Face Hub | `huggingface_hub` |
| `github://` | GitHub | _(built-in)_ |
| `http://`, `https://` | HTTP(S) | _(built-in)_ |
| `ssh://`, `sftp://` | SSH/SFTP | `paramiko` |
| `hdfs://` | Hadoop HDFS | `pyarrow` |
| `smb://` | SMB/Samba | `smbprotocol` |
| `webdav://` | WebDAV | `webdav4` |
| `root://` | XRootD | `fsspec-xrootd` |

You can see all available implementations programmatically:

```python
from fsspec.registry import known_implementations

for name, details in sorted(known_implementations.items()):
    print(f"{name}: {details['class']}")
```

!!! tip "Custom Filesystems"
    Built a custom fsspec filesystem? UPath will work with it automatically!
