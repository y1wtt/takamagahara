"""Hourly Minecraft backup sidecar. All RCON traffic stays on loopback."""
import fcntl
import os
import signal
import socket
import struct
import subprocess
import time
import traceback
from pathlib import Path

DATA = Path("/data")
PENDING = Path("/tmp/save-on-required")
RESTIC = "/tools/restic"


def packet(stream, kind, text):
    body = struct.pack("<ii", 1, kind) + text.encode() + b"\0\0"
    stream.write(struct.pack("<i", len(body)) + body)
    size, = struct.unpack("<i", stream.read(4))
    if not 10 <= size <= 65536:
        raise ValueError("invalid RCON response size")
    reply = stream.read(size)
    if len(reply) != size or struct.unpack_from("<i", reply)[0] != 1:
        raise ValueError("RCON authentication or request failed")
    return reply[8:-2].decode()


def command(name, expected):
    password = next(line.partition("=")[2] for line in
                    (DATA / "server.properties").read_text().splitlines()
                    if line.startswith("rcon.password="))
    with socket.create_connection(("127.0.0.1", 25575), timeout=30) as sock:
        with sock.makefile("rwb", buffering=0) as stream:
            packet(stream, 3, password)
            reply = packet(stream, 2, name)
    if not any(message in reply.lower() for message in expected):
        raise RuntimeError(f"{name} failed: {reply!r}")


def resume():
    while PENDING.exists():
        try:
            command("save-on", ("saving is now enabled", "already turned on", "already enabled"))
            PENDING.unlink()
            print("Automatic saving enabled")
        except Exception:
            traceback.print_exc()
            time.sleep(5)


def restic(*args, timeout=1800):
    subprocess.run([RESTIC, *args], check=True, timeout=timeout)


def backup():
    with open("/tmp/minecraft-backup.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        resume()
        snapshot()


def snapshot():
    repo = Path(os.environ["RESTIC_REPOSITORY"])
    if not (repo / "config").exists():
        if repo.exists() and any(repo.iterdir()):
            raise RuntimeError("Refusing to initialize nonempty repository")
        restic("init")
    restic("snapshots", "--latest", "1")
    if not (DATA / "world" / "level.dat").is_file():
        raise RuntimeError("Missing world/level.dat")
    try:
        PENDING.touch()
        command("save-off", ("saving is now disabled",))
        command("save-all flush", ("saved the game", "saved the world"))
        restic("backup", "--host", "minecraft", "--one-file-system",
               "--iexclude", str(DATA / "plugins/dynmap*"),
               "--iexclude", str(DATA / ".bedrock/dynmap*"),
               "--exclude", str(DATA / "logs/latest.log"), str(DATA), timeout=900)
    finally:
        resume()
    print("Minecraft snapshot complete")
    restic("forget", "--host", "minecraft", "--keep-hourly", "48",
           "--keep-daily", "30", "--keep-weekly", "12")
    if time.gmtime().tm_hour == 19:  # 04:00 JST
        restic("prune")
        restic("check")


def stop(*_):
    raise SystemExit


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    resume()  # emptyDir survives a sidecar crash
    if not (Path(os.environ["RESTIC_REPOSITORY"]) / "config").exists():
        for _ in range(120):
            try:
                command("list", ("players online", "players of a max", "players out of"))
            except (OSError, RuntimeError, ValueError, struct.error):
                time.sleep(5)
                continue
            try:
                backup()
            except Exception:
                traceback.print_exc()
            break
    while True:
        time.sleep(3600 - time.time() % 3600)
        try:
            backup()
        except Exception:
            traceback.print_exc()
