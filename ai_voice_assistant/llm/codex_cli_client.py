import asyncio
from .process_owner import create_owned_subprocess
import hashlib
import json
import logging
import math
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from typing import AsyncGenerator

from .base_client import (
    AgentProgress,
    BaseLLMClient,
    LLMBackendUnavailableError,
    STREAM_ACTIVITY_KEEPALIVE,
    SteerResult,
)
from utils.logger import get_logger, log_event

logger = get_logger(__name__)

_CODEX_UNAVAILABLE_MESSAGE = "無法連線至本地 Codex 助理。"
_CODEX_LOGIN_REQUIRED_MESSAGE = "Codex CLI 尚未登入，請先在終端執行 codex login，再重新啟動。"
_NORMAL_TURN_STATUSES = {"completed"}
_TURN_KEEPALIVE_INTERVAL_SECONDS = 15.0
# JSONL tool-completion events include the full output and can exceed asyncio's
# default 64 KiB readline limit even when individual output deltas are small.
_CODEX_STDIO_LIMIT_BYTES = 16 * 1024 * 1024


@dataclass(slots=True)
class _TurnStreamState:
    queue: asyncio.Queue[str | AgentProgress] = field(default_factory=asyncio.Queue)
    done: asyncio.Event = field(default_factory=asyncio.Event)
    progress: asyncio.Event = field(default_factory=asyncio.Event)
    item_phases: dict[str, str | None] = field(default_factory=dict)
    buffered_deltas: dict[str, list[str]] = field(default_factory=dict)
    streamed_answers: set[str] = field(default_factory=set)
    include_progress: bool = False
    commentary_text: dict[str, str] = field(default_factory=dict)
    completed_commentary: set[str] = field(default_factory=set)
    error: Exception | None = None
    status: str | None = None
    turn_id: str | None = None
    started: bool = False
    interrupt_requested: bool = False
    interrupt_sent: bool = False

    @staticmethod
    def _should_stream_phase(phase: str | None) -> bool:
        return phase in (None, "final_answer")

    def register_item(self, item: dict | None, *, completed: bool = False):
        if not isinstance(item, dict):
            return

        item_id = item.get("id")
        if not item_id:
            return

        phase = item.get("phase") or self.item_phases.get(item_id)
        if self.include_progress and item.get("type") == "agentMessage" and phase is None and not completed:
            # Older servers can identify a message's phase only on completion.
            return
        self.item_phases[item_id] = phase

        buffered = self.buffered_deltas.pop(item_id, [])
        if self.include_progress and phase == "commentary" and item.get("type") == "agentMessage":
            if item_id in self.completed_commentary:
                return
            text = self.commentary_text.get(item_id, "") + "".join(buffered)
            item_text = item.get("text")
            if isinstance(item_text, str) and item_text and (completed or not text):
                text = item_text
            if completed:
                self.completed_commentary.add(item_id)
                self.commentary_text.pop(item_id, None)
            else:
                self.commentary_text[item_id] = text
            if text.strip():
                self.queue.put_nowait(AgentProgress(item_id, text, completed))
            return
        if not self._should_stream_phase(phase):
            return

        if buffered:
            self.streamed_answers.add(item_id)
            for chunk in buffered:
                self.queue.put_nowait(chunk)
        elif completed and item.get("type") == "agentMessage" and item_id not in self.streamed_answers:
            item_text = item.get("text")
            if isinstance(item_text, str) and item_text:
                self.streamed_answers.add(item_id)
                self.queue.put_nowait(item_text)

    def add_delta(self, item_id: str | None, delta: str | None):
        if not item_id or not delta:
            return

        if item_id not in self.item_phases:
            self.buffered_deltas.setdefault(item_id, []).append(delta)
            return

        if self._should_stream_phase(self.item_phases[item_id]):
            self.streamed_answers.add(item_id)
            self.queue.put_nowait(delta)
        elif item_id in self.commentary_text:
            text = self.commentary_text[item_id] + delta
            self.commentary_text[item_id] = text
            if text.strip():
                self.queue.put_nowait(AgentProgress(item_id, text))

    def flush_unknown_deltas(self):
        for item_id, chunks in list(self.buffered_deltas.items()):
            phase = self.item_phases.get(item_id)
            if self._should_stream_phase(phase):
                for chunk in chunks:
                    self.queue.put_nowait(chunk)
            del self.buffered_deltas[item_id]


