"""Local transport checks using in-memory streams. No network or system browser."""
from __future__ import annotations

import io
import json
import os
import socket
import subprocess
import sys
from importlib import resources
from pathlib import Path
from types import SimpleNamespace

import pytest

from genedecision.workbench import server
from genedecision.workbench.store import Workspace
from genedecision.workbench.validation import dumps


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("network forbidden")

    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    return Workspace(tmp_path / "test-home")


class Wire:
    def __init__(self, raw):
        self.request = io.BytesIO(raw)
        self.reply = io.BytesIO()

    def makefile(self, *args, **kwargs):
        return self.request

    def sendall(self, data):
        self.reply.write(data)

    def settimeout(self, timeout):
        pass


def http(workspace, path="/api", method="POST", changes=None, extra=(), client="127.0.0.1", body=None):
    service = SimpleNamespace(host="127.0.0.1:42399", token="synthetic-test-session",
                              origin="http://127.0.0.1:42399", workspace=workspace)
    if body is None:
        body = dumps(dict(op="projects", args={})).encode()
    headers = {"Host":service.host, "Origin":service.origin, "X-GeneDecision":service.token,
               "Content-Type":"application/json", "Content-Length":str(len(body))}
    headers.update(changes or {})
    lines = [f"{method} {path} HTTP/1.1"]
    lines += [f"{k}: {v}" for k, v in headers.items() if v is not None]
    wire = Wire(("\r\n".join([*lines,*extra]) + "\r\n\r\n").encode() + body)
    server.Handler(wire, (client, 1234), service)
    header, response = wire.reply.getvalue().split(b"\r\n\r\n", 1)
    return int(header.split()[1]), header, response


@pytest.mark.parametrize("path", list(server.ASSETS))
def test_static_asset_whitelist_and_protection(workspace, path):
    status, headers, payload = http(workspace, path, "GET")
    assert status == 200
    assert b"Cache-Control: no-store" in headers
    assert b"frame-ancestors 'none'" in headers
    assert b"Referrer-Policy: no-referrer" in headers
    assert b"Access-Control-Allow-Origin" not in headers
    assert b"synthetic-test-session" not in payload
    assert payload == resources.files("genedecision.workbench").joinpath("static",server.ASSETS[path][0]).read_bytes()


@pytest.mark.parametrize("changes,extra,client", [
    ({"Host":"localhost:42399"}, (), "127.0.0.1"),
    ({"Host":"example.invalid"}, (), "127.0.0.1"),
    ({"Origin":"null"}, (), "127.0.0.1"),
    ({"Origin":"http://127.0.0.1:42400"}, (), "127.0.0.1"),
    ({"Origin":None}, (), "127.0.0.1"),
    ({"X-GeneDecision":"wrong"}, (), "127.0.0.1"),
    ({"X-GeneDecision":None}, (), "127.0.0.1"),
    ({"Sec-Fetch-Site":"cross-site"}, (), "127.0.0.1"),
    ({}, ("X-GeneDecision: synthetic-test-session",), "127.0.0.1"),
    ({}, ("Origin: http://127.0.0.1:42399",), "127.0.0.1"),
    ({}, ("Host: 127.0.0.1:42399",), "127.0.0.1"),
    ({}, (), "192.0.2.1"),
])
def test_requests_need_session_same_origin_single_host_and_loopback(workspace, changes, extra, client):
    code, _, data = http(workspace, changes=changes, extra=extra, client=client)
    assert code == 403 and not data


@pytest.mark.parametrize("changes", [
    {"Content-Length":None}, {"Content-Type":"text/plain"}, {"Content-Length":"-1"},
    {"Content-Length":"7x"}, {"Transfer-Encoding":"chunked"}, {"Content-Encoding":"gzip"},
])
def test_rejects_ambiguous_framing(workspace, changes):
    assert http(workspace, changes=changes)[0] == 400


@pytest.mark.parametrize("path", ["/api", "/report", "/../LICENSE", "/%2e%2e/file", "/?q=store", "/.env"])
def test_no_direct_get_of_private_resources(workspace, path):
    assert http(workspace, method="GET", path=path)[0] == 404


def test_only_finite_local_api_and_no_logs(workspace, capsys):
    assert http(workspace, extra=("Content-Length: 3",))[0] == 400
    assert http(workspace, changes={"Content-Length":str(server.MAX_REQUEST + 1)})[0] == 413
    status, _, data = http(workspace)
    assert status == 200 and json.loads(data)["result"] == {"projects":[]}
    for raw in (b'{"op":"start","args":{},"op":"start"}', b'{"op":"start","args":{"secret":"fixture"}}',
                b'{"op":"open_file","args":{"path":"sensitive-test-case"}}',
                b'{"op":"start","args":{"n":NaN}}', b'{"op":"start","args":{"n":1.2}}',
                b'{"op":"start","args":{"key":"\xff"}}', b'\xff'):
        status, _, result = http(workspace, body=raw)
        assert status == 200 and json.loads(result)["ok"] is False
        assert b"fixture" not in result and b"sensitive-test-case" not in result
    assert capsys.readouterr() == ("", "")


def test_application_error_does_not_echo_content_or_tracebacks(workspace, monkeypatch, capsys):
    def fail(*args):
        raise RuntimeError("invented-private-data")
    monkeypatch.setattr(server.service,"call",fail)
    assert json.loads(server.respond(workspace,b'{"op":"start","args":{}}')) == {
        "ok":False, "error":"LOCAL_REQUEST_FAILED", "row":None}
    assert capsys.readouterr() == ("","")


def test_pipe_framing_resynchronizes_after_large_request(workspace, monkeypatch):
    monkeypatch.setattr(server,"MAX_REQUEST",40)
    writer=io.BytesIO()
    reader=io.BytesIO(b"X"*80 + b'\n{"op":"projects","args":{}}\n')
    server.serve_pipes(workspace,reader,writer)
    first,second=map(json.loads,writer.getvalue().splitlines())
    assert first["error"] == "REQUEST_TOO_LARGE"
    assert second["result"] == {"projects":[]}


def test_pipe_process_saves_and_reopens_project_with_unicode(tmp_path):
    folder = tmp_path / "nested" / "Local Library"
    env = {"PYTHONDONTWRITEBYTECODE":"1", "TMPDIR":str(tmp_path), "HOME":str(tmp_path),
           "PYTHONUTF8":"1", "PATH":os.defpath}
    if os.name == "nt" and "SystemRoot" in os.environ:
        env["SystemRoot"] = os.environ["SystemRoot"]
    if Path("src/genedecision").is_dir():
        env["PYTHONPATH"] = str(Path("src").resolve())
    def session(operation, args):
        child = subprocess.run([sys.executable, "-m", "genedecision.workbench",
                                "--workspace", str(folder), "--stdio"],
                               env=env, input=(dumps({"op":operation,"args":args})+"\n").encode(),
                               timeout=15, capture_output=True, check=True)
        assert not child.stderr
        assert len(child.stdout.splitlines()) == 1
        return json.loads(child.stdout)["result"]

    record=session("create",{"project_name":"示例 · Synthetic"})
    projects=session("projects",{})["projects"]
    assert projects[0]["id"]==record["id"] and projects[0]["info"]["project_name"]=="示例 · Synthetic"
    assert not list((folder/".temporary").iterdir())
