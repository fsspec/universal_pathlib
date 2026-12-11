import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
import uuid
from contextlib import chdir
from pathlib import Path

import fsspec
import pytest
from fsspec import get_filesystem_class
from fsspec.implementations.local import LocalFileSystem
from fsspec.implementations.local import make_path_posix
from fsspec.implementations.smb import SMBFileSystem
from fsspec.registry import _registry
from fsspec.registry import register_implementation
from fsspec.utils import stringify_path

from .utils import posixify


class DummyTestFS(LocalFileSystem):
    protocol = "mock"
    root_marker = "/"

    @classmethod
    def _strip_protocol(cls, path):
        path = stringify_path(path)
        if path.startswith("mock://"):
            path = path[7:]
        elif path.startswith("mock:"):
            path = path[5:]
        return make_path_posix(path).rstrip("/") or cls.root_marker

    def unstrip_protocol(self, path):
        return f"mock://{self._strip_protocol(path)}"


@pytest.fixture(scope="session")
def mock_filesystem():
    register_implementation("mock", DummyTestFS)
    try:
        yield
    finally:
        _registry.clear()


@pytest.fixture
def clear_registry(mock_filesystem):
    """register the mock filesystem, and drop the cached UPath class lookups"""
    from upath.registry import get_upath_class

    get_upath_class.cache_clear()


@pytest.fixture(scope="function")
def windows_working_directory_drive_sync(monkeypatch, tmp_path, tmp_path_factory):
    cwd_old = os.getcwd()
    drive_cwd = os.path.splitdrive(cwd_old)[0]
    drive_tmp = os.path.splitdrive(tmp_path)[0]
    if drive_tmp != drive_cwd:
        with chdir(tmp_path_factory.mktemp("cwd_on_tmp_drive")):
            yield
    else:
        yield


@pytest.fixture(scope="function")
def clear_fsspec_memory_cache():
    fs_cls = get_filesystem_class("memory")
    pseudo_dirs = fs_cls.pseudo_dirs.copy()
    store = fs_cls.store.copy()
    try:
        yield
    finally:
        fs_cls.pseudo_dirs = pseudo_dirs
        fs_cls.store = store


@pytest.fixture(scope="function")
def local_testdir(tmp_path, mock_filesystem):
    folder1 = tmp_path.joinpath("folder1")
    folder1.mkdir()
    folder1_files = ["file1.txt", "file2.txt"]
    for f in folder1_files:
        p = folder1.joinpath(f)
        p.touch()
        p.write_text(f)

    file1 = tmp_path.joinpath("file1.txt")
    file1.touch()
    file1.write_text("hello world")
    file2 = tmp_path.joinpath("file2.txt")
    file2.touch()
    file2.write_bytes(b"hello world")
    if sys.platform.startswith("win"):
        yield str(tmp_path).replace("\\", "/")
    else:
        yield str(tmp_path)


@pytest.fixture()
def pathlib_base(local_testdir):
    return Path(local_testdir)


@pytest.fixture(scope="session")
def htcluster():
    try:
        proc = subprocess.Popen(
            shlex.split("htcluster startup"),
            stderr=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
        )
    except FileNotFoundError as err:
        if err.errno == 2 and "htcluster" == err.filename:
            pytest.skip("htcluster not installed")
        raise

    time.sleep(30)
    try:
        yield
    finally:
        proc.terminate()
        proc.wait()
        proc1 = subprocess.Popen(
            shlex.split("htcluster shutdown"),
            stderr=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
        )
        proc1.terminate()
        proc1.wait()
        time.sleep(10)


@pytest.fixture()
def hdfs(htcluster, tmp_path, local_testdir):
    pyarrow = pytest.importorskip("pyarrow")
    host, user, port = "0.0.0.0", "hdfs", 9000
    hdfs = pyarrow.hdfs.connect(host="0.0.0.0", port=9000, user=user)
    hdfs.mkdir(str(tmp_path).encode("utf8"), create_parents=True)
    for x in Path(local_testdir).glob("**/*"):
        if x.is_file():
            text = x.read_text().encode("utf8")
            if not hdfs.exists(str(x.parent)):
                hdfs.mkdir(str(x.parent), create_parents=True)
            with hdfs.open(str(x), "wb") as f:
                f.write(text)
        else:
            hdfs.mkdir(str(x))
    hdfs.close()
    yield host, user, port


