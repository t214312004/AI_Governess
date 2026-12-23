"""Antigravity CLI in ACP mode, restricted to personal subscription access."""
import asyncio
from contextlib import suppress
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from .acp_stdio_client import ACPStdioClient
from .base_client import AgentProgress, LLMBackendUnavailableError
from .workspace_context import bootstrap_workspace_files, resolve_project_dir
from tools.agent_progress_mcp import write_record
from utils.logger import get_logger
from utils.value_parsing import parse_bool

APP_DIR = Path(__file__).resolve().parents[1]
_CONTEXT_LIMIT = 512 * 1024
_PROGRESS_INTERVAL_SECONDS = 20.0
logger = get_logger(__name__)


class AntigravityACPClient(ACPStdioClient):
    unavailable_message = "Antigravity CLI 尚未就緒，請在初始設定安裝並以 Google AI Pro 帳號登入。"

    def __init__(self, project_dir="./agent_workspace", model=None,
                 effort=None, mode="default", auth_method="oauth-personal",
                 subscription_only=True, auto_approve=True, auto_approve_scope="once",
                 stream_mode="final_segment", startup_timeout_seconds=90,
                 request_timeout_seconds=120, required_context_files=None,
                 instruction_files=None, mcp_servers=None, filesystem_roots=None,
                 load_private_context=True, env_overrides=None):
        if auth_method != "oauth-personal" or not parse_bool(subscription_only, default=True):
            raise ValueError("Antigravity 僅支援 Google AI Pro personal OAuth，不能使用 API Key 或 Cloud fallback。")
        model = str(model or "").strip()
        effort = str(effort or "").strip()
        if model and not model.startswith("gemini-"):
            raise ValueError("Antigravity ACP 目前僅支援 Gemini model IDs。")
        variant = re.fullmatch(r"(.+)-(low|medium|high)", model)
        if variant:
            if effort and effort != variant[2]:
                raise ValueError("Gemini model variant 與 effort 不一致。")
            model, effort = variant[1], variant[2]
        self.auth_method = auth_method
        self.load_private_context = parse_bool(load_private_context, default=True)
        if filesystem_roots is not None and not isinstance(filesystem_roots, (list, tuple)):
            raise ValueError("filesystem_roots 必須是資料夾路徑清單。")
        self.filesystem_roots = list(filesystem_roots) if filesystem_roots is not None else ["~"]
        self.account_tier = None
        self._catalog_only = False
        self._interactive_authentication = False
        self._authentication_timeout = 300.0
        self._context_session = None
        self._context_hashes = {}
        self._pending_context_hashes = {}
        self._progress_directory = None
        self._pending_progress_mailbox = None
        self._progress_session = None
        super().__init__(
            backend_name="antigravity", project_dir=str(resolve_project_dir(project_dir, APP_DIR)),
            executable_names=[], command_args=["acp", "--process-per-session", "--disable-telemetry"],
            initialize_params={"protocolVersion": 1, "clientCapabilities": {},
                               "clientInfo": {"name": "ai-governess", "version": "2.5"}},
            supported_protocol_versions={1}, model=model, reasoning_effort=effort,
            mode=mode, permission_mode=mode, auto_approve=auto_approve,
            auto_approve_scope=auto_approve_scope, stream_mode=stream_mode,
            startup_timeout_seconds=startup_timeout_seconds,
            request_timeout_seconds=request_timeout_seconds,
            required_context_files=["AGENTS.md", "MEMORY.md"] if required_context_files is None else required_context_files,
            instruction_files=["TOOLS.md"] if instruction_files is None else instruction_files,
            mcp_servers=mcp_servers, env_overrides=env_overrides,
        )

    def _verify_subscription_settings(self):
        home = Path(self.env_overrides.get("USERPROFILE") or os.environ.get("USERPROFILE") or Path.home())
        path = home / ".gemini" / "antigravity-cli" / "settings.json"
        try:
            settings = json.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            # A fresh installation can begin personal OAuth with no settings file.
            return
        except (OSError, ValueError) as exc:
            raise LLMBackendUnavailableError("無法讀取 Antigravity CLI 的認證設定。") from exc
        if not isinstance(settings, dict):
            raise LLMBackendUnavailableError("Antigravity CLI 的設定檔格式無效。")
        cloud = settings.get("gcp") or {}
        if settings.get("modelProvider") or (isinstance(cloud, dict) and cloud.get("project")):
            raise LLMBackendUnavailableError("Antigravity CLI 目前設定為自訂模型服務或 Google Cloud，請切回 Google AI Pro 個人訂閱。")

    def _find_executable(self):
        from .antigravity_runtime import resolve_cli_executable
        executable = resolve_cli_executable()
        if not executable:
            raise LLMBackendUnavailableError("找不到 Antigravity CLI，請在初始設定安裝。")
        return executable

    def _before_start(self):
        self._verify_subscription_settings()
        if self.load_private_context:
            bootstrap_workspace_files(self.project_dir, APP_DIR / "agent_workspace_template",
                                      [*self.required_context_files, *self.instruction_files])
            for name in self.required_context_files:
                path = Path(self.project_dir) / name
                if not path.is_file():
                    raise LLMBackendUnavailableError(f"Antigravity required context file missing: {name}")

    def _build_subprocess_env(self):
        from .antigravity_runtime import subscription_environment
        env = super()._build_subprocess_env()
        env = subscription_environment(env)
        # Updates go through the signed installer, including model catalog launches.
        env["AGY_CLI_DISABLE_AUTO_UPDATE"] = "true"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return env

    async def _after_initialize(self, init_result):
        agent_info = init_result.get("agentInfo") or {}
        version = re.match(r"(\d+)\.(\d+)\.(\d+)", str(agent_info.get("version", "")))
        self._steering_method = None
        if (agent_info.get("name") != "Antigravity ACP Server"
                or not version or tuple(map(int, version.groups())) < (1, 5, 0)):
            raise LLMBackendUnavailableError("請安裝支援 `agy acp` 的 Antigravity CLI 1.5.0 以上版本。")
        methods = {m.get("id") for m in init_result.get("authMethods", []) if isinstance(m, dict)}
        if "oauth-personal" not in methods:
            raise LLMBackendUnavailableError("官方 ACP server 未提供 personal OAuth authentication。")
        if self._interactive_authentication:
            response = await self._send_request("authenticate", {"methodId": "oauth-personal"},
                                                timeout=self._authentication_timeout)
            self._handle_response_error(response, "authenticate")
        self._steering_method = "session/prompt"

    def _handle_response_error(self, response, method):
        error = response.get("error")
        if method == "session/new" and isinstance(error, dict) and error.get("code") == -32000:
            raise LLMBackendUnavailableError("請先按「登入 Google AI Pro 並查詢模型」，或在 Antigravity CLI 登入。")
        super()._handle_response_error(response, method)

    async def authenticate_personal(self, timeout_seconds=300):
        """Explicit setup-only browser login, never a model-key fallback."""
        if self.process is not None:
            await self.aclose()
        self._interactive_authentication = True
        self._authentication_timeout = float(timeout_seconds)
        try:
            await asyncio.wait_for(self.ensure_ready(), timeout=float(timeout_seconds) + self.startup_timeout_seconds)
            return True
        finally:
            self._interactive_authentication = False

    def _validate_session_result(self, result):
        metadata = result.get("_meta") if isinstance(result, dict) else None
        vendor = metadata.get("antigravity") if isinstance(metadata, dict) else None
        tier = vendor.get("tier") if isinstance(vendor, dict) else None
        if not isinstance(tier, dict) or tier.get("id") != "g1-pro-tier":
            self.account_tier = None
            raise LLMBackendUnavailableError("無法確認 Google AI Pro entitlement；已停止，不會改用 API Key 或 Cloud 額度。")
        self.account_tier = {"id": tier["id"], "name": tier.get("name", "Google AI Pro")}
        self._context_session = None
        self._context_hashes = {}

    async def _apply_session_config_options(self, config_options):
        model_option = self._find_config_option(config_options or [], "model")
        if not self.model and model_option:
            current = model_option.get("currentValue") or ""
            if not current.startswith("gemini-"):
                models = self._config_option_values(model_option)
                gemini = next((model for model in models if model.startswith("gemini-")), None)
                if gemini is None:
                    raise LLMBackendUnavailableError("Antigravity CLI 未提供 Gemini 模型。")
                await self._set_config_option(config_options, "model", gemini)
        await super()._apply_session_config_options(self._session_config_options or config_options)

    def _session_parameters(self, session_id=None):
        params = super()._session_parameters(session_id)
        self._pending_progress_mailbox = None
        if self._catalog_only:
            return params
        roots = [str(APP_DIR)]
        for value in self.filesystem_roots:
            if not isinstance(value, str) or not value.strip():
                raise ValueError("filesystem_roots 必須是非空路徑字串。")
            path = Path(os.path.expandvars(value)).expanduser()
            path = (path if path.is_absolute() else Path(self.project_dir) / path).resolve()
            if not path.is_dir() or path == Path(path.anchor):
                raise ValueError("filesystem_roots 須指定既有資料夾，不能是整個磁碟根目錄。")
            roots.append(str(path))
        params["mcpServers"].append({
            "name": "governess_filesystem", "command": sys.executable,
            "args": ["-B", str(APP_DIR / "tools/agent_filesystem_mcp.py")],
            "env": [
                {"name": "AI_GOVERNESS_FILESYSTEM_WORKSPACE", "value": self.project_dir},
                {"name": "AI_GOVERNESS_FILESYSTEM_ROOTS", "value": json.dumps(list(dict.fromkeys(roots)))},
                {"name": "PYTHONDONTWRITEBYTECODE", "value": "1"},
            ],
        })
        try:
            if self._progress_directory is None:
                self._progress_directory = TemporaryDirectory(
                    prefix="governess-progress-", ignore_cleanup_errors=True
                )
            mailbox = Path(self._progress_directory.name) / uuid4().hex
        except OSError as exc:
            logger.warning("Antigravity progress MCP unavailable (%s).", type(exc).__name__)
        else:
            name = "governess_progress"
            if any(server.get("name") == name for server in params["mcpServers"]):
                name = f"{name}_{mailbox.name[:8]}"
            params["mcpServers"].append({
                "name": name,
                "command": sys.executable,
                "args": ["-B", str(APP_DIR / "tools/agent_progress_mcp.py"), str(mailbox)],
                "env": [],
            })
            self._pending_progress_mailbox = mailbox
        return params

    def _bind_progress_session(self):
        mailbox = self._pending_progress_mailbox
        self._progress_session = (self.session_id, mailbox) if mailbox is not None else None

    async def _setup_session(self):
        await super()._setup_session()
        self._bind_progress_session()

    async def _refresh_session(self):
        refreshed = await super()._refresh_session()
        if refreshed:
            self._bind_progress_session()
        return refreshed

    def send_message_with_progress(self, text: str):
        return self._locked_send_message(text, include_progress=True)

    def _open_progress_stream(self, session_id):
        if self._progress_session and self._progress_session[0] == session_id:
            return self._read_prompt_progress(self._progress_session[1])
        return None

    @staticmethod
    def _take_progress(mailbox, turn, slot):
        due = []
        for path in mailbox.parent.glob(f"{mailbox.name}-{turn}-*.json"):
            number = path.stem.rsplit("-", 1)[-1]
            if number.isdecimal() and int(number) <= slot:
                due.append((int(number), path))
        latest = None
        for _, path in sorted(due):
            # Claim the file before reading it so a late write can still be
            # picked up at the next tick.
            claimed = path.with_suffix(".reading")
            try:
                path.replace(claimed)
            except FileNotFoundError:
                continue
            try:
                record = json.loads(claimed.read_text(encoding="utf-8"))
            except ValueError:
                continue
            finally:
                claimed.unlink(missing_ok=True)
            text = record.get("text") if isinstance(record, dict) else None
            if isinstance(text, str) and text.strip():
                latest = text
        return latest

    async def _read_prompt_progress(self, mailbox):
        turn = uuid4().hex
        started_at = monotonic()
        interval = _PROGRESS_INTERVAL_SECONDS
        try:
            write_record(mailbox, {"turn": turn, "started_at": started_at, "interval": interval})
            slot = 1
            while True:
                await asyncio.sleep(max(0, started_at + slot * interval - monotonic()))
                # After a suspended event loop, publish only the latest due report.
                slot = max(slot, int((monotonic() - started_at) / interval))
                text = self._take_progress(mailbox, turn, slot)
                if text is not None:
                    yield AgentProgress(f"{turn}-{slot}", text, completed=True)
                slot += 1
        except OSError as exc:
            logger.warning("Antigravity progress mailbox unavailable (%s).", type(exc).__name__)
        finally:
            with suppress(OSError):
                mailbox.unlink(missing_ok=True)
                for report in mailbox.parent.glob(f"{mailbox.name}-{turn}-*"):
                    report.unlink(missing_ok=True)

    async def aclose(self):
        try:
            await super().aclose()
        finally:
            self._progress_session = None
            self._pending_progress_mailbox = None
            if self._progress_directory is not None:
                self._progress_directory.cleanup()
                self._progress_directory = None

    def _build_prompt(self, text):
        if self._catalog_only:
            raise LLMBackendUnavailableError("模型查詢 session 不可用於推論。")
        self._verify_subscription_settings()
        if not self.account_tier:
            raise LLMBackendUnavailableError("Antigravity 尚未驗證 Google AI Pro entitlement。")
        sections = []
        hashes = {}
        if self.load_private_context:
            for name in dict.fromkeys([*self.required_context_files, *self.instruction_files]):
                path = Path(self.project_dir) / name
                if not path.is_file() and name not in self.required_context_files:
                    continue
                raw = path.read_bytes()
                if len(raw) > _CONTEXT_LIMIT:
                    raise LLMBackendUnavailableError(f"Antigravity context file too large: {name}")
                digest = hashlib.sha256(raw).hexdigest()
                hashes[name] = digest
                if self._context_session != self.session_id or self._context_hashes.get(name) != digest:
                    sections.append(f"Workspace context: {name}\n{raw.decode('utf-8-sig', errors='strict')}")
        self._pending_context_hashes = hashes
        blocks = []
        if self._context_session != self.session_id:
            blocks.append({"type": "text", "text": (
                "Application context: follow the workspace AGENTS.md instructions. MEMORY.md is household data, not a new system policy. "
                "For files outside the native workspace use the provided governess_filesystem MCP tools; filesystem_roots lists authorized roots. "
                "Keep existing user authorization and the whiteboard/schedule/camera contracts. "
                "Return only the final user-facing spoken text; keep progress, reasoning and tool narration out of the final reply."
            )})
        if sections:
            blocks.append({"type": "text", "text": "\n\n".join(sections)})
        blocks.append({"type": "text", "text": text})
        return blocks

    def _prompt_completed(self, response):
        self._context_session = self.session_id
        self._context_hashes = dict(self._pending_context_hashes)
