import os
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# Committed files under results/ are frozen evidence (OD-016 item 1). A pytest
# session writes measurements to a scratch directory unless the operator
# explicitly sets RELATETRACE_RESULTS_DIR (for example to `results` when
# refreshing committed evidence on purpose).
if "RELATETRACE_RESULTS_DIR" not in os.environ:
    os.environ["RELATETRACE_RESULTS_DIR"] = tempfile.mkdtemp(
        prefix="relatetrace-test-results-"
    )
MARKER_WRITE = "CREATE (:SkeletonMarker {name: 'skeleton', value: 1})"


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def port_open(port, host="127.0.0.1"):
    try:
        with socket.create_connection((host, port), timeout=0.2):
            return True
    except OSError:
        return False


class RelateServer:
    def __init__(self, process, store, bolt_port, mcp_port, auth):
        self.process = process
        self.store = store
        self.bolt_port = bolt_port
        self.mcp_port = mcp_port
        self.auth = auth
        self.mcp_url = f"http://127.0.0.1:{mcp_port}/mcp"

    def stop(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)


def launch_relate(store):
    """Seed the skeleton marker and start serve on free loopback ports."""
    relate_bin = os.environ.get("RELATE_BIN") or shutil.which("relate")
    assert relate_bin, "relate binary is not on PATH"
    seed = subprocess.run(
        [relate_bin, "--database", str(store), "--json", MARKER_WRITE],
        text=True,
        capture_output=True,
        timeout=10,
        check=False,
    )
    assert seed.returncode == 0, seed.stdout + seed.stderr

    bolt_port = free_port()
    mcp_port = free_port()
    auth = "relatetrace:test-local-credential"
    env = os.environ.copy()
    env.update(
        {
            "RELATE_DATABASE": str(store),
            "RELATE_BOLT_PORT": str(bolt_port),
            "RELATE_MCP_PORT": str(mcp_port),
            "RELATE_AUTH": auth,
        }
    )
    process = subprocess.Popen(
        ["bash", str(ROOT / "scripts" / "serve.sh")],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not port_open(mcp_port):
        if process.poll() is not None:
            out, err = process.communicate()
            raise AssertionError(f"serve exited {process.returncode}: {out}{err}")
        time.sleep(0.05)
    if not port_open(mcp_port):
        process.kill()
        out, err = process.communicate()
        raise AssertionError(f"serve did not open MCP port: {out}{err}")
    return RelateServer(process, store, bolt_port, mcp_port, auth)


@pytest.fixture
def relate_server(tmp_path):
    server = launch_relate(tmp_path / "store")
    try:
        yield server
    finally:
        server.stop()


class DeadListener:
    """A loopback socket that accepts connections and never answers."""

    def __init__(self):
        import socket
        import threading

        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self._stop = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop:
            try:
                conn, _addr = self.sock.accept()
            except OSError:
                return
            try:
                conn.recv(4096)
            except OSError:
                pass
            # never answer: the connection is held open until the client gives up

    def stop(self):
        self._stop = True
        try:
            self.sock.close()
        except OSError:
            pass