def python_m_without_fqdn_lookup(module, *args):
    """Return the command to run `python -m module *args` in a subprocess.

    http.server.HTTPServer.server_bind looks up the fqdn of the bound address
    before listening, which takes ~35s per lookup on GitHub's macOS runners.
    """
    code = (
        "import runpy, socket, sys;"
        "socket.getfqdn = lambda name='': name;"
        "del sys.argv[0];"
        "runpy.run_module(sys.argv[0], run_name='__main__', alter_sys=True)"
    )
    return [sys.executable, "-c", code, module, *args]


@pytest.fixture(scope="session")
def s3_server():
    # writable local S3 system
    if "BOTO_CONFIG" not in os.environ:  # pragma: no cover
        os.environ["BOTO_CONFIG"] = "/dev/null"
    if "AWS_ACCESS_KEY_ID" not in os.environ:  # pragma: no cover
        os.environ["AWS_ACCESS_KEY_ID"] = "testing"
    if "AWS_SECRET_ACCESS_KEY" not in os.environ:  # pragma: no cover
        os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
    if "AWS_SECURITY_TOKEN" not in os.environ:  # pragma: no cover
        os.environ["AWS_SECURITY_TOKEN"] = "testing"
    if "AWS_SESSION_TOKEN" not in os.environ:  # pragma: no cover
        os.environ["AWS_SESSION_TOKEN"] = "testing"
    if "AWS_DEFAULT_REGION" not in os.environ:  # pragma: no cover
        os.environ["AWS_DEFAULT_REGION"] = "us-east-1"
    requests = pytest.importorskip("requests")

    pytest.importorskip("moto")

    port = 5555
    endpoint_uri = f"http://127.0.0.1:{port}/"
    proc = subprocess.Popen(
        python_m_without_fqdn_lookup("moto.server", "-p", str(port)),
        stderr=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
    )
    try:
        timeout = 5
        while timeout > 0:
            try:
                r = requests.get(endpoint_uri, timeout=10)
                if r.ok:
                    break
            except Exception:  # pragma: no cover
                pass
            timeout -= 0.1  # pragma: no cover
            time.sleep(0.1)  # pragma: no cover
        anon = False
        s3so = {
            "client_kwargs": {"endpoint_url": endpoint_uri},
            "use_listings_cache": True,
        }
        yield anon, s3so
    finally:
        proc.terminate()
        proc.wait()


@pytest.fixture
def s3_fixture(s3_server, local_testdir):
    pytest.importorskip("s3fs")
    anon, s3so = s3_server
    s3 = fsspec.filesystem("s3", anon=False, **s3so)
    bucket_name = "test_bucket"
    if s3.exists(bucket_name):
        for dir, _, keys in s3.walk(bucket_name):
            for key in keys:
                s3.rm(f"{dir}/{key}")
    else:
        s3.mkdir(bucket_name)
    for x in Path(local_testdir).glob("**/*"):
        target_path = f"{bucket_name}/{posixify(x.relative_to(local_testdir))}"
        if x.is_file():
            s3.upload(str(x), target_path)
    s3.invalidate_cache()
    yield f"s3://{bucket_name}", anon, s3so


def stop_docker(container):
    cmd = shlex.split('docker ps -a -q --filter "name=%s"' % container)
    cid = subprocess.check_output(cmd).strip().decode()
    if cid:
        subprocess.call(["docker", "rm", "-f", "-v", cid])


# recent gcsfs defaults to an experimental filesystem that queries the bucket
# layout via gRPC before most operations. fake-gcs-server only speaks HTTP, so
# every lookup stalls until its retries time out. Must be set before importing gcsfs.
os.environ.setdefault("GCSFS_EXPERIMENTAL_ZB_HNS_SUPPORT", "false")


@pytest.fixture(scope="session")
def docker_gcs():
    pytest.importorskip("gcsfs")
    if "STORAGE_EMULATOR_HOST" in os.environ:
        # assume using real API or otherwise have a server already set up
        yield os.environ["STORAGE_EMULATOR_HOST"]
        return

    requests = pytest.importorskip("requests")
    if shutil.which("docker") is None:
        pytest.skip("docker not installed")

    container = "gcsfs_test"
    cmd = " ".join(
        [
            "docker",
            "run",
            "-d",
            "-p 4443:4443",
            "--name gcsfs_test",
            "fsouza/fake-gcs-server:latest",
            "-scheme http",
            "-public-host http://localhost:4443",
            "-external-url http://localhost:4443",
            "-backend memory",
        ]
    )
    stop_docker(container)
    subprocess.check_output(shlex.split(cmd))
    url = "http://0.0.0.0:4443"
    timeout = 10
    while True:
        try:
            r = requests.get(url + "/storage/v1/b", timeout=10)
            if r.ok:
                yield url
                break
        except Exception as e:  # noqa: E722
            timeout -= 1
            if timeout < 0:
                raise SystemError from e
            time.sleep(1)
    stop_docker(container)


