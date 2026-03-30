"""Claude Code agent plugin.

Exposes the claude binary and config dirs, and optionally injects
sandbox-aware instructions into the project's CLAUDE.md.
"""

import os
import sys
from pathlib import Path

from . import builtin


def _find_claude() -> tuple[str, str] | None:
    """Find claude binary, return (apparent_path, real_path) or None."""
    # Check common locations
    for candidate in [
        Path.home() / ".local" / "bin" / "claude",
        Path("/usr/local/bin/claude"),
        Path("/usr/bin/claude"),
    ]:
        if candidate.exists():
            return str(candidate), str(candidate.resolve())

    # Fall back to PATH
    import shutil
    found = shutil.which("claude")
    if found:
        return found, str(Path(found).resolve())

    return None


@builtin("claude")
def run(config: dict) -> dict:
    """Set up Claude Code inside the cage."""
    env = {}
    fs = {"ro_bind": [], "bind": []}
    expose = []

    # Find and expose claude binary
    claude = _find_claude()
    if claude is None:
        print("warning: claude-code plugin: claude binary not found", file=sys.stderr)
        return {}

    apparent, real = claude
    if apparent != real:
        # Symlink — need expose logic. The parent dir of the real binary
        # needs to be ro-bound, and we report it for the expose mechanism.
        real_parent = str(Path(real).parent)
        fs["ro_bind"].append(real_parent)
        expose.append({"apparent": apparent, "real": real})
    else:
        fs["ro_bind"].append(apparent)

    # Mount claude config dirs
    claude_dir = Path.home() / ".claude"
    claude_json = Path.home() / ".claude.json"

    if claude_dir.exists():
        fs["bind"].append(str(claude_dir))
    if claude_json.exists():
        fs["bind"].append(str(claude_json))

    # Inject sandbox-aware context
    inject_context = config.get("inject_context", True)
    if inject_context:
        cage_info = config.get("_wrapix", {})
        context = _build_context(cage_info)
        if context:
            env["CLAUDE_CODE_CAGE_CONTEXT"] = context

    result = {"env": env, "fs": fs}

    # Pass expose info back — the plugin system will need to handle this
    if expose:
        result["expose"] = expose

    return result


def _build_context(cage_info: dict) -> str:
    """Build a context string describing the sandbox environment."""
    lines = [
        "You are running inside a wrapix sandbox.",
        "Sensitive credentials (~/.ssh, ~/.aws, ~/.gnupg) are not accessible.",
        "Git credentials are ephemeral tokens — do not cache or store them.",
    ]

    fs_bind = cage_info.get("fs_bind", [])
    if fs_bind:
        lines.append(f"Writable directories: {', '.join(fs_bind)}")

    return " ".join(lines)
