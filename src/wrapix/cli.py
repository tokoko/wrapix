"""CLI entrypoint for cage."""

import argparse
import os
import shlex
import subprocess
import sys
from pathlib import Path

from .bwrap import build_command, exec_sandbox
from .config import load_config
from .plugins import run_plugins
from .presets import PRESETS, PRESET_DESCRIPTIONS

APPARMOR_PROFILE = """\
# AppArmor profile to allow bwrap to create user namespaces.
# Required on Ubuntu 24.04+ where apparmor_restrict_unprivileged_userns=1.

abi <abi/4.0>,
include <tunables/global>

profile bwrap /usr/bin/bwrap flags=(unconfined) {
  userns,

  include if exists <local/bwrap>
}
"""

APPARMOR_PROFILE_PATH = Path("/etc/apparmor.d/bwrap")


def check_apparmor() -> bool:
    """Check if AppArmor restricts unprivileged user namespaces."""
    restrict = Path("/proc/sys/kernel/apparmor_restrict_unprivileged_userns")
    if not restrict.exists():
        return True
    try:
        return restrict.read_text().strip() != "1"
    except OSError:
        return True


def setup_apparmor() -> None:
    """Install AppArmor profile for bwrap."""
    if APPARMOR_PROFILE_PATH.exists():
        print("AppArmor profile already exists at", APPARMOR_PROFILE_PATH)
        return

    print("Ubuntu 24.04+ restricts unprivileged user namespaces via AppArmor.")
    print("An AppArmor profile is needed to allow bwrap to work.")
    print(f"\nWill create: {APPARMOR_PROFILE_PATH}")
    print("This requires sudo.\n")

    try:
        subprocess.run(
            ["sudo", "tee", str(APPARMOR_PROFILE_PATH)],
            input=APPARMOR_PROFILE.encode(),
            stdout=subprocess.DEVNULL,
            check=True,
        )
        subprocess.run(
            ["sudo", "apparmor_parser", "-r", str(APPARMOR_PROFILE_PATH)],
            check=True,
        )
        print("AppArmor profile installed and loaded.")
    except subprocess.CalledProcessError:
        print("error: failed to install AppArmor profile", file=sys.stderr)
        sys.exit(1)


def show_presets(name: str | None = None) -> None:
    """List presets or show details for a specific one."""
    if name is not None:
        if name not in PRESETS:
            print(f"Unknown preset: {name!r}. Available: {', '.join(PRESETS)}", file=sys.stderr)
            sys.exit(1)
        desc = PRESET_DESCRIPTIONS[name]
        print(f"{name}: {desc['summary']}")
        print(f"  network: {desc['network']}")
        print()
        for line in desc["details"]:
            print(f"  - {line}")

        preset = PRESETS[name]
        print(f"\n  fs.ro-bind:  {len(preset['fs'].get('ro_bind', []))} paths")
        print(f"  fs.bind:     {len(preset['fs'].get('bind', []))} paths")
        print(f"  fs.expose:   {len(preset['fs'].get('expose', []))} paths")
        print(f"  fs.deny:     {len(preset['fs'].get('deny', []))} paths")
        return

    for pname, desc in PRESET_DESCRIPTIONS.items():
        print(f"  {pname:15s} {desc['summary']}")
    print(f"\nRun 'wrapix presets <name>' for details.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="wrapix",
        description="Sandboxed environments for AI coding agents",
    )
    parser.add_argument(
        "--config", "-c",
        default=None,
        help="Path to wrapix.toml (default: ./wrapix.toml)",
    )
    parser.add_argument(
        "--set", "-s",
        action="append",
        default=[],
        metavar="PLUGIN.KEY=VALUE",
        help="Override plugin config (e.g. --set pixi.environment=dev)",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("shell", help="Enter a sandboxed shell")

    run_parser = sub.add_parser("run", help="Run a command in the sandbox")
    run_parser.add_argument("cmd", nargs=argparse.REMAINDER, help="Command to run")

    sub.add_parser("dry-run", help="Print the bwrap command without executing")
    sub.add_parser("setup", help="Install AppArmor profile for bwrap (requires sudo)")

    presets_parser = sub.add_parser("presets", help="List available presets")
    presets_parser.add_argument("name", nargs="?", help="Show details for a specific preset")

    args = parser.parse_args(argv)

    if args.command == "setup":
        setup_apparmor()
        return

    if args.command == "presets":
        show_presets(args.name)
        return

    config = load_config(config_path=args.config)

    if not check_apparmor() and not APPARMOR_PROFILE_PATH.exists():
        print("error: AppArmor restricts bwrap user namespaces.", file=sys.stderr)
        print("Run 'wrapix setup' first to install the AppArmor profile.", file=sys.stderr)
        sys.exit(1)

    # Apply CLI overrides to plugin configs
    for override in args.set:
        if "=" not in override:
            print(f"error: invalid --set format: {override!r} (expected PLUGIN.KEY=VALUE)", file=sys.stderr)
            sys.exit(1)
        path, _, value = override.partition("=")
        parts = path.split(".")
        if len(parts) < 2:
            print(f"error: invalid --set format: {override!r} (expected PLUGIN.KEY=VALUE)", file=sys.stderr)
            sys.exit(1)
        plugin_name = parts[0]
        for plugin in config.get("plugins", []):
            if plugin["name"] == plugin_name:
                # Navigate/create nested keys
                target = plugin["config"]
                for key in parts[1:-1]:
                    target = target.setdefault(key, {})
                target[parts[-1]] = value
                break
        else:
            print(f"error: plugin '{plugin_name}' not found in config", file=sys.stderr)
            sys.exit(1)

    # Run all configured plugins
    config = run_plugins(config.get("plugins", []), config)

    shell = os.environ.get("SHELL", "/bin/bash")

    if args.command == "dry-run":
        cmd = build_command(config, [shell])
        print(shlex.join(cmd))
    elif args.command == "shell":
        exec_sandbox(config, [shell])
    elif args.command == "run":
        cmd = args.cmd
        if cmd and cmd[0] == "--":
            cmd = cmd[1:]
        if not cmd:
            print("error: no command specified", file=sys.stderr)
            sys.exit(1)
        exec_sandbox(config, cmd)


if __name__ == "__main__":
    main()
