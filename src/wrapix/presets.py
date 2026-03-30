"""Built-in sandbox presets for cage."""

from pathlib import Path

HOME = str(Path.home())


def _home(path: str) -> str:
    return str(Path.home() / path)


# Credentials that should be denied by default in agent-facing presets
_CREDENTIAL_PATHS = [
    _home(".ssh"),
    _home(".aws"),
    _home(".config/gcloud"),
    _home(".gnupg"),
    _home(".docker"),
    _home(".kube"),
    _home(".cargo/credentials.toml"),
    _home(".npmrc"),
    _home(".netrc"),
]

# System mounts needed for most programs to work
_SYSTEM_RO = [
    "/usr",
    "/lib",
    "/lib64",
    "/bin",
    "/sbin",
    "/etc",
]

# Always-on base config applied before any presets.
# No filesystem mounts — those are a policy choice for presets/plugins.
# Only provides process defaults, env defaults, and empty fs lists.
BASE = {
    "fs": {
        "ro_bind": [],
        "bind": [],
        "expose": [],
        "deny": [],
    },
    "network": {"access": "host"},
    "process": {
        "die_with_parent": True,
        "unshare_pid": True,
    },
    "env": {
        "clear": False,
        "keep": [
            "HOME",
            "USER",
            "PATH",
            "LANG",
            "TERM",
            "EDITOR",
            "SHELL",
            "XDG_RUNTIME_DIR",
        ],
        "set": {"WRAPIX": "1"},
        "unset": [],
    },
}


PRESET_DESCRIPTIONS = {
    "dev": {
        "summary": "System mounts + credential denial",
        "network": "host",
        "details": [
            "System libraries and tools (ro): /usr, /lib, /bin, /sbin, /etc",
            "Credentials denied (~/.ssh, ~/.aws, ~/.gnupg, ~/.docker, ~/.kube, ...)",
            "Unsets AWS_PROFILE, KUBECONFIG",
        ],
    },
    "minimal": {
        "summary": "Locked-down — no /etc, no network, clean env, home denied",
        "network": "none",
        "details": [
            "Entire home directory denied",
            "No network",
            "Environment cleared, only PATH and TERM kept",
        ],
    },
}

PRESETS = {
    # Dev — system mounts + credential denial
    "dev": {
        "fs": {
            "ro_bind": _SYSTEM_RO[:],
            "deny": _CREDENTIAL_PATHS[:],
        },
        "env": {
            "unset": ["AWS_PROFILE", "KUBECONFIG"],
        },
    },
    # Minimal — override base for maximum lockdown
    "minimal": {
        "fs": {
            "ro_bind": [
                "/usr",
                "/lib",
                "/lib64",
                "/bin",
                "/sbin",
            ],
            "deny": [HOME],
        },
        "network": {"access": "none"},
        "env": {
            "clear": True,
            "keep": ["PATH", "TERM"],
            "set": {"WRAPIX": "1", "HOME": "/tmp"},
        },
    },
}
