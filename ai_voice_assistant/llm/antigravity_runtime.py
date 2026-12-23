"""Discover and install the Google-signed Windows Antigravity CLI."""
from dataclasses import asdict, dataclass
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
import threading
import time
from urllib.request import urlopen

REGISTRY_URL = "https://raw.githubusercontent.com/agentclientprotocol/registry/main/antigravity-acp/agent.json"
_CLI_GCS_ROOT = "https://storage.googleapis.com/antigravity-public/antigravity-cli"
_ARCHITECTURES = {"AMD64": ("windows-x86_64", "x64"), "ARM64": ("windows-aarch64", "arm64")}
_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
_MAX_MANIFEST_BYTES = 1024 * 1024
_MAX_CLI_BYTES = 512 * 1024 * 1024
_INSTALL_LOCK = threading.Lock()
CLI_NAME = "agy.exe"


@dataclass(frozen=True)
class CliRelease:
    version: str
    url: str
    sha256: str


def _architecture():
    machine = platform.machine().upper()
    if machine == "X86_64":
        machine = "AMD64"
    if os.name != "nt" or machine not in _ARCHITECTURES:
        raise ValueError("愛管家支援在 Windows x64 或 ARM64 安裝 Antigravity CLI。")
    return _ARCHITECTURES[machine]


def _validate_release(version, url, checksum):
    _, arch = _architecture()
    if not isinstance(version, str) or not _VERSION.fullmatch(version):
        raise ValueError("Antigravity CLI 版本格式無效。")
    key = re.escape(f"{_CLI_GCS_ROOT}/{version}-")
    asset = re.escape(f"/windows-{'arm' if arch == 'arm64' else arch}/cli_windows_{arch}.exe")
    if not isinstance(url, str) or not re.fullmatch(key + r"[0-9]+" + asset, url):
        raise ValueError("Antigravity CLI 下載網址與 Windows release 格式不符。")
    if not isinstance(checksum, str) or not re.fullmatch(r"[a-f0-9]{64}", checksum):
        raise ValueError("Antigravity CLI SHA256 格式無效。")
    return CliRelease(version, url, checksum)


def _runtime_root():
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        raise ValueError("找不到 Windows LOCALAPPDATA，無法使用愛管家管理的 Antigravity CLI。")
    return Path(base) / "AI_Governess" / "runtimes" / "antigravity-cli"


def _release_binary(release):
    return _runtime_root() / release.version / release.sha256 / CLI_NAME


def _active_release():
    try:
        raw = (_runtime_root() / "active.json").read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    try:
        data = json.loads(raw)
        return _validate_release(data["version"], data["url"], data["sha256"])
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError("Antigravity CLI 安裝紀錄無效，請重新安裝或更新。") from exc


def _check(cancel, deadline):
    if cancel.is_set():
        raise ValueError("Antigravity CLI 安裝已取消。")
    if time.monotonic() >= deadline:
        raise ValueError("Antigravity CLI 安裝逾時。")


