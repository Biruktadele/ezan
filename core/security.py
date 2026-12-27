"""
Security Boundaries & Tool Sanitization Module (Week 03).

Centralizes command validation, file path guards, process-kill guards,
URL/SSRF checks, secret redaction, environment sanitization, and local
API origin validation for JARVIS.
"""

import ipaddress
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

# Allowed origins for the local FastAPI + WebSocket backend (Electron + Vite dev)
ALLOWED_LOCAL_ORIGINS = [
    "app://ezan",
    "app://jarvis",
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
]

# Critical system/host process names that `close_application` must never target
PROTECTED_PROCESS_NAMES = {
    "init",
    "systemd",
    "kthreadd",
    "kernel",
    "dbus",
    "dbus-daemon",
    "dbus-broker",
    "hyprland",
    "xorg",
    "xwayland",
    "sddm",
    "gdm",
    "login",
    "sshd",
    "networkmanager",
    "pipewire",
    "wireplumber",
    "electron",
    "ezan",
    "jarvis",
    "ollama",
}

# Dangerous shell command patterns (applied after whitespace normalization)
_DESTRUCTIVE_RM_TARGET = (
    r"(?:/\*?|~/?\*?|\$HOME/?\*?|\$\{HOME\}/?\*?|"
    r"/home/?\*?|/root/?\*?|/etc/?\*?|/usr/?\*?|/bin/?\*?|/sbin/?\*?|"
    r"/lib(?:64)?/?\*?|/boot/?\*?|/var/?\*?|/sys/?\*?|/proc/?\*?|/dev/?\*?)"
)

_COMMAND_BLOCK_RULES: List[Tuple[re.Pattern, str]] = [
    # Fork bomb variants
    (re.compile(r":\s*\(\s*\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:"), "fork bomb"),
    # Destructive rm targeting root, home, or core OS directories (any flag order / sudo)
    (
        re.compile(
            r"(?:^|[;&|]\s*)(?:sudo\s+)?(?:/usr/bin/|/bin/)?rm\s+"
            r"(?:-[a-zA-Z]*[rR][a-zA-Z]*\s+(?:--?[a-zA-Z-]+\s+)*"
            r"|(?:--?[a-zA-Z-]+\s+)+-[a-zA-Z]*[rR][a-zA-Z]*\s+"
            r"|--recursive\s+(?:--?[a-zA-Z-]+\s+)*"
            r"|--force\s+--recursive\s+)"
            r"(?:--\s+)?" + _DESTRUCTIVE_RM_TARGET + r"(?:\s|$|[;&|])",
        ),
        "destructive recursive rm on system/home directory",
    ),
    # Filesystem formatting / raw partition wiping
    (re.compile(r"\b(?:mkfs(?:\.[a-z0-9]+)?|wipefs|mkswap)\b", re.IGNORECASE), "filesystem formatting command"),
    (re.compile(r"\b(?:fdisk|sfdisk|parted|gdisk)\b", re.IGNORECASE), "disk partitioning command"),
    # dd writing directly to a block device or wiping with zeros/random
    (re.compile(r"\bdd\b.*\bof=/dev/(?:sd[a-z]\d*|nvme\d+n\d+(?:p\d+)?|mmcblk\d+(?:p\d+)?|vd[a-z]\d*|loop\d+)", re.IGNORECASE), "dd write to block device"),
    (re.compile(r"\bdd\s+if=/dev/(?:zero|urandom|random)\b.*\bof=/dev/(?!null\b)", re.IGNORECASE), "dd device overwrite"),
    # Shell redirection directly onto block devices
    (re.compile(r">\s*/dev/(?:sd[a-z]\d*|nvme\d+n\d+(?:p\d+)?|mmcblk\d+(?:p\d+)?|vd[a-z]\d*)\b", re.IGNORECASE), "redirect to raw block device"),
    # Recursive permission/ownership destruction on root
    (re.compile(r"\bchmod\s+(?:-[a-zA-Z]*R[a-zA-Z]*|--recursive)\s+777\s+/(?:\s|$|[;&|])"), "recursive chmod 777 on root"),
    (re.compile(r"\bchown\s+(?:-[a-zA-Z]*R[a-zA-Z]*|--recursive)\s+\S+\s+/(?:\s|$|[;&|])"), "recursive chown on root"),
    # Power state commands
    (re.compile(r"(?:^|[;&|]\s*)(?:sudo\s+)?(?:shutdown|reboot|poweroff|halt)\b", re.IGNORECASE), "system power command"),
    (re.compile(r"\bsystemctl\s+(?:poweroff|reboot|halt|kexec)\b", re.IGNORECASE), "systemctl power command"),
    (re.compile(r"(?:^|[;&|]\s*)(?:sudo\s+)?init\s+[06]\b"), "runlevel shutdown/reboot"),
    # Remote code execution pipe-to-shell
    (re.compile(r"\b(?:curl|wget)\b[^|]*\|\s*(?:sudo\s+)?(?:sh|bash|zsh|dash|fish|python3?)\b", re.IGNORECASE), "piping remote download directly to shell/interpreter"),
    # Direct write to /etc/shadow or /etc/sudoers
    (re.compile(r">\s*/etc/(?:shadow|gshadow|sudoers)\b", re.IGNORECASE), "direct overwrite of auth/sudoers file"),
]