@pytest.fixture
def gcs_fixture(docker_gcs, local_testdir):
    pytest.importorskip("gcsfs")
    gcs = fsspec.filesystem("gcs", endpoint_url=docker_gcs, token="anon")
    bucket_name = "test_bucket"
    if gcs.exists(bucket_name):
        for dir, _, keys in gcs.walk(bucket_name):
            for key in keys:
                gcs.rm(f"{dir}/{key}")
    else:
        gcs.mkdir(bucket_name)
    for x in Path(local_testdir).glob("**/*"):
        target_path = f"{bucket_name}/{posixify(x.relative_to(local_testdir))}"
        if x.is_file():
            gcs.upload(str(x), target_path)
    gcs.invalidate_cache()
    yield f"gs://{bucket_name}", docker_gcs


@pytest.fixture(scope="session")
def http_server(tmp_path_factory):
    http_tempdir = tmp_path_factory.mktemp("http")

    requests = pytest.importorskip("requests")
    pytest.importorskip("http.server")
    proc = subprocess.Popen(
        python_m_without_fqdn_lookup(
            "http.server", "--directory", str(http_tempdir), "18080"
        )
    )
    try:
        url = "http://127.0.0.1:18080/folder"
        path = Path(http_tempdir) / "folder"
        path.mkdir()
        timeout = 10
        while True:
            try:
                r = requests.get(url, timeout=10)
                if r.ok:
                    yield path, url
                    break
            except Exception as e:  # noqa: E722
                timeout -= 1
                if timeout < 0:
                    raise SystemError from e
                time.sleep(1)
    finally:
        proc.terminate()
        proc.wait()


@pytest.fixture
def http_fixture(local_testdir, http_server):
    http_path, http_url = http_server
    shutil.rmtree(http_path)
    shutil.copytree(local_testdir, http_path)
    yield http_url


@pytest.fixture(scope="session")
def webdav_server(tmp_path_factory):
    try:
        from cheroot import wsgi
        from wsgidav.wsgidav_app import WsgiDAVApp
    except ImportError as err:
        pytest.skip(str(err))

    webdav_tmp_dir = str(tmp_path_factory.mktemp("webdav"))

    host = "127.0.0.1"
    port = 8090
    app = WsgiDAVApp(
        {
            "host": host,
            "port": port,
            "provider_mapping": {"/": webdav_tmp_dir},
            "simple_dc": {"user_mapping": {"*": {"USER": {"password": "PASSWORD"}}}},
        }
    )
    srvr = wsgi.Server(bind_addr=(host, port), wsgi_app=app)
    srvr.prepare()
    thread = threading.Thread(target=srvr.serve, daemon=True)
    thread.start()

    try:
        yield f"webdav+http://{host}:{port}", app
    finally:
        srvr.stop()


@pytest.fixture
def webdav_fixture(local_testdir, webdav_server):
    webdav_url, app = webdav_server
    # switch to new test directory
    fs_provider = app.provider_map["/"]
    fs_provider.root_folder_path = os.path.abspath(local_testdir)
    # wsgidav>=4.4.0 checks access against the resolved root path
    fs_provider.root_folder_path_real = os.path.realpath(local_testdir)
    try:
        yield webdav_url
    finally:
        # clear locks if any are held
        fs_provider.lock_manager.storage.clear()


AZURITE_PORT = int(os.environ.get("UPATH_AZURITE_PORT", "10000"))


@pytest.fixture(scope="session")
def azurite_credentials():
    url = f"http://localhost:{AZURITE_PORT}"
    account_name = "devstoreaccount1"
    key = "Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw=="  # noqa: E501
    endpoint = f"{url}/{account_name}"
    connection_string = f"DefaultEndpointsProtocol=http;AccountName={account_name};AccountKey={key};BlobEndpoint={endpoint};"  # noqa

    yield account_name, connection_string


