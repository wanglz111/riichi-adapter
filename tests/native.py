"""Start the installed service on loopback and exercise both protocols."""
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
url = f"http://127.0.0.1:{port}"
with tempfile.TemporaryDirectory() as tmp:
    key = Path(tmp) / "key"
    # Docker smoke tests cover the default worker mode on Linux.
    options = ["--preload-torch"] if sys.platform == "linux" else []
    process = subprocess.Popen([sys.executable, "-B", "server.py", "--port", str(port),
                                "--key-file", str(key), *options])
    try:
        for _ in range(300):
            if process.poll() is not None:
                raise RuntimeError("service exited during startup")
            try:
                with urllib.request.urlopen(url + "/healthz", timeout=1) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(0.2)
        else:
            raise TimeoutError("service did not start")
        subprocess.run([sys.executable, "tests/smoke.py", "--url", url, "--key-file", str(key),
                        *sys.argv[1:]], check=True)
    finally:
        process.terminate()
        process.wait(timeout=15)
