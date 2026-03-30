"""Generate and execute bwrap commands from resolved sandbox config."""

import os
import shutil
import sys
from pathlib import Path


def build_args(config: dict) -> list[str]:
    """Build bwrap argument list from resolved config."""
    args = []
    seen_paths = set()

    def _add_once(flag: str, path: str) -> None:
        if path not in seen_paths:
            seen_paths.add(path)
            if flag == "--bind":
                args.extend(["--bind", path, path])
            elif flag == "--ro-bind":
                args.extend(["--ro-bind", path, path])
            elif flag == "--tmpfs":
                args.extend(["--tmpfs", path])

    # Ensure $HOME exists as an empty dir so we can mount things inside it
    home = os.environ.get("HOME", "")
    if home:
        args.extend(["--dir", home])

    # Filesystem: mapped read-only binds (src:dest, e.g. from OCI image)
    for entry in config["fs"].get("ro_bind_mapped", []):
        src, dest = entry.split(":", 1)
        if Path(src).exists():
            args.extend(["--ro-bind", src, dest])
            seen_paths.add(dest)

    # Filesystem: read-only binds (skip children of already-mounted paths)
    for path in config["fs"]["ro_bind"]:
        if Path(path).exists():
            if any(path.startswith(sp + "/") or path == sp for sp in seen_paths):
                continue
            _add_once("--ro-bind", path)

    # Filesystem: read-write binds
    for path in config["fs"]["bind"]:
        p = Path(path)
        if not p.exists():
            p.mkdir(parents=True, exist_ok=True)
        _add_once("--bind", path)

    # Filesystem: expose (resolved symlinks — src is real target, dest is original path)
    dirs_created = set()
    for entry in config["fs"].get("expose", []):
        src, dest = entry["src"], entry["dest"]
        if src == dest:
            # Not a symlink, already handled by ro_bind
            continue
        parent = str(Path(dest).parent)
        if parent not in seen_paths and parent not in dirs_created:
            args.extend(["--dir", parent])
            dirs_created.add(parent)
        args.extend(["--ro-bind", src, dest])

    # Filesystem: deny (mask with tmpfs)
    for path in config["fs"]["deny"]:
        if Path(path).exists():
            _add_once("--tmpfs", path)

    # Essential mounts
    args.extend(["--proc", "/proc"])
    args.extend(["--dev", "/dev"])
    args.extend(["--ro-bind", "/sys", "/sys"])
    args.extend(["--tmpfs", "/tmp"])

    # XDG_RUNTIME_DIR (needed for IPC, auth tokens, etc.)
    xdg_runtime = os.environ.get("XDG_RUNTIME_DIR")
    if xdg_runtime and Path(xdg_runtime).exists():
        _add_once("--bind", xdg_runtime)

    # Top-level symlinks (e.g. /lib -> /usr/lib on modern distros)
    # Only needed when host system dirs are mounted (dev preset).
    # Skipped entirely if OCI image provides system dirs.
    has_mapped_binds = bool(config["fs"].get("ro_bind_mapped"))
    if not has_mapped_binds:
        for link in ["/lib", "/lib64", "/bin", "/sbin"]:
            if link in seen_paths:
                continue
            target = Path(link)
            if target.is_symlink():
                real = os.readlink(link)
                args.extend(["--symlink", real, link])
            elif target.is_dir():
                args.extend(["--ro-bind", link, link])

    # Process isolation
    proc_cfg = config.get("process", {})
    if proc_cfg.get("die_with_parent", True):
        args.append("--die-with-parent")
    if proc_cfg.get("unshare_pid", True):
        args.append("--unshare-pid")

    # Network
    net_cfg = config.get("network", {})
    if net_cfg.get("access", "host") == "none":
        args.append("--unshare-net")

    # Environment
    env_cfg = config.get("env", {})
    if env_cfg.get("clear", False):
        args.append("--clearenv")
        for var in env_cfg.get("keep", []):
            val = os.environ.get(var)
            if val is not None:
                args.extend(["--setenv", var, val])
    else:
        for var in env_cfg.get("unset", []):
            args.extend(["--unsetenv", var])

    for var, val in env_cfg.get("set", {}).items():
        args.extend(["--setenv", var, val])

    return args


def build_command(config: dict, command: list[str] | None = None) -> list[str]:
    """Build the full bwrap command line."""
    bwrap = shutil.which("bwrap")
    if bwrap is None:
        print("error: bwrap not found. Install bubblewrap:", file=sys.stderr)
        print("  sudo apt install bubblewrap", file=sys.stderr)
        sys.exit(1)

    args = build_args(config)

    if command is None:
        shell = os.environ.get("SHELL", "/bin/bash")
        command = [shell]

    return [bwrap] + args + ["--"] + command


def exec_sandbox(config: dict, command: list[str] | None = None) -> None:
    """Run the bwrap sandbox. Uses subprocess.run so atexit handlers fire for cleanup."""
    import subprocess
    cmd = build_command(config, command)
    result = subprocess.run(cmd)
    sys.exit(result.returncode)