@pytest.fixture(scope="session")
def docker_azurite(azurite_credentials):
    requests = pytest.importorskip("requests")

    if shutil.which("docker") is None:
        pytest.skip("docker not installed")

    image = "mcr.microsoft.com/azure-storage/azurite"
    container_name = "azure_test"
    cmd = (
        f"docker run --rm -d -p {AZURITE_PORT}:10000 --name {container_name} {image}:latest"  # noqa: E501
        " azurite-blob --loose --blobHost 0.0.0.0 --skipApiVersionCheck"  # noqa: E501
    )
    url = f"http://localhost:{AZURITE_PORT}"

    stop_docker(container_name)
    subprocess.run(shlex.split(cmd), check=True)

    retries = 10
    while True:
        try:
            # wait until the container is up, even a 400 status code is ok
            r = requests.get(url, timeout=10)
            if (
                r.status_code == 400
                and "Server" in r.headers
                and "Azurite" in r.headers["Server"]
            ):
                yield url
                break
        except Exception as e:  # noqa: E722
            retries -= 1
            if retries < 0:
                raise SystemError from e
            time.sleep(1)

    stop_docker(container_name)


@pytest.fixture(scope="session")
def azure_container(azurite_credentials, docker_azurite):
    azure_storage = pytest.importorskip("azure.storage.blob")
    account_name, connection_string = azurite_credentials
    client = azure_storage.BlobServiceClient.from_connection_string(
        conn_str=connection_string
    )
    container_name = str(uuid.uuid4())
    client.create_container(container_name)

    try:
        yield container_name
    finally:
        client.delete_container(container_name)


@pytest.fixture(scope="function")
def azure_fixture(azurite_credentials, azure_container):
    azure_storage = pytest.importorskip("azure.storage.blob")
    account_name, connection_string = azurite_credentials
    client = azure_storage.BlobServiceClient.from_connection_string(
        conn_str=connection_string
    ).get_container_client(azure_container)

    try:
        yield f"az://{azure_container}"
    finally:
        for blob in client.list_blobs():
            client.delete_blob(blob["name"])


@pytest.fixture(scope="module")
def smb_container():
    try:
        pchk = ["docker", "run", "--name", "fsspec_test_smb", "hello-world"]
        subprocess.check_call(pchk)
        stop_docker("fsspec_test_smb")
    except (subprocess.CalledProcessError, FileNotFoundError):
        pytest.skip("docker run not available")

    # requires docker
    container = "fsspec_smb"
    stop_docker(container)
    cfg = "-p -u 'testuser;testpass' -s 'home;/share;no;no;no;testuser'"
    port = int(os.environ.get("UPATH_TESTS_SMB_PORT", "445"))
    img = f"docker run --name {container} --detach -p 139:139 -p {port}:445 dperson/samba"  # noqa: E231 E501
    cmd = f"{img} {cfg}"
    try:
        subprocess.check_output(shlex.split(cmd)).strip().decode()
        time.sleep(2)
        yield {
            "host": "localhost",
            "port": port,
            "username": "testuser",
            "password": "testpass",
            "register_session_retries": 100,  # max ~= 10 seconds
        }
    finally:
        import smbclient  # pylint: disable=import-outside-toplevel

        smbclient.reset_connection_cache()
        stop_docker(container)


@pytest.fixture
def smb_url(smb_container):
    smb_url = "smb://{username}:{password}@{host}:{port}/home/"
    smb_url = smb_url.format(**smb_container)
    return smb_url


@pytest.fixture
def smb_fixture(local_testdir, smb_url, smb_container):
    smb = SMBFileSystem(
        host=smb_container["host"],
        port=smb_container["port"],
        username=smb_container["username"],
        password=smb_container["password"],
    )
    url = smb_url + "testdir/"
    smb.put(local_testdir, "/home/testdir", recursive=True)
    yield url
    smb.delete("/home/testdir", recursive=True)


@pytest.fixture(scope="module")
def ssh_container():
    if shutil.which("docker") is None:
        pytest.skip("docker not installed")

    name = "fsspec_test_ssh"
    stop_docker(name)
    cmd = (
        "docker run"
        " -d"
        f" --name {name}"
        " -e USER_NAME=user"
        " -e PASSWORD_ACCESS=true"
        " -e USER_PASSWORD=pass"
        " -p 2222:2222"
        " linuxserver/openssh-server:latest"
    )
    try:
        subprocess.run(shlex.split(cmd))
        yield {
            "host": "localhost",
            "port": 2222,
            "username": "user",
            "password": "pass",
        }
    finally:
        stop_docker(name)


