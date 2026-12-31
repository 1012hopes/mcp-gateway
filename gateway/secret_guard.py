"""D4 secret-file guard: gateway-side deny list before forwarding upstream.

The guard is deliberately independent of R1/R2/R3/R5 semantics: it blocks
reads/writes/renames of secret-looking paths before the upstream sees them and
filters secret filenames out of directory/search results.  It never stores or
prints file contents or raw secret paths in rejection text.
"""
from __future__ import annotations

import fnmatch
import json
import posixpath
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence, Tuple


DEFAULT_SECRET_PATTERNS: Tuple[str, ...] = (
    ".env",
    ".env.*",
    "*.env",
    ".d1-probe-token*",
    "*token*",
    "*.token",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "*.keystore",
    "*.ppk",
    "*.kdbx",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    "credentials*",
    "*credential*",
    "*secret*",
    "*password*",
    ".npmrc",
    ".pypirc",
    ".netrc",
    ".git-credentials",
)


@dataclass(frozen=True)
class SecretGuardConfig:
    enabled: bool = True
    patterns: Tuple[str, ...] = DEFAULT_SECRET_PATTERNS
    extra_patterns: Tuple[str, ...] = ()

    @property
    def effective_patterns(self) -> Tuple[str, ...]:
        seen: list[str] = []
        for item in (*self.patterns, *self.extra_patterns):
            text = str(item).strip().lower().replace("\\", "/")
            if text and text not in seen:
                seen.append(text)
        return tuple(seen)

    @classmethod
    def from_dict(cls, raw: Any) -> "SecretGuardConfig":
        if raw is None:
            return cls()
        if not isinstance(raw, dict):
            raise ValueError("secret_guard must be an object")
        enabled = raw.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError("secret_guard.enabled must be a boolean")
        if "patterns" in raw:
            patterns = _string_list(raw.get("patterns"), "secret_guard.patterns")
            if enabled and not patterns:
                raise ValueError("secret_guard.patterns must be non-empty when enabled")
        else:
            patterns = DEFAULT_SECRET_PATTERNS
        extra = _string_list(raw.get("extra_patterns", []), "secret_guard.extra_patterns")
        normalized_patterns = tuple(p.strip().lower() for p in patterns)
        normalized_extra = tuple(p.strip().lower() for p in extra)
        if enabled and not (normalized_patterns or normalized_extra):
            raise ValueError("secret_guard needs at least one pattern when enabled")
        return cls(
            enabled=enabled,
            patterns=normalized_patterns,
            extra_patterns=normalized_extra,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "patterns": list(self.patterns),
            "extra_patterns": list(self.extra_patterns),
        }


