"""Pixi environment manager plugin.

Runs pixi install + shell-hook outside the sandbox, then returns the
env vars and prefix path to mount read-only inside the cage.
"""

import subprocess
from pathlib import Path

from . import builtin


@builtin("pixi")
def run(config: dict) -> dict:
    """Resolve pixi environment and return activation env vars + prefix mount."""
    environment = config.get("environment")
    env_flag = f" -e {environment}" if environment else ""
    install_cmd = config.get("install_cmd", f"pixi install{env_flag}")
    hook_cmd = config.get("shell_hook_cmd", f"pixi shell-hook{env_flag}")

    # Ensure environment is up to date
    subprocess.run(install_cmd, shell=True, check=True)

    # Get activation env vars
    result = subprocess.run(
        hook_cmd, shell=True,
        capture_output=True, text=True, check=True,
    )

    env_vars = {}
    for line in result.stdout.strip().splitlines():
        if line.startswith("export "):
            line = line[len("export "):]
            key, _, val = line.partition("=")
            val = val.strip('"').strip("'")
            env_vars[key] = val

    fs = {"ro_bind": [], "bind": []}

    # Mount pixi binary read-only
    pixi_home = Path.home() / ".pixi"
    if pixi_home.exists():
        fs["ro_bind"].append(str(pixi_home))

    # Mount pixi cache read-write
    pixi_cache = Path.home() / ".local" / "share" / "pixi"
    if pixi_cache.exists():
        fs["bind"].append(str(pixi_cache))

    # Mount env prefix read-only
    prefix = env_vars.get("CONDA_PREFIX", "")
    if prefix and Path(prefix).exists():
        fs["ro_bind"].append(prefix)

    return {"env": env_vars, "fs": fs}