@pytest.fixture
def ssh_fixture(ssh_container, local_testdir, monkeypatch):
    paramiko = pytest.importorskip("paramiko", reason="sftp tests require paramiko")

    cls = fsspec.get_filesystem_class("ssh")
    if cls.put != fsspec.AbstractFileSystem.put:
        monkeypatch.setattr(cls, "put", fsspec.AbstractFileSystem.put)

    for _ in range(100):
        try:
            fs = fsspec.filesystem(
                "ssh",
                host=ssh_container["host"],
                port=ssh_container["port"],
                username=ssh_container["username"],
                password=ssh_container["password"],
                timeout=10.0,
                banner_timeout=30.0,
                skip_instance_cache=True,
            )
        except (
            paramiko.ssh_exception.NoValidConnectionsError,
            paramiko.ssh_exception.SSHException,
        ):
            time.sleep(0.1)
            continue
        break
    else:
        raise RuntimeError("issue with openssh-container startup")

    with monkeypatch.context() as m:
        # fsspec>=2026.3.0 SFTPFileSystem.put_file can't handle directories
        m.setattr(cls, "put_file", fsspec.AbstractFileSystem.put_file)
        fs.put(local_testdir, "/app/testdir", recursive=True)
    try:
        yield "ssh://{username}:{password}@{host}:{port}/app/testdir/".format(
            **ssh_container
        )
    finally:
        fs.delete("/app/testdir", recursive=True)


@pytest.fixture
def hf_test_repo():
    # "__username__" is an invalid username so we can use it for tests
    return "__username__/test_repo"


@pytest.fixture
def mock_hf_api(pathlib_base, monkeypatch, hf_test_repo):  # noqa: C901
    huggingface_hub = pytest.importorskip(
        "huggingface_hub", reason="hf tests require huggingface_hub"
    )
    hf_file_system = pytest.importorskip(
        "huggingface_hub.hf_file_system", reason="hf tests require huggingface_hub"
    )
    httpx = pytest.importorskip("httpx")

    class MockedHfApi(huggingface_hub.HfApi):

        def repo_info(self, repo_id, *args, repo_type=None, **kwargs):
            if repo_id != hf_test_repo:
                raise huggingface_hub.errors.RepositoryNotFoundError(
                    repo_id,
                    response=httpx.Response(404, request=...),
                )
            elif repo_type is None or repo_type == "model":
                return huggingface_hub.hf_api.ModelInfo(id=repo_id)
            elif repo_type == "dataset":
                return huggingface_hub.hf_api.DatasetInfo(id=repo_id)
            elif repo_type == "space":
                return huggingface_hub.hf_api.SpaceInfo(id=repo_id)
            else:
                raise ValueError("Unsupported repo type.")

        def get_paths_info(self, repo_id, paths, *args, **kwargs):
            if repo_id != hf_test_repo:
                raise huggingface_hub.errors.RepositoryNotFoundError(
                    repo_id,
                    response=httpx.Response(404, request=...),
                )
            paths_info = []
            for path in [paths] if isinstance(paths, str) else paths:
                if path:
                    path = pathlib_base / path
                    if path.is_file():
                        paths_info.append(
                            huggingface_hub.hf_api.RepoFile(
                                path=path.relative_to(pathlib_base).as_posix(),
                                oid="oid",
                                size=path.stat().st_size,
                            )
                        )
                    elif path.is_dir():
                        paths_info.append(
                            huggingface_hub.hf_api.RepoFolder(
                                path=path.relative_to(pathlib_base).as_posix(),
                                oid="oid",
                            )
                        )
            return paths_info

        def list_repo_tree(
            self, repo_id, path_in_repo, *args, recursive=False, **kwargs
        ):
            if repo_id != hf_test_repo:
                raise huggingface_hub.errors.RepositoryNotFoundError(
                    repo_id, response=httpx.Response(404, request=...)
                )
            pathlib_dir = pathlib_base / path_in_repo if path_in_repo else pathlib_base
            if not pathlib_dir.is_dir():
                # the hub responds with 404 for missing paths and files
                raise huggingface_hub.errors.RemoteEntryNotFoundError(
                    path_in_repo, response=httpx.Response(404, request=...)
                )
            for path in pathlib_dir.rglob("*") if recursive else pathlib_dir.glob("*"):
                if path.is_file():
                    yield huggingface_hub.hf_api.RepoFile(
                        path=path.relative_to(pathlib_base).as_posix(),
                        oid="oid",
                        size=path.stat().st_size,
                    )
                else:
                    yield huggingface_hub.hf_api.RepoFolder(
                        path=path.relative_to(pathlib_base).as_posix(),
                        oid="oid",
                    )

        def _iter_repo_tree_pages(self, repo_id, path_in_repo=None, **kwargs):
            # used by HfFileSystem in huggingface_hub>=2.3 instead of list_repo_tree
            kwargs = {k: v for k, v in kwargs.items() if k == "recursive"}
            yield list(self.list_repo_tree(repo_id, path_in_repo, **kwargs)), True

    hf_file_system.HfFileSystem.clear_instance_cache()
    monkeypatch.setattr(hf_file_system, "HfApi", MockedHfApi)