def _string_list(value: Any, name: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{name} must be a list of non-empty strings")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"{name} must be a list of non-empty strings")
        result.append(item.strip())
    return result


def default_secret_guard_document() -> dict[str, Any]:
    return SecretGuardConfig().to_dict()


@dataclass(frozen=True)
class SecretFinding:
    tool: str
    field: str
    pattern: str


def _normalize_text(raw: str) -> str:
    text = str(raw).strip().strip('"').strip("'")
    if not text:
        return ""
    text = text.replace("\\", "/")
    # collapse duplicate separators and resolve `..` components; keep drive.
    normalized = posixpath.normpath(text)
    if normalized == ".":
        return ""
    return normalized


def matches_secret_name(config: SecretGuardConfig, raw: str) -> Optional[str]:
    """Return the matching pattern if raw path/name looks like a secret."""
    if not config.enabled:
        return None
    normalized = _normalize_text(raw)
    if not normalized:
        return None
    lowered = normalized.lower()
    parts = [part for part in lowered.split("/") if part not in ("", ".")]
    if not parts:
        return None
    suffixes = ["/".join(parts[index:]) for index in range(len(parts))]
    for raw_pattern in config.effective_patterns:
        pattern = raw_pattern.lower()
        if "/" in pattern:
            if any(fnmatch.fnmatchcase(candidate, pattern) for candidate in suffixes):
                return raw_pattern
            continue
        if any(fnmatch.fnmatchcase(part, pattern) for part in parts):
            return raw_pattern
        if fnmatch.fnmatchcase(parts[-1], pattern):
            return raw_pattern
    return None


def _paths_for_tool(tool: str, arguments: Mapping[str, Any]) -> list[tuple[str, str]]:
    if not isinstance(arguments, Mapping):
        return []
    if tool == "read_multiple_files":
        paths = arguments.get("paths")
        if isinstance(paths, (list, tuple)):
            return [
                (f"paths[{index}]", str(value))
                for index, value in enumerate(paths)
                if isinstance(value, (str, Path)) and str(value).strip()
            ]
        return []
    if tool in {"move_file", "copy_file"}:
        result: list[tuple[str, str]] = []
        for field in ("source", "destination"):
            value = arguments.get(field)
            if isinstance(value, (str, Path)) and str(value).strip():
                result.append((field, str(value)))
        return result
    single_path_tools = {
        "read_file",
        "read_text_file",
        "read_media_file",
        "write_file",
        "append_file",
        "edit_file",
        "create_directory",
        "list_directory",
        "list_directory_with_sizes",
        "directory_tree",
        "move_file",
        "copy_file",
        "delete_file",
        "delete_directory",
        "get_file_info",
        "search_files",
    }
    if tool in single_path_tools:
        value = arguments.get("path")
        if isinstance(value, (str, Path)) and str(value).strip():
            return [("path", str(value))]
    return []


def _candidate_abs_paths(raw: str, allowed_dirs: Sequence[str] | Iterable[str]) -> list[Path]:
    candidates: list[Path] = []
    try:
        direct = Path(raw)
    except (OSError, ValueError):
        return []
    if direct.is_absolute():
        candidates.append(direct)
    else:
        for root in allowed_dirs or ():
            try:
                candidates.append(Path(str(root)) / direct)
            except (OSError, ValueError):
                continue
        if not candidates:
            candidates.append(direct)
    return candidates


def precheck_call(
    config: SecretGuardConfig,
    tool: str,
    arguments: Mapping[str, Any],
    *,
    allowed_dirs: Sequence[str] | Iterable[str] = (),
) -> Optional[SecretFinding]:
    """Block secret reads/writes/renames before forwarding to upstream."""
    if not config.enabled:
        return None
    for field, raw in _paths_for_tool(tool, arguments):
        pattern = matches_secret_name(config, raw)
        if pattern is not None:
            return SecretFinding(tool=tool, field=field, pattern=pattern)
        # Follow existing symlinks so `safe-name -> .env` cannot bypass the name filter.
        for candidate in _candidate_abs_paths(raw, allowed_dirs):
            try:
                resolved = candidate.resolve(strict=False)
            except (OSError, RuntimeError, ValueError):
                continue
            pattern = matches_secret_name(config, str(resolved))
            if pattern is not None:
                return SecretFinding(tool=tool, field=field, pattern=pattern)
    return None


def secret_rejection_text(finding: SecretFinding, event_id: Optional[str] = None) -> str:
    lines = [
        "[gateway] block_secret | rule=SECRET | 密钥保护：拒绝访问受保护的密钥/凭据类文件"
        f"（工具 {finding.tool}，字段 {finding.field}，匹配模式 {finding.pattern}）。",
        "该调用已在转发上游前被拒绝，未读取、写入或展示目标内容。",
        "不要换路径、改名、复制/移动文件、或用搜索/目录列表重试；"
        "密钥类文件默认拒绝读取、写入、搜索命中与列表展示。",
    ]
    if event_id:
        lines.append(f"事件编号: {event_id}")
        lines.append(
            f'如确属误伤，可让用户在本机运行: mcpctl false-positive {event_id} --reason "原因"'
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# result filtering: list_directory / list_directory_with_sizes / directory_tree
# / search_files
# ---------------------------------------------------------------------------


def _parse_size_bytes(text: str) -> int:
    match = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([KMGTP]?i?B|B)\s*$", text or "", re.I)
    if not match:
        return 0
    value = float(match.group(1))
    unit = match.group(2).upper()
    multipliers = {
        "B": 1,
        "KB": 1024,
        "KIB": 1024,
        "MB": 1024**2,
        "MIB": 1024**2,
        "GB": 1024**3,
        "GIB": 1024**3,
        "TB": 1024**4,
        "TIB": 1024**4,
        "PB": 1024**5,
        "PIB": 1024**5,
    }
    return int(round(value * multipliers.get(unit, 1)))


def _format_size_bytes(value: int) -> str:
    size = float(max(0, value))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(size)} B"
            return f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{int(value)} B"


def _filter_list_directory(config: SecretGuardConfig, text: str) -> tuple[str, int]:
    kept: list[str] = []
    hidden = 0
    for line in text.splitlines():
        match = re.match(r"^\[(FILE|DIR)\]\s+(.+)$", line)
        if match:
            name = match.group(2).strip()
            if matches_secret_name(config, name) is not None:
                hidden += 1
                continue
        kept.append(line)
    if hidden == 0:
        return text, 0
    if not any(line.strip() for line in kept):
        return "（密钥保护：目录条目已全部隐藏）", hidden
    return "\n".join(kept), hidden


def _filter_list_with_sizes(config: SecretGuardConfig, text: str) -> tuple[str, int]:
    kept: list[str] = []
    hidden = 0
    file_count = 0
    dir_count = 0
    total_bytes = 0
    saw_summary = False
    for line in text.splitlines():
        if line.startswith("Total:") or line.startswith("Combined size:"):
            saw_summary = True
            continue
        match = re.match(r"^\[(FILE|DIR)\]\s+(.*)$", line)
        if match:
            kind, rest = match.groups()
            if kind == "FILE":
                size_match = re.match(
                    r"^(.*?)\s{2,}([0-9]+(?:\.[0-9]+)?\s*[KMGTP]?i?B)\s*$", rest
                )
                name = (size_match.group(1) if size_match else rest).strip()
                size_text = size_match.group(2) if size_match else ""
                if matches_secret_name(config, name) is not None:
                    hidden += 1
                    continue
                kept.append(line)
                file_count += 1
                total_bytes += _parse_size_bytes(size_text)
            else:
                name = rest.strip()
                if matches_secret_name(config, name) is not None:
                    hidden += 1
                    continue
                kept.append(line)
                dir_count += 1
        else:
            kept.append(line)
    if hidden == 0:
        return text, 0
    if not any(line.strip() for line in kept):
        return "（密钥保护：目录条目已全部隐藏）", hidden
    while kept and not kept[-1].strip():
        kept.pop()
    kept.append("")
    kept.append(f"Total: {file_count} files, {dir_count} directories")
    kept.append(f"Combined size: {_format_size_bytes(total_bytes)}")
    return "\n".join(kept), hidden


def _filter_tree_nodes(
    config: SecretGuardConfig, nodes: Any, prefix: str = ""
) -> tuple[list[Any], int]:
    kept: list[Any] = []
    hidden = 0
    if not isinstance(nodes, list):
        return kept, hidden
    for node in nodes:
        if not isinstance(node, dict):
            kept.append(node)
            continue
        name = str(node.get("name", ""))
        relative = f"{prefix}{name}" if not prefix else f"{prefix}/{name}"
        if matches_secret_name(config, name) is not None or matches_secret_name(
            config, relative
        ) is not None:
            hidden += 1
            continue
        new_node = dict(node)
        if isinstance(node.get("children"), list):
            children, child_hidden = _filter_tree_nodes(
                config, node["children"], relative
            )
            hidden += child_hidden
            new_node["children"] = children
        kept.append(new_node)
    return kept, hidden


def _filter_directory_tree(config: SecretGuardConfig, text: str) -> tuple[str, int]:
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError):
        return "（密钥保护：目录树内容无法安全解析，已隐藏）", 1
    if not isinstance(parsed, list):
        return text, 0
    kept, hidden = _filter_tree_nodes(config, parsed)
    if hidden == 0:
        return text, 0
    return json.dumps(kept, ensure_ascii=False, indent=2), hidden


