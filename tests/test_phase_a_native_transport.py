"""Exercise libcurl itself over disposable Unix sockets. No Internet address is contacted."""

from contextlib import contextmanager
import json
from pathlib import Path
import socketserver
import ssl
import subprocess
import threading
import time

from curl_cffi import CurlOpt
import pytest

from moneybot.services import ai_advisor as advisor
from test_ai_advisor_service import body, invoke


@contextmanager
def server(tmp_path, handle):
    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            handle(self.request)

    class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
        daemon_threads = True

    with Server(str(tmp_path / "http.sock"), Handler) as srv:
        thread = threading.Thread(
            target=srv.serve_forever, kwargs={"poll_interval": 0.01}
        )
        thread.start()
        try:
            yield str(srv.server_address)
        finally:
            srv.shutdown()
            thread.join(2)
            assert not thread.is_alive()


def fixture_transport(monkeypatch, path, *, ca=None, proxy=False):
    real_post = advisor.responses_http.post
    traces = []

    def local_post(url, **kwargs):
        assert url == "https://api.openai.com/v1/responses"
        assert kwargs["verify"] is True and kwargs["allow_redirects"] is False
        options = kwargs["curl_options"]
        traces.append((kwargs["timeout"], options[CurlOpt.CONNECTTIMEOUT_MS]))
        options[CurlOpt.UNIX_SOCKET_PATH] = path.encode()
        if ca:
            options[CurlOpt.CAINFO] = str(ca).encode()
        if not proxy:
            options[CurlOpt.PROXY] = b""
        return real_post(
            ("https" if ca or proxy else "http") + "://phase.invalid/v1/responses",
            **kwargs,
        )

    monkeypatch.setattr(advisor.responses_http, "post", local_post)
    return traces


def read_request(conn):
    with conn.makefile("rb") as reader:
        line = reader.readline()
        headers = {}
        while part := reader.readline().strip():
            key, value = part.decode().split(":", 1)
            headers[key.lower()] = value.strip()
        reader.read(int(headers.get("content-length", 0)))
        return line, headers


def reply(payload):
    data = json.dumps(payload).encode()
    return (
        b"HTTP/1.1 200 OK\r\nContent-Length: "
        + str(len(data)).encode()
        + b"\r\n\r\n"
        + data
    )


@pytest.mark.parametrize(
    "kind,category,count",
    [
        ("oversize_length", "response_too_large", 1),
        ("oversize_chunked", "response_too_large", 1),
        ("truncated", "truncated_transfer", 2),
        ("redirect", "unexpected_redirect", 1),
        ("valid", "", 1),
        ("invalid_json", "invalid_envelope", 2),
    ],
)
def test_native_response_and_cleanup(
    tmp_path, monkeypatch, kind, category, count, caplog
):
    received = []

    def handle(conn):
        line, headers = read_request(conn)
        received.append((line, headers.get("authorization") == "Bearer synthetic-key"))
        maximum = advisor.MAX_RESPONSE_BYTES
        if kind == "oversize_length":
            data = (
                b"HTTP/1.1 200 OK\r\nContent-Length: "
                + str(maximum + 1).encode()
                + b"\r\n\r\n"
            )
        elif kind == "oversize_chunked":
            data = (
                b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
                + f"{maximum + 1:x}\r\n".encode()
                + b" " * (maximum + 1)
                + b"\r\n0\r\n\r\n"
            )
        elif kind == "truncated":
            data = b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n{"
        elif kind == "redirect":
            data = b"HTTP/1.1 307 Temporary Redirect\r\nLocation: https://other.invalid/\r\nContent-Length: 0\r\n\r\n"
        else:
            data = reply(
                {"status": "completed", "output_parsed": body()}
                if kind == "valid"
                else None
            )
        try:
            conn.sendall(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    before = len(list(Path("/proc/self/fd").iterdir()))
    with server(tmp_path, handle) as path:
        calls = fixture_transport(monkeypatch, path)
        result = invoke(advisor.AIAdvisorService(enabled=True, api_key="synthetic-key"))
    assert len(calls) == len(received) == count
    assert all(
        line.startswith(b"POST /v1/responses ") and authorized
        for line, authorized in received
    )
    if category:
        assert result["reason"] == category and result.get("advice") is None
    else:
        assert result["mode"] == "ai_enhanced"
    assert "synthetic-key" not in caplog.text and "Context:" not in caplog.text
    assert len(list(Path("/proc/self/fd").iterdir())) <= before


@pytest.fixture
def certificate(tmp_path):
    crt, key = tmp_path / "certificate.pem", tmp_path / "key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=phase.invalid",
            "-addext",
            "subjectAltName=DNS:phase.invalid",
            "-keyout",
            str(key),
            "-out",
            str(crt),
        ],
        check=True,
        capture_output=True,
    )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(crt, key)
    return crt, ctx