@pytest.fixture
def mock_hf_filesystem_open(pathlib_base, monkeypatch):
    hf_file_system = pytest.importorskip(
        "huggingface_hub.hf_file_system", reason="hf tests require huggingface_hub"
    )

    def mocked_open(fs, path, mode="rb", *args, **kwargs):
        resolved_path = fs.resolve_path(path)
        return (pathlib_base / resolved_path.path_in_repo).open(mode)

    monkeypatch.setattr(hf_file_system.HfFileSystem, "_open", mocked_open)


@pytest.fixture
def hf_fixture_with_readonly_mocked_hf_api(
    hf_test_repo, mock_hf_api, mock_hf_filesystem_open
):
    return "hf://" + hf_test_repo


@pytest.fixture(scope="module")
def ftp_server_process(tmp_path_factory):
    """Fixture providing a writable FTP filesystem."""
    pytest.importorskip("pyftpdlib")

    tmp_path = tmp_path_factory.mktemp("ftp-server")

    P = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "pyftpdlib",
            "-d",
            str(tmp_path),
            "-u",
            "user",
            "-P",
            "pass",
            "-w",
        ]
    )
    try:
        time.sleep(1)
        yield str(tmp_path), {
            "host": "localhost",
            "port": 2121,
            "username": "user",
            "password": "pass",
        }
    finally:
        P.terminate()
        P.wait()
        try:
            shutil.rmtree(tmp_path)
        except Exception:
            pass


@pytest.fixture(scope="function")
def ftp_server(ftp_server_process):
    """Fixture providing a writable FTP filesystem."""
    tmp_path, storage_options = ftp_server_process

    try:
        yield storage_options
    finally:
        for filename in os.listdir(tmp_path):
            file_path = os.path.join(tmp_path, filename)
            if os.path.isdir(file_path):
                del_func = shutil.rmtree
            else:
                del_func = os.unlink
            try:
                del_func(file_path)
            except Exception:
                pass


@pytest.fixture(scope="module")
def xrootd_server():
    pytest.importorskip("fsspec_xrootd")
    if shutil.which("docker") is None:
        pytest.skip("docker not installed")

    name = "fsspec_test_xrootd"
    stop_docker(name)
    user = f" -u {os.getuid()}" if hasattr(os, "getuid") else ""
    cmd = (
        "docker run"
        " -d"
        f" --name {name}"
        f"{user}"
        " -p 1094:1094"
        " --tmpfs /shared"
        " ponyisi/xrootd_docker xrootd /shared"
    )
    try:
        subprocess.run(shlex.split(cmd))
        yield "root://localhost//shared"
    finally:
        stop_docker(name)


@pytest.fixture
def xrootd_fixture(local_testdir, xrootd_server):
    xrootd_url = xrootd_server
    fs = fsspec.filesystem("root", hostid="localhost")
    fs.clear_instance_cache()
    pth_testdir = Path(local_testdir)
    dirname = pth_testdir.parent
    # XRootD filesystem does not support put() so copy files the hard way
    for pth_tup in os.walk(local_testdir):
        tdir = xrootd_url + "/" + str(Path(pth_tup[0]).relative_to(dirname))
        fs.mkdir("/shared/" + str(Path(pth_tup[0]).relative_to(dirname)))
        for fpath in pth_tup[2]:
            with (Path(pth_tup[0]) / fpath).open("rb") as infile:
                with fsspec.open(tdir + "/" + fpath, mode="wb") as outfile:
                    outfile.write(infile.read())

    try:
        yield xrootd_url + "/" + Path(local_testdir).name
    finally:
        fs.rm("/shared/" + Path(local_testdir).name, recursive=True)
