"""Linux-only offline launcher for the Phase A synthetic suites and benchmark.

Run from a disposable source copy. Arguments are passed to this Python interpreter.
"""

import ctypes
import ctypes.util
import errno
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile


def block_external_sockets():
    lib = ctypes.CDLL(ctypes.util.find_library("seccomp") or "libseccomp.so.2")

    class Comparison(ctypes.Structure):
        _fields_ = [
            ("arg", ctypes.c_uint),
            ("op", ctypes.c_uint),
            ("value", ctypes.c_uint64),
            ("other", ctypes.c_uint64),
        ]

    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_rule_add_array.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_int,
        ctypes.c_uint,
        ctypes.POINTER(Comparison),
    ]
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    ctx = lib.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    if not ctx:
        raise RuntimeError("seccomp unavailable")
    deny = 0x00050000 | errno.EPERM  # SCMP_ACT_ERRNO
    try:
        for name, comp in [
            (b"socket", Comparison(0, 1, socket.AF_UNIX, 0)),  # SCMP_CMP_NE
            (b"io_uring_setup", None),
        ]:
            nr = lib.seccomp_syscall_resolve_name(name)
            if nr < 0 or lib.seccomp_rule_add_array(
                ctx,
                deny,
                nr,
                int(comp is not None),
                ctypes.byref(comp) if comp is not None else None,
            ):
                raise RuntimeError("failed to install offline rule")
        if lib.seccomp_load(ctx):
            raise RuntimeError("failed to activate offline rules")
    finally:
        lib.seccomp_release(ctx)
    for af in (socket.AF_INET, socket.AF_INET6):
        try:
            with socket.socket(af):
                raise RuntimeError("external sockets are available")
        except PermissionError as error:
            if error.errno != errno.EPERM:
                raise

    # Exercise libc directly as well as Python. The inherited seccomp BPF
    # checks syscall arguments before a native library can reach a peer.
    libc = ctypes.CDLL(None, use_errno=True)
    for af in (socket.AF_INET, socket.AF_INET6):
        fd = libc.socket(af, socket.SOCK_STREAM, 0)
        if fd >= 0:
            os.close(fd)
            raise RuntimeError("native external sockets are available")
        if ctypes.get_errno() != errno.EPERM:
            raise RuntimeError("unexpected native socket result")


def verify_native_http():
    from curl_cffi import Curl, CurlECode, CurlError, CurlOpt

    for local_address in (b"http://127.0.0.1:1/", b"http://[::1]:1/"):
        curl = Curl()
        try:
            curl.setopt(CurlOpt.URL, local_address)
            curl.setopt(CurlOpt.PROXY, b"")
            curl.setopt(CurlOpt.TIMEOUT_MS, 250)
            curl.perform()
        except CurlError as exc:
            if exc.code != CurlECode.COULDNT_CONNECT:
                raise RuntimeError("unexpected native HTTP isolation result") from None
        else:
            raise RuntimeError("native HTTP connected")
        finally:
            curl.close()


def main():
    block_external_sockets()
    verify_native_http()
    with tempfile.TemporaryDirectory() as tmp:
        runtime = Path(tmp) / "runtime"
        runtime.mkdir()
        env = {
            "PATH": os.environ["PATH"],
            "LANG": "C.UTF-8",
            "HOME": tmp,
            "TMPDIR": tmp,
            "DATABASE_URL": f"sqlite:///{tmp}/phase.db",
            "MONEYBOT_RUNTIME_DIR": str(runtime),
            "MONEYBOT_PERSISTENT_DATA_DIR": str(runtime),
            "DETERMINISTIC_MODEL_PATH": f"{tmp}/no-real-model",
            "AWS_EC2_METADATA_DISABLED": "true",
            "PYTHONDONTWRITEBYTECODE": "1",
            "MONEYBOT_SECRET_KEY": "synthetic-offline",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "OPENBLAS_NUM_THREADS": "1",
        }
        return subprocess.run([sys.executable, *sys.argv[1:]], env=env).returncode


if __name__ == "__main__":
    raise SystemExit(main())