# Paths blocked from reading/writing by default to prevent accidental credential exposure
_SENSITIVE_SYSTEM_PATHS = (
    "/etc/shadow",
    "/etc/gshadow",
    "/etc/sudoers",
)

_SENSITIVE_WRITE_PREFIXES = (
    "/etc",
    "/boot",
    "/usr",
    "/bin",
    "/sbin",
    "/lib",
    "/lib64",
    "/sys",
    "/proc",
    "/dev",
)

_SENSITIVE_HOME_PATTERNS: List[re.Pattern] = [
    re.compile(r"/.ssh/id_[^/]+$"),
    re.compile(r"/.ssh/authorized_keys$"),
    re.compile(r"/.gnupg/private-keys"),
    re.compile(r"/.aws/credentials$"),
    re.compile(r"/.netrc$"),
    re.compile(r"/\.env(?:\.(?!example$|sample$|template$)[^/]+)?$"),
    re.compile(r"\.session(?:-journal)?$", re.IGNORECASE),
]

# Secret redaction patterns for scrubbing tool outputs
_SECRET_PATTERNS: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}\b"), "[REDACTED_GOOGLE_KEY]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9\-._~+/]+=*"), r"\1[REDACTED_TOKEN]"),
]

# Environment variable name fragments stripped when invoking custom skill subprocesses
_SECRET_ENV_SUBSTRINGS = (
    "API_KEY",
    "SECRET",
    "TOKEN",
    "PASSWORD",
    "PASSWD",
    "PRIVATE_KEY",
    "CREDENTIAL",
)

_BLOCKED_METADATA_HOSTS = {
    "169.254.169.254",
    "metadata.google.internal",
    "metadata.goog",
    "100.100.100.200",
}


def validate_terminal_command(command: str) -> Tuple[bool, Optional[str]]:
    """
    Validate a shell command against destructive or high-risk patterns.
    Returns (True, None) if allowed, or (False, reason) if blocked.
    """
    if not isinstance(command, str):
        return False, "command must be a string"
    if "\x00" in command:
        return False, "null byte in command"
    cmd_clean = command.strip()
    if not cmd_clean:
        return False, "empty command"

    normalized = re.sub(r"[ \t]+", " ", cmd_clean)
    for pattern, reason in _COMMAND_BLOCK_RULES:
        if pattern.search(normalized):
            return False, reason
    return True, None


