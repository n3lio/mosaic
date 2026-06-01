"""
MCP server discovery helpers.

Locates community MCP server binaries on the local machine without hardcoding
absolute paths (which break the moment someone clones this repo on a different
OS or with a different Node setup).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Sequence


def _npm_global_root() -> Path | None:
    """Return the global node_modules path, e.g. /opt/homebrew/lib/node_modules.

    Returns None if `npm` is not on PATH (we'll fall back to npx in that case).
    """
    if not shutil.which("npm"):
        return None
    try:
        out = subprocess.run(
            ["npm", "root", "-g"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        ).stdout.strip()
        return Path(out) if out else None
    except (subprocess.SubprocessError, OSError):
        return None


def find_apple_notes_mcp() -> list[str]:
    """Locate the @noahshrader/mcp-apple-notes entry point.

    Resolution order:
        1. Env var ``MOSAIC_APPLE_NOTES_MCP`` if set (escape hatch).
        2. Global npm install: ``$(npm root -g)/@noahshrader/mcp-apple-notes/dist/index.js``
           — invoked through `node` (the bin shim doesn't survive piped stdio).
        3. None — caller should raise with install instructions.

    Returns:
        The argv prefix to launch the server, ready to drop into
        ``MCPServerStdio(params={"command": argv[0], "args": argv[1:]})``.

    Raises:
        RuntimeError: if the server can't be found and no env override is set.
    """
    # 1. Explicit override
    override = os.environ.get("MOSAIC_APPLE_NOTES_MCP")
    if override:
        if override.endswith(".js"):
            return ["node", override]
        return [override]

    # 2. Global npm install — call node directly (bin shim crashes under piped stdio)
    root = _npm_global_root()
    if root is not None:
        entry = root / "@noahshrader" / "mcp-apple-notes" / "dist" / "index.js"
        if entry.is_file():
            return ["node", str(entry)]

    # 3. Give up with a clear actionable message
    raise RuntimeError(
        "Could not locate @noahshrader/mcp-apple-notes.\n"
        "Install it with:\n"
        "    npm install -g @noahshrader/mcp-apple-notes\n"
        "Or set MOSAIC_APPLE_NOTES_MCP to the path of dist/index.js."
    )


def apple_notes_stdio_params() -> dict:
    """Return ready-to-use params for ``agents.mcp.MCPServerStdio``."""
    argv: Sequence[str] = find_apple_notes_mcp()
    return {"command": argv[0], "args": list(argv[1:])}
