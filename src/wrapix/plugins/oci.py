"""OCI image base filesystem plugin.

Pulls an OCI image, extracts its rootfs, and returns system directories
as read-only mounts. Replaces host system mounts with image contents.
"""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

from . import builtin

CACHE_DIR = Path.home() / ".cache" / "wrapix" / "images"

# System dirs to bind from the image
_SYSTEM_DIRS = ["usr", "lib", "lib64", "bin", "sbin", "etc"]


def _image_cache_path(image: str) -> Path:
    """Get the cache path for an image, based on its resolved digest."""
    tag_hash = hashlib.sha256(image.encode()).hexdigest()[:16]
    return CACHE_DIR / f"{image.replace('/', '_').replace(':', '_')}_{tag_hash}"


def _extract_image(image: str, dest: Path) -> None:
    """Pull image (if needed) and extract its rootfs."""
    dest.mkdir(parents=True, exist_ok=True)

    # Check if already extracted
    marker = dest / ".cage-extracted"
    if marker.exists():
        return

    print(f"oci: extracting {image}...")

    container_name = f"wrapix-oci-extract-{os.getpid()}"

    try:
        # Create a container (don't start it)
        subprocess.run(
            ["docker", "create", "--name", container_name, image, "echo"],
            capture_output=True, check=True,
        )

        # Export and extract
        export = subprocess.Popen(
            ["docker", "export", container_name],
            stdout=subprocess.PIPE,
        )
        subprocess.run(
            ["tar", "-xf", "-", "-C", str(dest)],
            stdin=export.stdout,
            check=True,
        )
        export.wait()

    finally:
        subprocess.run(
            ["docker", "rm", "-f", container_name],
            capture_output=True,
        )

    marker.touch()
    print(f"oci: cached at {dest}")


@builtin("oci")
def run(config: dict) -> dict:
    """Extract OCI image rootfs and return system dirs as ro_bind mounts."""
    image = config.get("image")
    if not image:
        print("warning: oci plugin missing 'image' config", file=sys.stderr)
        return {}

    # Check docker is available
    if subprocess.run(["docker", "info"], capture_output=True).returncode != 0:
        print("warning: oci plugin requires docker to pull images", file=sys.stderr)
        return {}

    cache_path = _image_cache_path(image)
    _extract_image(image, cache_path)

    # Build ro_bind list from extracted system dirs
    ro_bind = []
    for dirname in _SYSTEM_DIRS:
        src = cache_path / dirname
        if src.exists() and src.is_dir():
            ro_bind.append(f"{src}:/{dirname}")

    # Host's resolv.conf for DNS
    host_resolv = Path("/etc/resolv.conf")
    if host_resolv.exists():
        ro_bind.append(f"{host_resolv}:/etc/resolv.conf")

    return {"fs": {"ro_bind_mapped": ro_bind}}
