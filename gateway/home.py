"""Where an installed mcp-gateway keeps its local data.

Two run modes share one rule set:

* **repository checkout** (development, existing selftests): the repository
  root, so every path in ``config/``, ``var/`` and ``tests/`` keeps meaning
  exactly what it meant before packaging existed;
* **installed distribution** (``pip`` / ``uvx``): a per-user data directory,
  never inside ``site-packages`` (which may be read-only or wiped on upgrade).

Resolution order:

1. ``MCP_GATEWAY_HOME`` environment variable (explicit override; tests and
   portable installs);
2. repository root when the package sits inside a checkout;
3. per-user data directory:
   - Windows: ``%LOCALAPPDATA%\\mcp-gateway``
   - macOS: ``~/Library/Application Support/mcp-gateway``
   - Linux/other: ``$XDG_DATA_HOME/mcp-gateway`` or ``~/.local/share/mcp-gateway``
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Mapping, Optional

#: Directory that contains the ``gateway`` package (repo root or site-packages).
PACKAGE_PARENT = Path(__file__).resolve().parents[1]


def is_repo_checkout(root: Path) -> bool:
    """True when ``root`` looks like the source checkout (not site-packages)."""
    try:
        return (
            (root / "pyproject.toml").is_file()
            and (root / "config").is_dir()
            and (root / "gateway").is_dir()
        )
    except OSError:
        return False


def user_data_home(
    env: Optional[Mapping[str, str]] = None,
    *,
    platform: Optional[str] = None,
    home: Optional[Path] = None,
) -> Path:
    """Per-user writable directory for an installed copy (no side effects)."""
    env_map = os.environ if env is None else env
    platform_name = sys.platform if platform is None else platform
    home_dir = Path.home() if home is None else Path(home)
    if platform_name.startswith("win"):
        local = env_map.get("LOCALAPPDATA") or env_map.get("USERPROFILE")
        base = Path(local) if local else home_dir / "AppData" / "Local"
        return (base / "mcp-gateway").resolve()
    if platform_name == "darwin":
        return (home_dir / "Library" / "Application Support" / "mcp-gateway").resolve()
    xdg = env_map.get("XDG_DATA_HOME") or str(home_dir / ".local" / "share")
    return (Path(xdg).expanduser() / "mcp-gateway").resolve()


def data_root(
    package_parent: Optional[Path] = None,
    env: Optional[Mapping[str, str]] = None,
    *,
    platform: Optional[str] = None,
    home: Optional[Path] = None,
) -> Path:
    """Resolve the data root without creating anything."""
    env_map = os.environ if env is None else env
    override = str(env_map.get("MCP_GATEWAY_HOME") or "").strip()
    if override:
        return Path(override).expanduser().resolve()
    parent = PACKAGE_PARENT if package_parent is None else Path(package_parent)
    if is_repo_checkout(parent):
        return parent.resolve()
    return user_data_home(env_map, platform=platform, home=home)


#: Effective data root for this process (import-time; tests spawn subprocesses
#: with ``MCP_GATEWAY_HOME`` or a temporary user profile to isolate it).
ROOT = data_root()

__all__ = ["PACKAGE_PARENT", "ROOT", "data_root", "is_repo_checkout", "user_data_home"]
