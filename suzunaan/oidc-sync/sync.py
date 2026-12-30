"""Reconcile one kubeadm authentication file, without mounting the PKI directory."""
import fcntl
import hashlib
import http.client
import os
from pathlib import Path
import re
import signal
import ssl
import tempfile
import threading
import time

SOURCE = Path("/source/authentication.yaml")
TARGET = Path("/authentication.yaml")
BACKUP = Path("/backup/previous.yaml")
READY = Path("/run/sync/ready")
SA = Path("/var/run/secrets/kubernetes.io/serviceaccount")
STOP = threading.Event()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def loaded():
    # Query this node, not the load-balanced Kubernetes Service.
    api = http.client.HTTPSConnection(os.environ["NODE_IP"], 6443, timeout=6,
                                      context=ssl.create_default_context(cafile=str(SA / "ca.crt")))
    try:
        api.request("GET", "/metrics", headers={"Authorization": "Bearer " + (SA / "token").read_text().strip()})
        response = api.getresponse()
        if response.status != 200:
            raise RuntimeError(f"metrics HTTP {response.status}")
        for line in response:
            if line.startswith(b"apiserver_authentication_config_controller_last_config_info{"):
                match = re.search(rb'[,\{]hash="sha256:([a-f0-9]{64})"', line)
                if match:
                    return match[1].decode()
        return None
    finally:
        api.close()


def save_previous(data):
    with tempfile.NamedTemporaryFile(dir=BACKUP.parent, delete=False) as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, BACKUP)
    directory = os.open(BACKUP.parent, os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def write_file(fd, data):
    # This is a single-file bind mount. Never truncate before writing.
    payload = data.ljust(os.fstat(fd).st_size, b" ")
    if os.pwrite(fd, payload, 0) != len(payload):
        raise IOError("short write")
    os.ftruncate(fd, len(data))
    os.fsync(fd)
    if TARGET.read_bytes() != data:
        raise IOError("read-back mismatch")


def reconcile(timeout=60):
    desired = SOURCE.read_bytes()
    expected = os.environ["CONFIG_SHA256"]
    if not 0 < len(desired) <= 65536 or digest(desired) != expected:
        raise ValueError("unapproved configuration")
    with TARGET.open("r+b", buffering=0) as target:
        fd = target.fileno()
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = target.read(65537)
        if len(previous) > 65536:
            raise ValueError("oversized host file")
        active = loaded()
        if previous == desired:
            if active != expected:
                raise RuntimeError("waiting for API server configuration hash")
            return
        READY.unlink(missing_ok=True)
        # Preserve the last good backup even if the on-disk file drifted.
        if active == digest(previous):
            save_previous(previous)
        elif active == expected:
            previous = desired
        elif active and BACKUP.exists() and digest(BACKUP.read_bytes()) == active:
            previous = BACKUP.read_bytes()
        elif active is None and previous:
            # Some servers export the hash only after their first reload.
            save_previous(previous)
        else:
            raise RuntimeError("cannot establish rollback configuration")
        print("applying", expected)
        try:
            write_file(fd, desired)
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                time.sleep(3)
                try:
                    if loaded() == expected:
                        return
                except (OSError, http.client.HTTPException, RuntimeError) as error:
                    print("checking reload:", error)
            raise TimeoutError("API server did not confirm reload")
        except Exception:
            write_file(fd, previous)
            print("restored", digest(previous))
            raise


def main():
    signal.signal(signal.SIGTERM, lambda *_: STOP.set())
    READY.unlink(missing_ok=True)
    while not STOP.is_set():
        try:
            reconcile()
            if not READY.exists():
                print("verified", os.environ["CONFIG_SHA256"])
                READY.touch()
            STOP.wait(120)
        except Exception as error:
            READY.unlink(missing_ok=True)
            print("not ready:", error)
            STOP.wait(60)


if __name__ == "__main__":
    main()