@pytest.mark.parametrize("trusted", [True, False])
def test_certificate_verification_and_proxy_bypass(
    tmp_path, certificate, monkeypatch, trusted
):
    crt, ctx = certificate
    requests_seen = []

    def handle(conn):
        try:
            with ctx.wrap_socket(conn, server_side=True) as tls:
                _, headers = read_request(tls)
                requests_seen.append(headers.get("authorization") == "Bearer synthetic")
                tls.sendall(reply({"output_parsed": body()}))
        except ssl.SSLError:
            pass

    monkeypatch.setenv("https_proxy", "http://proxy.invalid:80")
    monkeypatch.setenv("no_proxy", "phase.invalid")
    with server(tmp_path, handle) as path:
        calls = fixture_transport(
            monkeypatch, path, ca=crt if trusted else None, proxy=True
        )
        result = invoke(advisor.AIAdvisorService(enabled=True, api_key="synthetic"))
    assert len(calls) == 1
    if trusted:
        assert requests_seen == [True] and result["mode"] == "ai_enhanced"
    else:
        assert not requests_seen and result["reason"] == "transport_error"


def test_proxy_connect_omits_origin_authorization(tmp_path, monkeypatch):
    # Supply an already-connected Unix fd for the local synthetic proxy.
    # libcurl still selects the proxy, constructs CONNECT and parses the reply.
    import socket
    from curl_cffi import Curl
    from curl_cffi._wrapper import ffi, lib

    seen = []

    def handle(conn):
        line, headers = read_request(conn)
        seen.append((line, "authorization" in headers))
        conn.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")

    with server(tmp_path, handle) as path:

        @ffi.callback("int(void *, int, void *)")
        def open_local(_data, _purpose, _address):
            conn = socket.socket(socket.AF_UNIX)
            conn.connect(path)
            return conn.detach()

        @ffi.callback("int(void *, int, int)")
        def connected(_data, _fd, _purpose):
            return 2  # CURL_SOCKOPT_ALREADY_CONNECTED

        original = Curl.setopt

        def configure(curl, option, value):
            if option == CurlOpt.URL:
                for opt, callback in (
                    (CurlOpt.OPENSOCKETFUNCTION, open_local),
                    (CurlOpt.SOCKOPTFUNCTION, connected),
                ):
                    assert (
                        lib._curl_easy_setopt(
                            curl._curl, opt, ffi.cast("void *", callback)
                        )
                        == 0
                    )
            return original(curl, option, value)

        monkeypatch.setattr(Curl, "setopt", configure)
        post = advisor.responses_http.post
        monkeypatch.setattr(
            advisor.responses_http,
            "post",
            lambda _url, **kwargs: post("https://phase.invalid/v1/responses", **kwargs),
        )
        monkeypatch.setenv("https_proxy", "http://127.0.0.1:8080")
        monkeypatch.setenv("no_proxy", "")
        result = invoke(advisor.AIAdvisorService(enabled=True, api_key="synthetic"))

    assert seen and all(
        line.startswith(b"CONNECT phase.invalid:443 ") and not auth
        for line, auth in seen
    )
    assert result["mode"] != "ai_enhanced"


def test_connect_timeout_and_retry_share_remaining_budget(tmp_path, monkeypatch):
    closed = []

    def stall_handshake(conn):
        conn.settimeout(1)
        while conn.recv(4096):
            pass
        closed.append(True)

    monkeypatch.setattr(advisor, "CONNECT_TIMEOUT_SECONDS", 0.07)
    with server(tmp_path, stall_handshake) as path:
        calls = fixture_transport(monkeypatch, path, proxy=True)
        start = time.monotonic()
        result = invoke(
            advisor.AIAdvisorService(enabled=True, api_key="fixture", timeout_s=0.45)
        )
        elapsed = time.monotonic() - start
        limit = time.monotonic() + 0.3
        while len(closed) < 2 and time.monotonic() < limit:
            time.sleep(0.005)
    assert result["reason"] == "timeout" and len(closed) == len(calls) == 2
    assert 0 < calls[1][0] < calls[0][0] <= 0.45
    assert all(connect == 70 for _, connect in calls)
    assert 0.12 <= elapsed < 0.45