class CodexCLIClient(BaseLLMClient):
    """
    Maintain a Codex connection through the CLI app-server stdio transport.
    """

    supports_steering = True

    def __init__(
        self,
        project_dir: str = "./",
        thread_id: str | None = None,
        model: str | None = None,
        reasoning_effort: str = "low",
        personality: str = "friendly",
        sandbox: str = "danger-full-access",
        approval_policy: str = "never",
        request_timeout_seconds: float = 30.0,
        fast_mode: bool | None = None,
    ):
        self.project_dir = os.path.abspath(project_dir)
        os.makedirs(self.project_dir, exist_ok=True)

        self.thread_id = thread_id
        self.model = model or None
        self.reasoning_effort = reasoning_effort or "low"
        self.fast_mode = fast_mode
        self.personality = personality or "friendly"
        self.sandbox = sandbox or "danger-full-access"
        self.approval_policy = approval_policy or "never"
        try:
            parsed_timeout = float(request_timeout_seconds)
        except (TypeError, ValueError):
            parsed_timeout = 30.0
        if not math.isfinite(parsed_timeout):
            parsed_timeout = 30.0
        self.request_timeout_seconds = max(1.0, parsed_timeout)

        self.process = None
        self._request_id = 1
        self._response_futures: dict[int, asyncio.Future] = {}
        self._receive_task = None
        self._stderr_task = None
        self._interrupt_tasks: set[asyncio.Task] = set()
        self._start_lock = None
        self._session_lock = None
        self._turn_lock = None
        self._ready_event = asyncio.Event()
        self._cancel_flag = False
        self._auth_unavailable_message: str | None = None
        self._pending_turn_state: _TurnStreamState | None = None
        self._turn_states: dict[str, _TurnStreamState] = {}
        self._retired_turn_ids: dict[str, None] = {}
        self._active_turn_id: str | None = None
        self._expected_process_exit = False
        # Only actual notifications for the current turn update this timestamp;
        # locally generated keepalives are not evidence of backend progress.
        self.last_backend_progress_at: float | None = None

    def _persist_thread_id(self):
        # Thread IDs are runtime-only state and should not be persisted to config.
        return

    def _get_session_lock(self) -> asyncio.Lock:
        if self._session_lock is None:
            self._session_lock = asyncio.Lock()
        return self._session_lock

    def _get_turn_lock(self) -> asyncio.Lock:
        if self._turn_lock is None:
            self._turn_lock = asyncio.Lock()
        return self._turn_lock

    def _needs_server_start(self) -> bool:
        return (
            not self.process
            or self.process.returncode is not None
            or (self._receive_task is not None and self._receive_task.done())
        )

    async def _drain_task(self, task, *, task_name: str, timeout: float = 1.0):
        if task is None:
            return
        if not task.done():
            task.cancel()
        try:
            await asyncio.wait_for(task, timeout=timeout)
        except asyncio.CancelledError:
            pass  # pragma: no cover
        except asyncio.TimeoutError:
            log_event(
                logger,
                logging.WARNING,
                "codex.shutdown_task_timeout",
                task=task_name,
                timeout_seconds=timeout,
            )
        except Exception as exc:
            log_event(
                logger,
                logging.WARNING,
                "codex.shutdown_task_failed",
                task=task_name,
                error_type=type(exc).__name__,
                error=str(exc),
            )

    async def _drain_interrupt_tasks(self):
        for task in tuple(self._interrupt_tasks):
            await self._drain_task(task, task_name="interrupt")
        self._interrupt_tasks.clear()

    async def _wait_for_process_exit(self, process, *, timeout: float = 3.0):
        if process is None:
            return
        try:
            await asyncio.wait_for(process.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            log_event(
                logger,
                logging.WARNING,
                "codex.process_wait_timeout",
                timeout_seconds=timeout,
            )
        except Exception as exc:
            log_event(
                logger,
                logging.WARNING,
                "codex.process_wait_failed",
                error_type=type(exc).__name__,
                error=str(exc),
            )

    async def _terminate_process(self, process):
        owner = getattr(self, '_process_job', None)
        if owner is not None:
            self._process_job = None
            owner.close()
            await self._wait_for_process_exit(process)
            close_transport = getattr(getattr(process, '_transport', None), 'close', None)
            if callable(close_transport):
                close_transport()
            return
        if process is None or process.returncode is not None:
            return

        stdin = getattr(process, "stdin", None)
        if stdin is not None:
            try:
                stdin.close()
            except Exception:
                pass
            wait_closed = getattr(stdin, "wait_closed", None)
            if callable(wait_closed):
                try:
                    await asyncio.wait_for(wait_closed(), timeout=1.0)
                except Exception:
                    pass

        if process.returncode is not None:
            return

        pid = getattr(process, "pid", None)
        if sys.platform == "win32" and isinstance(pid, int) and pid > 0:
            import subprocess

            creationflags = subprocess.CREATE_NO_WINDOW
            try:
                killer = await asyncio.create_subprocess_exec(
                    "taskkill",
                    "/T",
                    "/F",
                    "/PID",
                    str(pid),
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                    creationflags=creationflags,
                )
                await asyncio.wait_for(killer.wait(), timeout=5.0)
                killer_transport = getattr(killer, "_transport", None)
                close_killer_transport = getattr(killer_transport, "close", None)
                if callable(close_killer_transport):
                    close_killer_transport()
            except Exception:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass  # pragma: no cover
        else:
            try:
                process.kill()
            except ProcessLookupError:
                pass  # pragma: no cover

        await self._wait_for_process_exit(process)
        process_transport = getattr(process, "_transport", None)
        close_process_transport = getattr(process_transport, "close", None)
        if callable(close_process_transport):
            close_process_transport()

    async def _cleanup_failed_start(self):
        process = self.process
        if process and (process.returncode is None or getattr(self, '_process_job', None) is not None):
            self._expected_process_exit = True
            await self._terminate_process(process)

        await self._drain_task(self._receive_task, task_name="receive")
        await self._drain_task(self._stderr_task, task_name="stderr")
        await self._drain_interrupt_tasks()

        self.process = None
        self._receive_task = None
        self._stderr_task = None
        self._ready_event.clear()
        self._pending_turn_state = None
        self._active_turn_id = None
        self._turn_states.clear()

        for future in list(self._response_futures.values()):
            if not future.done():
                future.cancel()
        self._response_futures.clear()

    async def _start_server(self):
        if self._start_lock is None:
            self._start_lock = asyncio.Lock()

        async with self._start_lock:
            if not self._needs_server_start():
                log_event(logger, logging.DEBUG, "codex.start_skipped", reason="already_running")
                return

            if self.process is not None:
                await self._cleanup_failed_start()

            codex_path = shutil.which("codex") or "codex"
            cmd = [codex_path, "app-server", "--listen", "stdio://"]
            if self.fast_mode is True:
                cmd.extend(["--enable", "fast_mode"])
            creationflags = 0
            if sys.platform == "win32":
                import subprocess

                creationflags = subprocess.CREATE_NO_WINDOW

            startup_succeeded = False
            self._auth_unavailable_message = None
            self._expected_process_exit = False

            try:
                log_event(
                    logger,
                    logging.DEBUG,
                    "codex.starting",
                    command=" ".join(cmd),
                    project_dir=self.project_dir,
                    restore_thread=bool(self.thread_id),
                )

                self.process, self._process_job = await create_owned_subprocess(
                    *cmd,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    limit=_CODEX_STDIO_LIMIT_BYTES,
                    cwd=self.project_dir,
                    creationflags=creationflags,
                )
                self._receive_task = asyncio.create_task(self._receive_loop())
                self._stderr_task = asyncio.create_task(self._stderr_loop())

                init_resp = await self._send_request(
                    "initialize",
                    {
                        "clientInfo": {
                            "name": "ai_voice_assistant",
                            "version": "2.2",
                            "title": "AI Voice Assistant",
                        },
                        "capabilities": {
                            "experimentalApi": False,
                        },
                    },
                )
                self._raise_for_error(init_resp, "Codex initialize failed")
                await self._send_notification("initialized")

                account_resp = await self._send_request("account/read", {"refreshToken": False})
                self._raise_for_error(account_resp, "Codex account/read failed")
                account_result = account_resp.get("result", {}) or {}
                if self._account_requires_login(account_result):
                    self._auth_unavailable_message = _CODEX_LOGIN_REQUIRED_MESSAGE
                    self._ready_event.set()
                    startup_succeeded = True
                    log_event(logger, logging.WARNING, "codex.auth_required")
                    return

                if getattr(self, '_catalog_only', False):
                    # Startup capability lookup does not create a conversation.
                    self._ready_event.set()
                    startup_succeeded = True
                    return
                await self._maybe_populate_default_model()

                if self.thread_id:
                    try:
                        await self._resume_thread()
                    except RuntimeError as exc:
                        log_event(
                            logger,
                            logging.WARNING,
                            "codex.thread_resume_failed",
                            thread_id=self.thread_id,
                            error=str(exc),
                        )
                        self.thread_id = None
                        await self._start_thread()
                else:
                    await self._start_thread()

                self._ready_event.set()
                startup_succeeded = True
            except Exception as exc:
                log_event(
                    logger,
                    logging.ERROR,
                    "codex.start_failed",
                    error_type=type(exc).__name__,
                    error=str(exc),
                )
                raise LLMBackendUnavailableError(_CODEX_UNAVAILABLE_MESSAGE) from exc
            finally:
                if not startup_succeeded:
                    self.thread_id = None
                    self._persist_thread_id()
                    await self._cleanup_failed_start()

    async def _maybe_populate_default_model(self):
        if self.model:
            return

        try:
            model_resp = await self._send_request("model/list", {"limit": 50, "includeHidden": False})
            if "error" in model_resp:
                return
            models = (model_resp.get("result", {}) or {}).get("data", [])
            selected = None
            for model in models:
                if model.get("isDefault"):
                    selected = model
                    break
            if selected is None and models:
                selected = next((model for model in models if not model.get("hidden")), models[0])
            if selected:
                self.model = selected.get("model") or selected.get("id") or self.model
        except Exception:
            logger.debug("Failed to fetch Codex default model.", exc_info=True)

    def _thread_start_params(self) -> dict:
        params = {
            "cwd": self.project_dir,
            "model": self.model,
            "personality": self.personality,
            "sandbox": self.sandbox,
            "approvalPolicy": self.approval_policy,
        }
        if self.fast_mode is not None:
            params["serviceTier"] = "fast" if self.fast_mode else "default"
        return params

    async def _request_thread(self, method: str, params: dict):
        response = await self._send_request(method, params)
        error = response.get("error") or {}
        if (params.get("serviceTier") == "default" and error.get("code") in (-32600, -32602)
                and "unknown variant `default`" in error.get("message", "")):
            # Older app servers use a nullable enum without the explicit default value.
            response = await self._send_request(method, dict(params, serviceTier=None))
        return response

    async def _start_thread(self):
        response = await self._request_thread("thread/start", self._thread_start_params())
        self._raise_for_error(response, "Codex thread/start failed")
        result = response.get("result", {}) or {}
        thread = result.get("thread", {}) or {}
        thread_id = thread.get("id")
        if not thread_id:
            raise RuntimeError("Codex thread/start did not return a thread id")
        self.thread_id = thread_id
        self._persist_thread_id()
        if not self.model:
            self.model = result.get("model") or self.model

    async def _resume_thread(self):
        params = self._thread_start_params()
        params["threadId"] = self.thread_id
        response = await self._request_thread("thread/resume", params)
        self._raise_for_error(response, "Codex thread/resume failed")
        result = response.get("result", {}) or {}
        thread = result.get("thread", {}) or {}
        thread_id = thread.get("id") or self.thread_id
        if not thread_id:
            raise RuntimeError("Codex thread/resume did not return a thread id")
        self.thread_id = thread_id
        self._persist_thread_id()
        if not self.model:
            self.model = result.get("model") or self.model

    def _build_turn_sandbox_policy(self) -> dict | None:
        if self.sandbox == "danger-full-access":
            return {"type": "dangerFullAccess"}
        if self.sandbox == "workspace-write":
            return {"type": "workspaceWrite"}
        if self.sandbox == "read-only":
            return {"type": "readOnly"}
        return None

    async def _send_request(self, method: str, params: dict):
        if not self.process or self.process.stdin is None:
            raise RuntimeError("Codex CLI process is not available")

        req_id = self._request_id
        self._request_id += 1

        loop = asyncio.get_running_loop()
        future = loop.create_future()
        self._response_futures[req_id] = future

        msg = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
            "params": params,
        }

        try:
            payload = json.dumps(msg, ensure_ascii=False) + "\n"
            log_event(logger, logging.DEBUG, "codex.request_sent", request_id=req_id, method=method)
            self.process.stdin.write(payload.encode("utf-8"))
            await self.process.stdin.drain()
            return await asyncio.wait_for(future, timeout=self.request_timeout_seconds)
        finally:
            self._response_futures.pop(req_id, None)

    async def _send_notification(self, method: str, params: dict | None = None):
        if not self.process or self.process.stdin is None:
            raise RuntimeError("Codex CLI process is not available")

        msg = {
            "jsonrpc": "2.0",
            "method": method,
        }
        if params is not None:
            msg["params"] = params

        payload = json.dumps(msg, ensure_ascii=False) + "\n"
        log_event(logger, logging.DEBUG, "codex.notification_sent", method=method)
        self.process.stdin.write(payload.encode("utf-8"))
        await self.process.stdin.drain()

    async def _send_error_response(self, request_id, message: str):
        if not self.process or self.process.stdin is None:
            return

        payload = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {
                    "code": -32601,
                    "message": message,
                },
            },
            ensure_ascii=False,
        ) + "\n"
        self.process.stdin.write(payload.encode("utf-8"))
        await self.process.stdin.drain()

    async def _stderr_loop(self):
        try:
            while self.process and self.process.returncode is None:
                line = await self.process.stderr.readline()
                if not line:
                    break

                text = line.decode("utf-8", errors="replace").strip()
                if not text:
                    continue

                level = logging.WARNING if any(
                    token in text.lower()
                    for token in ("error", "failed", "exception", "warn")
                ) else logging.DEBUG
                log_event(
                    logger, level, "codex.stderr", chars=len(text),
                    turn_active=bool(self._active_turn_id or self._pending_turn_state),
                    **self._stderr_diagnostic_fields(text),
                )
        except asyncio.CancelledError:
            raise

    @staticmethod
    def _stderr_diagnostic_fields(text: str) -> dict:
        # Preserve diagnostic identity without recording private stderr bodies.
        normalized = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
        normalized = re.sub(r"^\d{4}-\d{2}-\d{2}T[\d:.]+(?:Z|[+-]\d{2}:?\d{2})?\s+", "", normalized)
        lowered = normalized.lower()
        categories = (
            ("telemetry", ("telemetry", "opentelemetry", "otel")),
            ("authentication", ("authentication", "unauthorized", "login required", "token refresh")),
            ("rate_limit", ("rate limit", "rate_limit", "too many requests")),
            ("transport", ("websocket", "connection", "network", "tls", "dns")),
        )
        category = next(
            (name for name, tokens in categories if any(token in lowered for token in tokens)),
            "unknown",
        )
        return {
            "category": category,
            "fingerprint": hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12],
        }

    async def _receive_loop(self):
        error = RuntimeError("Codex CLI process terminated unexpectedly")
        try:
            while self.process and self.process.returncode is None:
                line = await self.process.stdout.readline()
                if not line:
                    break

                text = line.decode("utf-8", errors="replace").strip()
                if not text:
                    continue

                log_event(logger, logging.DEBUG, "codex.stdout_received", bytes=len(line))

                try:
                    data = json.loads(text)
                except json.JSONDecodeError:
                    log_event(logger, logging.DEBUG, "codex.stdout_non_json", chars=len(text))
                    continue

                if not isinstance(data, dict):
                    continue

                if "id" in data and "method" in data:
                    await self._handle_server_request(data)
                    continue

                if "id" in data:
                    req_id = data["id"]
                    future = self._response_futures.get(req_id)
                    if future is not None:
                        if not future.done():
                            future.set_result(data)
                        self._response_futures.pop(req_id, None)
                    else:
                        log_event(
                            logger,
                            logging.DEBUG,
                            "codex.response_ignored",
                            request_id=req_id,
                            reason="unknown_or_late",
                        )
                    continue

                if "method" in data:
                    await self._handle_notification(data["method"], data.get("params", {}) or {})
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Do not log raw protocol payloads or exception text: they may
            # contain private tool output. Preserve the failure category.
            log_event(
                logger,
                logging.ERROR,
                "codex.receive_failed",
                error_type=type(exc).__name__,
                stream_limit_bytes=_CODEX_STDIO_LIMIT_BYTES,
            )
            error = RuntimeError(
                f"Codex CLI stdout reader failed ({type(exc).__name__})"
            )
        finally:
            self._ready_event.clear()
            exit_code = getattr(self.process, "returncode", None)
            if exit_code not in (None, 0) and not self._expected_process_exit:
                log_event(logger, logging.WARNING, "codex.process_terminated", exit_code=exit_code)

            for future in list(self._response_futures.values()):
                if not future.done():
                    future.set_exception(error)

            if self._pending_turn_state is not None:
                if not self._pending_turn_state.done.is_set():
                    self._pending_turn_state.error = error
                    self._pending_turn_state.done.set()
                self._pending_turn_state = None

            for state in self._turn_states.values():
                if state.done.is_set():
                    continue
                state.error = error
                state.done.set()

    async def _handle_server_request(self, data: dict):
        request_id = data.get("id")
        method = data.get("method", "unknown")
        log_event(logger, logging.WARNING, "codex.server_request_received", method=method)
        if request_id is None:
            return
        try:
            await self._send_error_response(request_id, f"Unsupported server request: {method}")
        except Exception:
            logger.debug("Failed to reject Codex server request.", exc_info=True)

    async def _handle_notification(self, method: str, params: dict):
        if method.startswith(("item/", "turn/")) and params.get("threadId", self.thread_id) != self.thread_id:
            return
        turn_id = params.get("turnId") or (params.get("turn") or {}).get("id")
        if turn_id in self._retired_turn_ids:
            return
        if method.startswith("item/") or method in ("turn/started", "turn/plan/updated"):
            state = self._turn_states.get(turn_id) if turn_id else None
            if state is None and method == "turn/started":
                state = self._pending_turn_state
            if (
                state is not None
                and not state.done.is_set()
                and (
                    state is self._pending_turn_state
                    or (self._pending_turn_state is None and turn_id == self._active_turn_id)
                )
                and params.get("threadId", self.thread_id) == self.thread_id
            ):
                self.last_backend_progress_at = time.monotonic()
                state.progress.set()

        if method == "turn/started":
            await self._handle_turn_started(params)
            return

        if method in ("item/started", "item/completed", "item/agentMessage/delta"):
            turn_id = params.get("turnId")
            state = self._turn_states.get(turn_id)
            if state is None:
                pending = self._pending_turn_state
                if pending is None or pending.turn_id not in (None, turn_id):
                    return
                state = self._get_turn_state(turn_id)
            if not state.done.is_set():
                if method == "item/agentMessage/delta":
                    state.add_delta(params.get("itemId"), params.get("delta"))
                else:
                    state.register_item(params.get("item"), completed=method == "item/completed")
            return

        if method == "turn/completed":
            turn = params.get("turn", {}) or {}
            turn_id = turn.get("id")
            if not turn_id:
                return
            state = self._turn_states.get(turn_id)
            if state is None:
                pending = self._pending_turn_state
                if pending is None or pending.turn_id not in (None, turn_id):
                    return
                state = self._get_turn_state(turn_id)
            if state.done.is_set():
                return
            state.status = turn.get("status")
            state.flush_unknown_deltas()
            if turn.get("status") == "failed":
                error_message = self._extract_turn_error_message(turn)
                state.error = RuntimeError(f"Codex CLI turn failed: {error_message}")
            elif (
                turn.get("status") not in _NORMAL_TURN_STATUSES
                and not state.interrupt_requested
            ):
                status = turn.get("status") or "unknown"
                state.error = RuntimeError(
                    f"Codex CLI turn ended unexpectedly with status: {status}"
                )
            state.done.set()
            if self._active_turn_id == turn_id:
                self._active_turn_id = None
            return

        if method == "account/updated":
            auth_mode = params.get("authMode")
            if auth_mode is None:
                if "authMode" in params:
                    self._auth_unavailable_message = _CODEX_LOGIN_REQUIRED_MESSAGE
            else:
                self._auth_unavailable_message = None
            return

    async def _handle_turn_started(self, params: dict):
        turn = params.get("turn", {}) or {}
        turn_id = turn.get("id")
        if not turn_id or turn_id in self._retired_turn_ids:
            return

        state = self._turn_states.get(turn_id)
        if state is None:
            state = self._pending_turn_state
            if state is None or state.turn_id not in (None, turn_id):
                return
            self._turn_states[turn_id] = state
        if state.done.is_set():
            return

        state.turn_id = turn_id
        state.started = True
        self._active_turn_id = turn_id

        if state.interrupt_requested and not state.interrupt_sent:
            self._schedule_turn_interrupt(state)

    def _schedule_turn_interrupt(self, state: _TurnStreamState):
        state.interrupt_sent = True
        # The receive loop must remain free to read the RPC response.
        task = asyncio.create_task(self._interrupt_turn(state.turn_id))
        self._interrupt_tasks.add(task)
        task.add_done_callback(self._interrupt_tasks.discard)

    def _get_turn_state(self, turn_id: str | None) -> _TurnStreamState:
        if turn_id and turn_id in self._turn_states:
            return self._turn_states[turn_id]

        if self._pending_turn_state is None:
            self._pending_turn_state = _TurnStreamState()

        if turn_id:
            self._pending_turn_state.turn_id = turn_id
            self._turn_states[turn_id] = self._pending_turn_state

        return self._pending_turn_state

    @staticmethod
    def _extract_error_message(payload: dict) -> str:
        error = payload.get("error")
        if isinstance(error, dict):
            return error.get("message") or json.dumps(error, ensure_ascii=False)
        if error is None:
            return ""
        return str(error)

    @staticmethod
    def _extract_turn_error_message(turn: dict) -> str:
        error = turn.get("error")
        if isinstance(error, dict):
            return error.get("message") or json.dumps(error, ensure_ascii=False)
        return "未知錯誤"

    @staticmethod
    def _account_requires_login(account_result: dict) -> bool:
        if not isinstance(account_result, dict):
            return True
        return bool(account_result.get("requiresOpenaiAuth")) and account_result.get("account") is None

    @classmethod
    def _raise_for_error(cls, payload: dict, fallback_message: str):
        if "error" not in payload:
            return
        message = cls._extract_error_message(payload)
        raise RuntimeError(message or fallback_message)

    async def _interrupt_turn(self, turn_id: str) -> bool:
        if not self.thread_id or not turn_id:
            return False
        try:
            response = await self._send_request(
                "turn/interrupt",
                {
                    "threadId": self.thread_id,
                    "turnId": turn_id,
                },
            )
            self._raise_for_error(response, "Codex turn/interrupt failed")
            return True
        except Exception as exc:
            log_event(
                logger,
                logging.WARNING,
                "codex.interrupt_failed",
                turn_id=turn_id,
                error_type=type(exc).__name__,
                error=str(exc),
            )
            return False

    async def _abort_unstarted_turn(self, state: _TurnStreamState):
        state.status = "interrupted"
        state.interrupt_requested = True
        state.done.set()
        turn_id = state.turn_id
        if turn_id and self._active_turn_id == turn_id:
            self._active_turn_id = None

        async with self._get_session_lock():
            process = self.process
            receive_task = self._receive_task
            stderr_task = self._stderr_task
            if process and process.returncode is None:
                self._expected_process_exit = True
                await self._terminate_process(process)
            await self._drain_task(receive_task, task_name="receive")
            await self._drain_task(stderr_task, task_name="stderr")

            if self.process is process:
                self.process = None
                self._receive_task = None
                self._stderr_task = None
                self._ready_event.clear()
                self.thread_id = None
                self._persist_thread_id()

        log_event(
            logger,
            logging.INFO,
            "codex.unstarted_turn_aborted",
            turn_id=turn_id,
        )

    def can_steer(self) -> bool:
        turn = self._turn_states.get(self._active_turn_id)
        return (
            self.supports_steering and not self._cancel_flag and bool(self.thread_id)
            and turn is not None and turn.started and not turn.done.is_set() and not turn.interrupt_requested
        )

    async def steer_message(self, text: str) -> SteerResult:
        if not self.can_steer():
            return SteerResult.NOT_READY
        turn_id = self._active_turn_id
        try:
            response = await self._send_request("turn/steer", {
                "threadId": self.thread_id,
                "expectedTurnId": turn_id,
                "input": [{"type": "text", "text": text}],
            })
        except (OSError, RuntimeError, TimeoutError):
            return SteerResult.UNCONFIRMED
        if "error" in response:
            if (response.get("error") or {}).get("code") == -32601:
                self.supports_steering = False
            return SteerResult.REJECTED
        if (response.get("result") or {}).get("turnId") == turn_id:
            return SteerResult.ACCEPTED
        return SteerResult.UNCONFIRMED

    async def send_message(self, text: str) -> AsyncGenerator[str, None]:
        stream = self.send_message_with_progress(text, include_progress=False)
        try:
            async for chunk in stream:
                if isinstance(chunk, str):
                    yield chunk
        finally:
            await stream.aclose()

    async def send_message_with_progress(
        self, text: str, *, include_progress: bool = True
    ) -> AsyncGenerator[str | AgentProgress, None]:
        async with self._get_turn_lock():
            stream = self._send_message(text, include_progress=include_progress)
            try:
                async for chunk in stream:
                    yield chunk
            finally:
                await stream.aclose()

    async def _send_message(self, text: str, *, include_progress: bool = False) -> AsyncGenerator[str | AgentProgress, None]:
        self._cancel_flag = False
        self.last_backend_progress_at = None
        started_here = False
        unavailable_message = None
        turn_state = None
        queue_task = None
        done_task = None
        keepalive_task = None
        progress_task = None
        abort_unstarted_state = None
        awaiting_turn_id = False
        try:
            async with self._get_session_lock():
                if self._needs_server_start():
                    self._ready_event.clear()
                    started_here = True
                    await self._start_server()

                if self._auth_unavailable_message:
                    unavailable_message = self._auth_unavailable_message
                elif started_here and not self._ready_event.is_set():
                    unavailable_message = _CODEX_UNAVAILABLE_MESSAGE
                else:
                    if not self._ready_event.is_set():
                        try:
                            await asyncio.wait_for(self._ready_event.wait(), timeout=5.0)
                        except asyncio.TimeoutError:
                            unavailable_message = _CODEX_UNAVAILABLE_MESSAGE

                    if (
                        unavailable_message is None
                        and (
                            not self.process
                            or self.process.returncode is not None
                            or not self.thread_id
                        )
                    ):
                        unavailable_message = _CODEX_UNAVAILABLE_MESSAGE

                if unavailable_message is None:
                    turn_state = _TurnStreamState(include_progress=include_progress)
                    self._pending_turn_state = turn_state

                    params = {
                        "threadId": self.thread_id,
                        "input": [{"type": "text", "text": text}],
                        "cwd": self.project_dir,
                        "model": self.model,
                        "effort": self.reasoning_effort,
                        "personality": self.personality,
                        "approvalPolicy": self.approval_policy,
                        "sandboxPolicy": self._build_turn_sandbox_policy(),
                    }

                    awaiting_turn_id = True
                    response = await self._send_request("turn/start", params)
                    if "error" in response:
                        awaiting_turn_id = False
                    self._raise_for_error(response, "Codex turn/start failed")

                    turn = (response.get("result", {}) or {}).get("turn", {}) or {}
                    turn_id = turn.get("id")
                    if not turn_id or turn_state.turn_id not in (None, turn_id):
                        raise RuntimeError("Codex turn/start returned an unexpected turn ID")
                    awaiting_turn_id = False
                    turn_state.turn_id = turn_id
                    self._turn_states[turn_id] = turn_state
                    self._pending_turn_state = None
                    if not turn_state.done.is_set():
                        self._active_turn_id = turn_id
                        if turn_state.interrupt_requested:
                            if turn_state.started:
                                if not turn_state.interrupt_sent:
                                    self._schedule_turn_interrupt(turn_state)
                            else:
                                abort_unstarted_state = turn_state

            if unavailable_message is not None:
                raise LLMBackendUnavailableError(unavailable_message)

            if abort_unstarted_state is not None:
                await self._abort_unstarted_turn(abort_unstarted_state)

            queue_task = asyncio.create_task(turn_state.queue.get())
            done_task = asyncio.create_task(turn_state.done.wait())
            progress_task = asyncio.create_task(turn_state.progress.wait())
            keepalive_task = asyncio.create_task(
                asyncio.sleep(_TURN_KEEPALIVE_INTERVAL_SECONDS)
            )

            while True:
                done, pending = await asyncio.wait(
                    [queue_task, done_task, keepalive_task, progress_task],
                    return_when=asyncio.FIRST_COMPLETED,
                )

                if queue_task in done:
                    chunk = queue_task.result()
                    yield chunk
                    queue_task = asyncio.create_task(turn_state.queue.get())

                if keepalive_task in done and done_task not in done:
                    yield STREAM_ACTIVITY_KEEPALIVE
                    keepalive_task = asyncio.create_task(
                        asyncio.sleep(_TURN_KEEPALIVE_INTERVAL_SECONDS)
                    )

                if progress_task in done and done_task not in done:
                    turn_state.progress.clear()
                    yield STREAM_ACTIVITY_KEEPALIVE
                    progress_task = asyncio.create_task(turn_state.progress.wait())

                if done_task in done:
                    while not turn_state.queue.empty():
                        yield turn_state.queue.get_nowait()
                    if turn_state.error is not None:
                        raise turn_state.error
                    break

        finally:
            for task in (queue_task, done_task, keepalive_task, progress_task):
                if task is None or task.done():
                    continue
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass  # pragma: no cover

            if turn_state is not None and not turn_state.done.is_set():
                turn_state.interrupt_requested = True
                if turn_state.started:
                    try:
                        async with asyncio.timeout(2.0):
                            if not turn_state.interrupt_sent:
                                turn_state.interrupt_sent = True
                                await self._interrupt_turn(turn_state.turn_id)
                            if self._receive_task is not None and not self._receive_task.done():
                                await turn_state.done.wait()
                    except TimeoutError:
                        # Reconnect before starting another turn on this thread.
                        async with self._get_session_lock():
                            await self._cleanup_failed_start()
                elif awaiting_turn_id or turn_state.turn_id:
                    # The server may have accepted the request before the RPC reply
                    # was cancelled. Reset the transport without discarding the thread.
                    async with self._get_session_lock():
                        await self._cleanup_failed_start()

            if turn_state is not None and self._pending_turn_state is turn_state:
                self._pending_turn_state = None

            if turn_state is not None:
                turn_id = turn_state.turn_id
                if turn_id:
                    self._turn_states.pop(turn_id, None)
                    self._retired_turn_ids[turn_id] = None
                    if len(self._retired_turn_ids) > 32:
                        self._retired_turn_ids.pop(next(iter(self._retired_turn_ids)))
                    if self._active_turn_id == turn_id:
                        self._active_turn_id = None

    async def cancel(self):
        self._cancel_flag = True
        turn_id = self._active_turn_id
        if turn_id:
            state = self._turn_states.get(turn_id)
            if state is not None:
                if state.done.is_set():
                    return
                state.interrupt_requested = True
                if not state.started:
                    if not state.interrupt_sent:
                        state.interrupt_sent = True
                        await self._abort_unstarted_turn(state)
                    return
                if state.interrupt_sent:
                    return
                state.interrupt_sent = True
            await self._interrupt_turn(turn_id)
            return

        if self._pending_turn_state is not None:
            self._pending_turn_state.interrupt_requested = True

    async def refresh_session(self) -> bool:
        async with self._get_session_lock():
            if self._needs_server_start():
                self.thread_id = None
                self._persist_thread_id()
                await self._start_server()
                return bool(self.process and self.process.returncode is None and self.thread_id)

            if self._auth_unavailable_message:
                return False

            self.thread_id = None
            self._persist_thread_id()
            await self._start_thread()
            return bool(self.thread_id)

    async def ensure_ready(self) -> bool:
        async with self._get_session_lock():
            if self._needs_server_start():
                self._ready_event.clear()
                await self._start_server()

            if self._auth_unavailable_message:
                raise LLMBackendUnavailableError(self._auth_unavailable_message)

            if not self._ready_event.is_set():
                try:
                    await asyncio.wait_for(
                        self._ready_event.wait(),
                        timeout=self.request_timeout_seconds,
                    )
                except asyncio.TimeoutError as exc:
                    raise LLMBackendUnavailableError(
                        "Codex CLI startup timed out."
                    ) from exc

            if not self.process or self.process.returncode is not None or not self.thread_id:
                raise LLMBackendUnavailableError(_CODEX_UNAVAILABLE_MESSAGE)

            return True

    async def aclose(self):
        owner = getattr(self, '_process_job', None)
        if owner is not None:
            owner.close()
        try:
            await asyncio.wait_for(self.cancel(), timeout=1.0)
        except asyncio.TimeoutError:
            log_event(logger, logging.WARNING, "codex.cancel_timeout", timeout_seconds=1.0)
        except Exception as exc:
            log_event(
                logger,
                logging.WARNING,
                "codex.cancel_failed_during_close",
                error_type=type(exc).__name__,
                error=str(exc),
            )

        process = self.process
        if process and (process.returncode is None or owner is not None):
            self._expected_process_exit = True
            await self._terminate_process(process)

        await self._drain_task(self._receive_task, task_name="receive")
        await self._drain_task(self._stderr_task, task_name="stderr")

        await self._drain_interrupt_tasks()
        for future in list(self._response_futures.values()):
            if not future.done():
                future.cancel()
        self._response_futures.clear()
        self._pending_turn_state = None
        self._turn_states.clear()
        self._active_turn_id = None

        self.process = None
        self._receive_task = None
        self._stderr_task = None
        self._ready_event.clear()

    def __del__(self):
        if self.process and self.process.returncode is None:
            try:
                self.process.kill()
            except ProcessLookupError:
                pass  # pragma: no cover
