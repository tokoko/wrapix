"""Mint short-lived GitHub App installation tokens."""

import base64
import json
import time
import urllib.request
from pathlib import Path


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _sign_rs256(payload: bytes, private_key_pem: str) -> bytes:
    """Sign with RS256 using the cryptography library."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    key = serialization.load_pem_private_key(private_key_pem.encode(), password=None)
    return key.sign(payload, padding.PKCS1v15(), hashes.SHA256())


def _make_jwt(app_id: int, private_key_pem: str) -> str:
    """Create a JWT for GitHub App authentication."""
    now = int(time.time())
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = _b64url(json.dumps({
        "iat": now - 60,
        "exp": now + (10 * 60),
        "iss": str(app_id),
    }).encode())
    signing_input = f"{header}.{claims}".encode()
    signature = _b64url(_sign_rs256(signing_input, private_key_pem))
    return f"{header}.{claims}.{signature}"


def _github_api(jwt_token: str, path: str) -> dict:
    """Make an authenticated GET request to the GitHub API."""
    req = urllib.request.Request(
        f"https://api.github.com{path}",
        headers={
            "Authorization": f"Bearer {jwt_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())


def resolve_app(private_key_path: str) -> tuple[int, int]:
    """Resolve app_id and installation_id from just the private key.

    Reads the key, authenticates as the app, and finds the first installation.
    Returns (app_id, installation_id).
    """
    pem = Path(private_key_path).expanduser().read_text()

    # We need the app_id to make a JWT, but it's embedded in the key's app.
    # Trick: try app_id candidates by parsing the JWT claims from /app endpoint.
    # Actually, we can extract app_id from the key metadata... but GitHub doesn't
    # embed it. Instead, we need to try: the PEM can sign JWTs for any app_id,
    # but only the correct one will authenticate. However, we don't know the app_id.
    #
    # The pragmatic solution: require app_id OR resolve it from a cached value.
    # For now, this function requires the app_id to be discoverable, which means
    # the caller must provide it or we need another way.
    #
    # Alternative approach: use the key fingerprint to look up the app.
    # GitHub doesn't support this either.
    #
    # So: we still need app_id. But we CAN resolve installation_id from it.
    raise NotImplementedError("Cannot resolve app_id from private key alone")


def resolve_installation_id(app_id: int, private_key_path: str) -> int:
    """Resolve installation_id from app_id and private key.

    Returns the first installation ID found.
    """
    pem = Path(private_key_path).expanduser().read_text()
    jwt_token = _make_jwt(app_id, pem)
    installs = _github_api(jwt_token, "/app/installations")
    if not installs:
        raise ValueError(f"No installations found for app {app_id}")
    return installs[0]["id"]


def mint_installation_token(
    app_id: int,
    installation_id: int | None,
    private_key_path: str,
    permissions: dict[str, str] | None = None,
    repositories: list[str] | None = None,
) -> dict:
    """Mint a short-lived GitHub App installation token.

    If installation_id is None, resolves it from the app's installations.
    Returns dict with 'token', 'expires_at', 'permissions', 'repositories'.
    """
    pem = Path(private_key_path).expanduser().read_text()
    jwt_token = _make_jwt(app_id, pem)

    if installation_id is None:
        installation_id = resolve_installation_id(app_id, private_key_path)

    # Build request body
    body = {}
    if permissions:
        body["permissions"] = permissions
    if repositories:
        body["repositories"] = repositories

    url = f"https://api.github.com/app/installations/{installation_id}/access_tokens"
    data = json.dumps(body).encode() if body else b"{}"

    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {jwt_token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="POST",
    )

    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())
