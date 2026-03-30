"""Docker socket proxy plugin.

Starts a per-session filtered Docker socket proxy and returns
DOCKER_HOST env var pointing to the filtered socket.
"""

import sys
import uuid

from . import builtin


@builtin("docker")
def run(config: dict) -> dict:
    """Start a per-session Docker socket proxy."""
    from .docker_proxy import start_session_proxy

    # Build mount allowlist from cage's own writable paths
    cage_info = config.get("_wrapix", {})
    allow_mounts = list(cage_info.get("fs_bind", []))
    if "/tmp" not in allow_mounts:
        allow_mounts.append("/tmp")

    # Add extra dirs from plugin config
    from pathlib import Path
    for extra in config.get("extra_allow_mounts", []):
        expanded = str(Path(extra).expanduser().resolve())
        if expanded not in allow_mounts:
            allow_mounts.append(expanded)

    allow_exec = config.get("allow_exec", False)

    session_id = uuid.uuid4().hex[:12]
    socket_path = start_session_proxy(session_id, allow_mounts, allow_exec=allow_exec)

    if socket_path is None:
        print("warning: docker plugin failed to start proxy", file=sys.stderr)
        return {}

    return {
        "env": {
            "DOCKER_HOST": f"unix://{socket_path}",
            "TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE": str(socket_path),
        },
    }