def latest_release(*, cancel, deadline):
    """Read the Registry's native Windows CLI entry."""
    registry_key, arch = _architecture()
    _check(cancel, deadline)
    try:
        with urlopen(REGISTRY_URL, timeout=max(1, min(10, deadline - time.monotonic()))) as response:
            if response.geturl() != REGISTRY_URL:
                raise ValueError("Antigravity CLI Registry 來源不符。")
            raw = response.read(_MAX_MANIFEST_BYTES + 1)
        _check(cancel, deadline)
        if len(raw) > _MAX_MANIFEST_BYTES:
            raise ValueError("Antigravity CLI Registry 回應超出大小上限。")
        data = json.loads(raw)
        authors = data["authors"]
        if data["id"] != "antigravity-acp" or not isinstance(authors, list) or "Google LLC" not in authors:
            raise ValueError("Antigravity CLI Registry 發行者不符。")
        entry = data["distribution"]["binary"][registry_key]
        if (entry["cmd"] != f"./cli_windows_{arch}.exe"
                or entry.get("args") != ["acp", "--process-per-session"]
                or entry.get("env", {}) != {}):
            raise ValueError("Antigravity CLI Registry 發行格式已變更。")
        return _validate_release(data["version"], entry["archive"], entry["sha256"])
    except (OSError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError("無法讀取官方 Antigravity CLI Registry。") from exc


def subscription_environment(base=None):
    """Remove ambient API/Cloud billing routes without touching parent env."""
    env = dict(os.environ if base is None else base)
    forbidden = {
        "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS",
        "GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION", "GCLOUD_PROJECT",
        "GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_CLOUD_QUOTA_PROJECT",
        "CLOUDSDK_AUTH_ACCESS_TOKEN", "CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE",
        "GOOGLE_API_USE_MTLS_ENDPOINT", "GOOGLE_GEMINI_BASE_URL",
        "GEMINI_API_BASE_URL", "GEMINI_BASE_URL", "GOOGLE_API_BASE_URL",
    }
    for key in list(env):
        if key.upper() in forbidden or key.upper().startswith(("AGY_", "ANTIGRAVITY_", "GOOGLE_GENAI_")):
            env.pop(key)
    return env


def _sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@lru_cache(maxsize=32)
def _verify_binary(path, size, mtime_ns, ctime_ns, expected_hash):
    if expected_hash and _sha256(path) != expected_hash:
        raise ValueError(f"Antigravity ACP {Path(path).name} 不符合已驗證的 release SHA256。")
    # The path is passed in an environment variable; no shell interpolation of
    # user-controlled paths (spaces, Chinese, quotes) is involved.
    script = (
        "$ErrorActionPreference='Stop';"
        "$s=Get-AuthenticodeSignature -LiteralPath $env:AI_GOVERNESS_VERIFY_BINARY;"
        "@{status=[string]$s.Status;subject=[string]$s.SignerCertificate.Subject} | ConvertTo-Json -Compress"
    )
    env = os.environ.copy()
    env["AI_GOVERNESS_VERIFY_BINARY"] = path
    powershell_home = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32" / "WindowsPowerShell" / "v1.0"
    # Codex/PowerShell 7 may prepend its own incompatible modules. Signature
    # verification runs in Windows PowerShell with its matching system modules.
    env["PSModulePath"] = str(powershell_home / "Modules")
    try:
        result = subprocess.run(
            [str(powershell_home / "powershell.exe"), "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, timeout=20, check=True, env=env,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        signature = json.loads(result.stdout.decode("utf-8-sig"))
    except (OSError, subprocess.SubprocessError, UnicodeError, ValueError) as exc:
        raise ValueError("無法驗證 Antigravity ACP 的 Google Authenticode 簽章。") from exc
    if signature.get("status") != "Valid" or not re.search(
        r"(?:^|,\s*)(?:CN|O)=Google LLC(?:,|$)", signature.get("subject", "")
    ):
        raise ValueError(f"Antigravity ACP {Path(path).name} 缺少有效的 Google LLC 簽章。")


def _verify_executable(path, checksum=None):
    path = Path(path).resolve(strict=True)
    if not path.is_file():
        raise ValueError("Antigravity CLI 路徑必須是 Windows executable。")
    metadata = path.stat()
    _verify_binary(str(path), metadata.st_size, metadata.st_mtime_ns, metadata.st_ctime_ns, checksum)
    return str(path)


def resolve_cli_executable():
    """Select the managed CLI or a signed local installation without network access."""
    if os.name != "nt":
        return None
    failure = None
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        try:
            active = _active_release()
            if active is not None:
                return _verify_executable(_release_binary(active), active.sha256)
        except (OSError, ValueError) as exc:
            failure = exc
    candidates = [shutil.which(CLI_NAME)]
    if local_app:
        candidates.append(Path(local_app) / "agy" / "bin" / CLI_NAME)
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            try:
                return _verify_executable(candidate)
            except (OSError, ValueError) as exc:
                failure = exc
    if failure is not None:
        raise ValueError("無法驗證 Antigravity CLI，請在初始設定重新安裝。") from failure
    return None


def _activate(release):
    root = _runtime_root()
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=root,
                                         prefix=".active-", delete=False) as output:
            temporary = Path(output.name)
            json.dump(asdict(release), output)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, root / "active.json")
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def install_cli(*, cancel, deadline, progress=None):
    """Verify and atomically activate the official Windows CLI binary."""
    _check(cancel, deadline)
    while not _INSTALL_LOCK.acquire(timeout=0.1):
        _check(cancel, deadline)
    try:
        if progress:
            progress("正在查詢官方 Antigravity CLI 版本。")
        release = latest_release(cancel=cancel, deadline=deadline)
        try:
            active = _active_release()
            if active and tuple(map(int, active.version.split("."))) > tuple(map(int, release.version.split("."))):
                return _verify_executable(_release_binary(active), active.sha256)
        except (OSError, ValueError):
            pass
        binary = _release_binary(release)
        if binary.is_file():
            try:
                executable = _verify_executable(binary, release.sha256)
            except (OSError, ValueError):
                pass
            else:
                _check(cancel, deadline)
                _activate(release)
                return executable
        if progress:
            progress(f"正在下載並驗證 Antigravity CLI {release.version}。")
        root = _runtime_root()
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".download-", dir=root) as raw_stage:
            stage = Path(raw_stage) / CLI_NAME
            try:
                with urlopen(release.url, timeout=max(1, min(15, deadline - time.monotonic()))) as response, stage.open("xb") as output:
                    if response.geturl() != release.url:
                        raise ValueError("Antigravity CLI 下載來源不符。")
                    size = 0
                    while True:
                        _check(cancel, deadline)
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        size += len(chunk)
                        if size > _MAX_CLI_BYTES:
                            raise ValueError("Antigravity CLI 下載檔超出大小上限。")
                        output.write(chunk)
            except OSError as exc:
                raise ValueError("Antigravity CLI 下載失敗。") from exc
            _check(cancel, deadline)
            _verify_executable(stage, release.sha256)
            _check(cancel, deadline)
            binary.parent.mkdir(parents=True, exist_ok=True)
            os.replace(stage, binary)
            _activate(release)
            return str(binary.resolve())
    finally:
        _INSTALL_LOCK.release()


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "update", "path"])
    args = parser.parse_args()
    try:
        executable = (resolve_cli_executable() if args.action == "path" else
                      install_cli(cancel=threading.Event(), deadline=time.monotonic() + 300, progress=print))
        if not executable:
            raise ValueError("尚未安裝 Antigravity CLI。")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(executable)


if __name__ == "__main__":
    main()
