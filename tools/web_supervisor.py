"""Restart only the web process with the original, pre-ROS environment."""
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
ENV = PROJECT / ".env"
SELECTOR = re.compile(rb"(?m)^(AV_CONFIG_SENSOR_WORKSPACE=)(map|vls)([ \t]*(?:#.*)?)$")


def select(content, target):
    if target not in ("map", "vls") or len(SELECTOR.findall(content)) != 1:
        raise ValueError("Expected one map/vls selector in .env")
    return SELECTOR.sub(lambda m: m[1] + target.encode() + m[3], content)


def replace(expected, new):
    with tempfile.NamedTemporaryFile(dir=PROJECT, delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(new)
    try:
        if ENV.is_symlink() or ENV.read_bytes() != expected:
            raise ValueError(".env changed while switching")
        tmp.chmod(ENV.stat().st_mode & 0o777)
        tmp.replace(ENV)
    finally:
        tmp.unlink(missing_ok=True)


def main():
    child = None
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True
        if child and child.poll() is None:
            child.terminate()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    rollback = None
    with tempfile.TemporaryDirectory(prefix="av-web-") as state:
        ready = Path(state) / "ready"
        while not stopping:
            ready.unlink(missing_ok=True)
            initial = ENV.read_bytes() if ENV.is_file() else b""
            env = dict(os.environ, AV_CONFIG_WEB_READY=str(ready))
            env.pop("AV_CONFIG_WEB_SWITCH", None)
            if len(SELECTOR.findall(initial)) == 1 and not ENV.is_symlink():
                env["AV_CONFIG_WEB_SWITCH"] = "1"
            child = subprocess.Popen(["bash", str(PROJECT / "run_config_app.sh")], env=env)
            if rollback:
                deadline = time.monotonic() + 30
                while child.poll() is None and not ready.exists() and time.monotonic() < deadline:
                    time.sleep(0.15)
                if not ready.exists() or child.poll() is not None:
                    if child.poll() is None:
                        child.terminate()
                        try:
                            child.wait(5)
                        except subprocess.TimeoutExpired:
                            child.kill()
                            child.wait()
                    replace(initial, rollback)
                    rollback = None
                    continue
                rollback = None
            code = child.wait()
            target = ready.read_text() if ready.exists() else ""
            if stopping or target not in ("map", "vls"):
                return code
            try:
                replace(initial, select(initial, target))
            except (ValueError, OSError) as exc:
                print(f"Workspace switch cancelled: {exc}", file=sys.stderr)
                continue
            rollback = initial
    return 0


if __name__ == "__main__":
    sys.exit(main())