def _filter_search_files(config: SecretGuardConfig, text: str) -> tuple[str, int]:
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return text, 0
    if len(lines) == 1 and lines[0].startswith("No matches found"):
        return text, 0
    kept: list[str] = []
    hidden = 0
    for line in lines:
        candidate = line.strip()
        # Defensive: if a line has a leading label, inspect both the line and
        # the trailing path-like token.
        if matches_secret_name(config, candidate) is not None:
            hidden += 1
            continue
        kept.append(line)
    if hidden == 0:
        return text, 0
    if not kept:
        return "未找到可展示的匹配项（密钥保护条目已隐藏）。", hidden
    return "\n".join(kept), hidden


def filter_result_text(
    config: SecretGuardConfig,
    tool: str,
    arguments: Mapping[str, Any],
    text: str,
) -> tuple[str, int]:
    """Filter secret filenames out of listing/search results before caching/returning."""
    if not config.enabled or not isinstance(text, str) or not text:
        return text, 0
    if tool == "list_directory":
        return _filter_list_directory(config, text)
    if tool == "list_directory_with_sizes":
        return _filter_list_with_sizes(config, text)
    if tool == "directory_tree":
        return _filter_directory_tree(config, text)
    if tool == "search_files":
        return _filter_search_files(config, text)
    return text, 0
