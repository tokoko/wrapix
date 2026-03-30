"""GitHub App token minting plugin.

Mints a short-lived installation token and configures git credentials
inside the cage.
"""

import sys
from pathlib import Path

from . import builtin


@builtin("github")
def run(config: dict) -> dict:
    """Mint a GitHub App installation token and return env vars + git config."""
    app_id = config.get("app_id")
    installation_id = config.get("installation_id")
    private_key = config.get("private_key")

    if not all([app_id, private_key]):
        print("warning: github plugin missing app-id or private-key",
              file=sys.stderr)
        return {}

    from .git_tokens import mint_installation_token

    permissions = config.get("permissions")
    repositories = config.get("repositories")
    private_key_path = str(Path(private_key).expanduser())

    try:
        result = mint_installation_token(
            app_id=app_id,
            installation_id=installation_id,
            private_key_path=private_key_path,
            permissions=permissions,
            repositories=repositories,
        )
    except Exception as e:
        print(f"warning: github plugin failed to mint token: {e}", file=sys.stderr)
        return {}

    token = result["token"]
    expires = result.get("expires_at", "unknown")
    print(f"git: minted token (expires {expires})")

    # Build env vars
    env = {
        "GITHUB_TOKEN": token,
        "GH_TOKEN": token,
    }

    # Configure git credential helper via GIT_CONFIG_* env vars
    count = 0

    # Rewrite https://github.com/ URLs to use the token
    env[f"GIT_CONFIG_KEY_{count}"] = "credential.https://github.com.helper"
    env[f"GIT_CONFIG_VALUE_{count}"] = (
        f'!f() {{ echo "protocol=https\n'
        f'host=github.com\n'
        f'username=x-access-token\n'
        f'password={token}"; }}; f'
    )
    count += 1

    # Also handle git@github.com: SSH-style URLs by rewriting to https
    env[f"GIT_CONFIG_KEY_{count}"] = "url.https://github.com/.insteadOf"
    env[f"GIT_CONFIG_VALUE_{count}"] = "git@github.com:"
    count += 1

    env["GIT_CONFIG_COUNT"] = str(count)

    return {"env": env}
