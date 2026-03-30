"""Parse wrapix.toml and merge with presets."""

import copy
import tomllib
from pathlib import Path

from .presets import BASE, PRESETS


def expand_path(p: str, resolve: bool = True) -> str:
    expanded = Path(p).expanduser()
    if resolve:
        return str(expanded.resolve())
    return str(expanded)


def _deep_merge(base: dict, override: dict) -> dict:
    """Merge override into base. Lists are extended (deduplicated), dicts recurse."""
    result = copy.deepcopy(base)
    for key, val in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(val, dict):
            result[key] = _deep_merge(result[key], val)
        elif key in result and isinstance(result[key], list) and isinstance(val, list):
            merged = list(result[key])
            for item in val:
                if item not in merged:
                    merged.append(item)
            result[key] = merged
        else:
            result[key] = copy.deepcopy(val)
    return result


def _normalize_toml_keys(d: dict) -> dict:
    """Convert TOML kebab-case keys (ro-bind) to snake_case (ro_bind)."""
    out = {}
    for k, v in d.items():
        nk = k.replace("-", "_")
        if isinstance(v, dict):
            out[nk] = _normalize_toml_keys(v)
        else:
            out[nk] = v
    return out


def load_config(config_path: str | None = None, cwd: str | None = None) -> dict:
    """Load and resolve sandbox config from wrapix.toml."""
    if config_path is None:
        config_path = "wrapix.toml"
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Config not found: {path}")

    with open(path, "rb") as f:
        toml_data = tomllib.load(f)

    sandbox_raw = toml_data.get("sandbox")
    if sandbox_raw is None:
        raise ValueError("No [sandbox] section found in wrapix.toml")

    sandbox = _normalize_toml_keys(sandbox_raw)

    # Support both singular "preset" and plural "presets"
    preset_names = sandbox.pop("presets", None) or sandbox.pop("preset", None)
    if preset_names is None:
        preset_names = []
    elif isinstance(preset_names, str):
        preset_names = [preset_names]

    for name in preset_names:
        if name not in PRESETS:
            raise ValueError(f"Unknown preset: {name!r}. Available: {list(PRESETS)}")

    # Start from base, layer presets left-to-right, then user overrides on top
    config = copy.deepcopy(BASE)
    for name in preset_names:
        config = _deep_merge(config, PRESETS[name])
    config = _deep_merge(config, sandbox)

    # Preserve which presets were used
    config["presets"] = preset_names

    if cwd is None:
        cwd = str(Path.cwd())
    project_dir = str(Path(cwd).resolve())

    # Ensure project dir is in bind list
    binds = config["fs"].get("bind", [])
    if project_dir not in [expand_path(b) for b in binds]:
        binds.insert(0, project_dir)
    config["fs"]["bind"] = binds

    # Expand all paths
    config["fs"]["ro_bind"] = [expand_path(p) for p in config["fs"].get("ro_bind", [])]
    config["fs"]["bind"] = [expand_path(p) for p in config["fs"]["bind"]]
    config["fs"]["deny"] = [expand_path(p) for p in config["fs"].get("deny", [])]

    # Resolve expose entries: follow symlinks to find the real target,
    # then generate the appropriate binds at the original location.
    expose_raw = config["fs"].pop("expose", [])
    resolved_expose = []
    for raw in expose_raw:
        p = Path(raw).expanduser()
        if not p.exists():
            continue
        real = str(p.resolve())
        apparent = str(p.absolute())
        resolved_expose.append({"src": real, "dest": apparent})
        if real != apparent:
            real_parent = str(Path(real).parent)
            if real_parent not in config["fs"]["ro_bind"]:
                config["fs"]["ro_bind"].append(real_parent)
    config["fs"]["expose"] = resolved_expose

    # Parse [plugins.*] — each key is a plugin name, value is its config
    plugins_raw = toml_data.get("plugins", {})
    config["plugins"] = [
        {"name": name, "config": _normalize_toml_keys(cfg) if isinstance(cfg, dict) else {}}
        for name, cfg in plugins_raw.items()
    ]

    return config
