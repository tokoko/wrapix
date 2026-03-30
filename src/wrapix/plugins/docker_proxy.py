"""Per-session Docker socket proxy management."""

import atexit
import os
import subprocess
import time
from pathlib import Path

PROXY_IMAGE = "docker.io/wollomatic/socket-proxy:1"

# API allowlist patterns
_ALLOW_GET = "^/(v[0-9.]+/)?(containers|images|networks|volumes|_ping|version|info|events|distribution)(/.*)?$"
_ALLOW_POST_NO_EXEC = "^/(v[0-9.]+/)?(containers/(create|[a-f0-9]+/(start|stop|kill|wait|attach|restart|resize|logs))|images/(create|[a-f0-9a-z:._-]+/tag)|networks/(create|[a-f0-9]+/(connect|disconnect)))$"
_ALLOW_POST_WITH_EXEC = "^/(v[0-9.]+/)?(containers/(create|[a-f0-9]+/(start|stop|kill|wait|attach|restart|resize|logs|exec))|images/(create|[a-f0-9a-z:._-]+/tag)|networks/(create|[a-f0-9]+/(connect|disconnect))|exec/[a-f0-9]+/(start|resize|json))$"
_ALLOW_DELETE = "^/(v[0-9.]+/)?(containers|images|networks|volumes)/.*$"
_ALLOW_HEAD = "^/(v[0-9.]+/)?_ping$"


def _docker_available() -> bool:
    return subprocess.run(
        ["docker", "info"], capture_output=True,
    ).returncode == 0


def _get_docker_gid() -> str | None:
    result = subprocess.run(
        ["getent", "group", "docker"],
        capture_output=True, text=True,
    )
    if result.returncode == 0:
        return result.stdout.strip().split(":")[2]
    return None


def start_session_proxy(
    session_id: str,
    allow_mounts: list[str],
    allow_exec: bool = False,
) -> Path | None:
    """Start a per-session Docker socket proxy.

    Returns the path to the filtered socket, or None if Docker isn't available.
    """
    if not _docker_available():
        return None

    xdg = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    socket_dir = Path(xdg) / "wrapix" / session_id
    socket_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(socket_dir, 0o777)

    socket_path = socket_dir / "docker.sock"
    container_name = f"wrapix-proxy-{session_id}"

    # Clean up any stale container with this name
    subprocess.run(["docker", "rm", "-f", container_name], capture_output=True)

    gid = _get_docker_gid()
    group_add = ["--group-add", gid] if gid else []

    cmd = [
        "docker", "run", "-d",
        "--name", container_name,
        "--rm",
        *group_add,
        "-v", "/var/run/docker.sock:/var/run/docker.sock:ro",
        "-v", f"{socket_dir}:/run/proxy",
        PROXY_IMAGE,
        "-socketpath", "/var/run/docker.sock",
        "-proxysocketendpoint", "/run/proxy/docker.sock",
        "-proxysocketendpointfilemode", "0666",
        "-allowbindmountfrom", ",".join(allow_mounts),
        "-allowGET", _ALLOW_GET,
        "-allowPOST", _ALLOW_POST_WITH_EXEC if allow_exec else _ALLOW_POST_NO_EXEC,
        "-allowDELETE", _ALLOW_DELETE,
        "-allowHEAD", _ALLOW_HEAD,
        "-loglevel", "INFO",
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"warning: failed to start docker proxy: {result.stderr.strip()}", flush=True)
        return None

    # Register cleanup for when this process exits
    atexit.register(_stop_proxy, container_name, socket_dir)

    # Wait for socket
    for _ in range(20):
        if socket_path.exists():
            return socket_path
        time.sleep(0.25)

    # Socket didn't appear — check logs
    logs = subprocess.run(
        ["docker", "logs", container_name],
        capture_output=True, text=True,
    )
    print(f"warning: docker proxy socket not ready. Logs: {logs.stderr.strip()}", flush=True)
    _stop_proxy(container_name, socket_dir)
    return None


def _stop_proxy(container_name: str, socket_dir: Path) -> None:
    """Stop the proxy container and clean up the socket directory."""
    subprocess.run(
        ["docker", "rm", "-f", container_name],
        capture_output=True,
    )
    # Clean up socket dir
    try:
        for f in socket_dir.iterdir():
            f.unlink()
        socket_dir.rmdir()
    except OSError:
        pass
