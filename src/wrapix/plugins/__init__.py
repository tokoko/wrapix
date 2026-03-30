"""Plugin system for cage.

Plugins run at cage activation time and return fields to merge into the
sandbox config. Built-in plugins are Python functions. External plugins
are executables that read JSON config on stdin and write JSON result on
stdout.

Plugin result schema:
{
    "env": {"KEY": "value", ...},         # env vars to set inside sandbox
    "fs": {
        "ro_bind": ["/path", ...],        # read-only mounts to add
        "bind": ["/path", ...],           # read-write mounts to add
    },
    "cleanup": [callable, ...],           # internal only — atexit handlers
}
"""

import json
import shutil
import subprocess
import sys
from typing import Any, Callable

# Registry of built-in plugins: name -> function(config) -> result dict
_BUILTINS: dict[str, Callable[[dict], dict]] = {}


def builtin(name: str):
    """Decorator to register a built-in plugin."""
    def decorator(fn: Callable[[dict], dict]):
        _BUILTINS[name] = fn
        return fn
    return decorator


# Import built-in plugins to trigger registration
from . import pixi as _pixi            # noqa: F401, E402
from . import github as _github        # noqa: F401, E402
from . import docker as _docker        # noqa: F401, E402
from . import claude_code as _claude   # noqa: F401, E402
from . import oci as _oci              # noqa: F401, E402


def resolve(name: str, config: dict[str, Any]) -> dict:
    """Run a plugin by name with the given config.

    Checks built-ins first, then looks for an external executable
    named wrapix-plugin-{name} on PATH.

    Returns a result dict with optional 'env', 'fs', 'cleanup' keys.
    """
    if name in _BUILTINS:
        return _BUILTINS[name](config)

    return _run_external(name, config)


def _run_external(name: str, config: dict[str, Any]) -> dict:
    """Run an external plugin via the JSON stdin/stdout protocol."""
    exe = shutil.which(f"wrapix-plugin-{name}")
    if exe is None:
        print(f"error: unknown plugin '{name}' (not built-in, "
              f"'wrapix-plugin-{name}' not found on PATH)", file=sys.stderr)
        sys.exit(1)

    result = subprocess.run(
        [exe],
        input=json.dumps(config).encode(),
        capture_output=True,
    )

    if result.returncode != 0:
        stderr = result.stderr.decode().strip()
        print(f"error: plugin '{name}' failed: {stderr}", file=sys.stderr)
        sys.exit(1)

    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as e:
        print(f"error: plugin '{name}' returned invalid JSON: {e}", file=sys.stderr)
        sys.exit(1)


def run_plugins(plugins_config: list[dict], cage_config: dict) -> dict:
    """Run all configured plugins and merge their results into cage_config.

    Each plugin entry: {"name": "github", "config": {...}}
    """
    import copy
    config = copy.deepcopy(cage_config)

    for plugin in plugins_config:
        name = plugin["name"]
        plugin_cfg = plugin.get("config", {})

        # Pass the full cage config so plugins can read fs.bind etc.
        plugin_cfg["_wrapix"] = {
            "fs_bind": config["fs"].get("bind", []),
            "fs_ro_bind": config["fs"].get("ro_bind", []),
        }

        result = resolve(name, plugin_cfg)

        # Merge env vars
        if "env" in result:
            config.setdefault("env", {}).setdefault("set", {})
            config["env"]["set"].update(result["env"])

        # Merge filesystem mounts
        if "fs" in result:
            for key in ("ro_bind", "bind"):
                if key in result["fs"]:
                    existing = config["fs"].get(key, [])
                    for path in result["fs"][key]:
                        if path not in existing:
                            existing.append(path)
                    config["fs"][key] = existing

        # Merge mapped binds (src:dest pairs, e.g. from OCI plugin)
        if "fs" in result and "ro_bind_mapped" in result["fs"]:
            existing = config["fs"].setdefault("ro_bind_mapped", [])
            for entry in result["fs"]["ro_bind_mapped"]:
                if entry not in existing:
                    existing.append(entry)

        # Merge expose entries (resolved symlinks from plugins)
        if "expose" in result:
            from pathlib import Path
            existing_expose = config["fs"].get("expose", [])
            for entry in result["expose"]:
                existing_expose.append({
                    "src": entry["real"],
                    "dest": entry["apparent"],
                })
            config["fs"]["expose"] = existing_expose

    return config