def validate_file_path(path: str, base_dir: Path, mode: str = "read") -> Tuple[bool, Optional[Path], Optional[str]]:
    """
    Resolve and validate a file path for read/write/list tool operations.
    Blocks null bytes, sensitive credential files, and writes to OS system directories.
    """
    if not isinstance(path, str):
        return False, None, "Path must be a string."
    if "\x00" in path:
        return False, None, "Path contains invalid null byte."
    raw = path.strip()
    if not raw:
        return False, None, "Path cannot be empty."

    try:
        candidate = Path(raw).expanduser()
        target = candidate.resolve() if candidate.is_absolute() else (Path(base_dir).resolve() / candidate).resolve()
    except Exception as exc:
        return False, None, f"Invalid path: {exc}"

    t_str = str(target)

    # Always block ultra-sensitive system credential files
    if t_str in _SENSITIVE_SYSTEM_PATHS or t_str.startswith("/etc/sudoers.d/"):
        return False, None, f"Access to protected system file is blocked: {t_str}"

    # Block /proc/*/environ credential leaks
    if re.match(r"^/proc/[^/]+/environ$", t_str):
        return False, None, "Access to process environment files is blocked."

    # Block reading/writing private keys & credential stores
    for pat in _SENSITIVE_HOME_PATTERNS:
        if pat.search(t_str):
            return False, None, f"Access to sensitive credential file is blocked: {target.name}"

    # Block writing into core OS system directories
    if mode == "write":
        for prefix in _SENSITIVE_WRITE_PREFIXES:
            if t_str == prefix or t_str.startswith(prefix + "/"):
                return False, None, f"Writing to system directory '{prefix}' is blocked."

    return True, target, None


def validate_process_name(app_name: str) -> Tuple[bool, Optional[str]]:
    """Validate process target name before passing to pkill."""
    if not isinstance(app_name, str):
        return False, "Application name must be a string."
    clean = app_name.strip()
    if len(clean) < 2:
        return False, "Application name must be at least 2 characters."
    if clean.startswith("-"):
        return False, "Application name cannot start with '-'."
    if "\x00" in clean or "\n" in clean or "\r" in clean:
        return False, "Application name contains invalid control characters."
    low = clean.lower()
    if low in PROTECTED_PROCESS_NAMES:
        return False, f"Refusing to terminate protected system/host process '{clean}'."
    return True, None


def is_blocked_browser_host(url: str) -> bool:
    """Return True if URL points to a cloud metadata endpoint or link-local IP."""
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").strip().lower()
    except Exception:
        return True
    if not host:
        return True
    if host in _BLOCKED_METADATA_HOSTS:
        return True
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local:
            return True
    except ValueError:
        pass
    return False


def is_allowed_origin(origin: Optional[str]) -> bool:
    """Validate HTTP/WebSocket Origin header for the local FastAPI backend."""
    if origin is None or origin == "":
        # Direct local CLI/Electron main-process requests have no Origin header
        return True
    norm = origin.rstrip("/").lower()
    allowed = {o.rstrip("/").lower() for o in ALLOWED_LOCAL_ORIGINS}
    return norm in allowed


def redact_secrets(text: str) -> str:
    """Scrub obvious API keys, tokens, and private key blocks from output text."""
    if not text:
        return text
    cleaned = text
    for pattern, replacement in _SECRET_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def sanitize_subprocess_env(env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Return a copy of environment variables with secret-looking keys removed."""
    source = env if env is not None else os.environ
    sanitized: Dict[str, str] = {}
    for key, value in source.items():
        upper = key.upper()
        if any(frag in upper for frag in _SECRET_ENV_SUBSTRINGS):
            continue
        sanitized[key] = value
    return sanitized


def clamp_int(value, default: int, min_val: int, max_val: int) -> int:
    """Safely coerce an LLM-supplied argument to an integer inside [min_val, max_val]."""
    try:
        num = int(value)
    except (TypeError, ValueError):
        return default
    return max(min_val, min(max_val, num))
