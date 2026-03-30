# wrapix

Sandboxed environments for AI coding agents.

Wrapix uses [bubblewrap](https://github.com/containers/bubblewrap) to create lightweight sandboxes that give agents (Claude Code, Codex, Aider, etc.) access to your project and dev tools while blocking access to credentials, other projects, and sensitive host files.

## What it does

- Mounts your project directory read-write, system tools read-only
- Masks credentials (`~/.ssh`, `~/.aws`, `~/.gnupg`, `~/.docker`, `~/.kube`)
- Plugin system for tool integrations — claude, pixi, docker, github, or your own
- Mints short-lived GitHub tokens instead of exposing your credentials
- Filters Docker socket access — blocks `exec` and restricts bind mounts
- Cleans up automatically when the session ends

## Install

Requires Linux with bubblewrap installed.

```bash
# Install bubblewrap
sudo apt install bubblewrap   # Debian/Ubuntu
sudo dnf install bubblewrap   # Fedora

# Install wrapix
pip install -e .
# or
uv pip install -e .

# One-time setup (Ubuntu 24.04+ only — AppArmor profile for bwrap)
wrapix setup
```

## Quick start

Create a `wrapix.toml` in your project:

```toml
[sandbox]
presets = ["dev"]

[plugins.claude]
[plugins.pixi]
```

Then:

```bash
wrapix shell              # sandboxed shell
wrapix run -- claude      # run claude inside the sandbox
wrapix run -- make test   # run any command
wrapix dry-run            # show the bwrap command without executing
```

## Configuration

### Base layer

Every wrapix session starts with a base that provides:
- System libraries read-only (`/usr`, `/lib`, `/bin`, `/sbin`, `/etc`)
- Project directory read-write
- `/proc`, `/dev`, `/sys`, `/tmp`
- Host network
- `WRAPIX=1` env var

This is always on — no configuration needed.

### Presets

Presets add static policies on top of the base. List available presets:

```bash
wrapix presets
wrapix presets dev
```

| Preset | What it provides |
|---|---|
| `dev` | Denies credentials (`~/.ssh`, `~/.aws`, `~/.gnupg`, ...), unsets `AWS_PROFILE`/`KUBECONFIG` |
| `minimal` | No network, clean env, entire home denied |

```toml
[sandbox]
presets = ["dev"]
```

### Plugins

Plugins handle runtime integrations — tool setup, credential minting, service lifecycle. Built-in plugins:

| Plugin | What it does |
|---|---|
| `pixi` | Runs `pixi install` + `pixi shell-hook`, mounts binary and env prefix |
| `claude` | Finds claude binary, mounts config dirs, injects sandbox context |
| `github` | Mints short-lived GitHub App installation token (1h TTL) |
| `docker` | Starts per-session filtered Docker socket proxy |

```toml
[plugins.pixi]

[plugins.claude]

[plugins.github]
app-id = 12345
installation-id = 67890
private-key = "~/.wrapix/github-app-key.pem"
permissions = { contents = "write" }

[plugins.docker]
```

External plugins are also supported — any `wrapix-plugin-<name>` executable on PATH that reads JSON config on stdin and writes JSON result on stdout.

### CLI overrides

Override any plugin config from the command line with `--set`:

```bash
wrapix --set pixi.environment=test shell
wrapix --set docker.allow-exec=true run -- make test
wrapix --set github.permissions.contents=read shell
```

### Filesystem overrides

```toml
[sandbox.fs]
ro-bind = ["~/.config/git"]              # additional read-only mounts
bind = ["~/data"]                        # additional read-write mounts
expose = ["~/.local/bin/my-tool"]        # expose a binary (resolves symlinks)
deny = ["~/.config/sensitive"]           # mask with empty tmpfs
```

## Plugin details

### pixi

Resolves a pixi environment outside the sandbox, then mounts the env prefix read-only and injects activation env vars.

```toml
[plugins.pixi]
environment = "dev"    # optional: pixi environment name (default: default)
```

```bash
wrapix --set pixi.environment=test shell   # override from CLI
```

### claude

Finds the claude binary (follows symlinks), mounts `~/.claude/` and `~/.claude.json` read-write, and injects sandbox-aware context.

```toml
[plugins.claude]
# inject-context = true   # default: true
```

### github

Mints a short-lived GitHub App installation token. The private key stays on the host and never enters the sandbox. The token expires in 1 hour.

```toml
[plugins.github]
app-id = 12345
installation-id = 67890
private-key = "~/.wrapix/github-app-key.pem"
permissions = { contents = "write" }
# repositories = ["my-repo"]   # optional: restrict to specific repos
```

Sets `GITHUB_TOKEN`, `GH_TOKEN`, and configures a git credential helper automatically.

See [docs/github-integration.md](docs/github-integration.md) for setup instructions.

### docker

Starts a per-session [socket-proxy](https://github.com/wollomatic/socket-proxy) that filters Docker API requests. Bind mounts are restricted to the wrapix's own writable paths + `/tmp`. `docker exec` is blocked by default.

```toml
[plugins.docker]
# extra-allow-mounts = ["/data/fixtures"]
# allow-exec = false
```

Sets `DOCKER_HOST` automatically. Install the docker CLI however you want (pixi, apt, etc.).

The proxy container starts and stops automatically with each wrapix session.

## Full example

```toml
[sandbox]
presets = ["dev"]

[sandbox.fs]
ro-bind = ["~/.config/git"]

[plugins.pixi]

[plugins.claude]

[plugins.github]
app-id = 12345
installation-id = 67890
private-key = "~/.wrapix/github-app-key.pem"
permissions = { contents = "write" }

[plugins.docker]
```

```bash
$ wrapix shell
git: minted token (expires 2026-03-29T21:34:13Z)

# Inside the sandbox:
$ echo $WRAPIX
1
$ claude --version
2.1.87 (Claude Code)
$ python3 --version            # conda python from pixi
Python 3.14.3
$ git clone https://github.com/myorg/my-repo   # uses minted token
$ docker run --rm postgres                       # uses filtered socket
$ ls ~/.ssh                                      # empty
$ cat ~/.wrapix/github-app-key.pem                 # no such file
```

## How it works

Wrapix is a thin orchestrator that:

1. Parses `wrapix.toml` — merges base + presets + user overrides
2. Runs plugins — each returns env vars, filesystem mounts, or expose entries to merge
3. Builds and executes a `bwrap` command with the resolved config

No daemon, no root, no containers. Just Linux namespaces via bubblewrap.

```
wrapix.toml
  → base layer (system libs, /proc, /dev, /tmp, project dir)
  → presets (credential denial, network policy)
  → plugins (pixi, claude, github, docker, external)
  → bwrap command
  → sandboxed shell
```

## Writing plugins

A plugin is either:

- **Built-in**: a Python function registered with `@builtin("name")` in `src/wrapix/plugins/`
- **External**: an executable named `wrapix-plugin-<name>` on PATH

External plugins receive JSON config on stdin and return JSON on stdout:

```json
// stdin
{"environment": "dev", "_wrapix": {"fs_bind": ["/home/user/project"], "fs_ro_bind": ["/usr", ...]}}

// stdout
{
  "env": {"MY_VAR": "value"},
  "fs": {"ro_bind": ["/some/path"], "bind": ["/writable/path"]},
  "expose": [{"apparent": "/usr/local/bin/tool", "real": "/opt/tool/bin/tool"}]
}
```

## Project structure

```
src/wrapix/
  cli.py              CLI entrypoint
  config.py           Parse wrapix.toml, merge base + presets
  presets.py           Base layer and preset definitions
  bwrap.py             Generate and execute bwrap commands
  plugins/
    __init__.py        Plugin registry, runner, merge logic
    pixi.py            Pixi env manager
    claude_code.py     Claude Code agent
    github.py          GitHub App token minting
    docker.py          Docker socket proxy
  docker_proxy.py      Proxy container lifecycle
  git_tokens.py        JWT signing + GitHub API
```
