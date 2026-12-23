# LLM 通訊層（LLM）

這一層負責把同一個上層介面對接到不同的 LLM 後端。

## `base_client.py`

定義所有後端共用的抽象介面：

- `send_message(text)`：回傳逐段文字的 async generator
- `cancel()`：中斷目前請求
- `refresh_session()`：選配實作，不是每個 backend 都支援
- `aclose()`：釋放 subprocess 或背景 task

## `client_factory.py`

根據 layered config 的 `llm.active_backend` 建立對應 client。

目前 public config / UI 開放：

- `codex_cli`
- `antigravity_cli`
- `opencode_cli`
- `grok_cli`
- `claude_code`

正式入口在五步初始設定選擇 backend，再由 `model_catalog.py` 向已安裝 CLI 查詢 model／effort；主畫面不切換設定。空 model／effort 可以是 backend config 的預設，但正式啟動必須完成能力查詢並選擇實際回報的 model。

## Sophia context 與工具

- `agent_workspace_template/AGENTS.md`、`TOOLS.md` 是公開行為／工具契約；執行時使用 private workspace 的版本，bootstrap 只補缺少檔案，不同步覆寫既有檔案。
- 一般對話的共同 prompt 由 `core/assistant.py` 加入時間、本次 UI／輸出方式、規則載入指引與 active whiteboard metadata。CLI 自動載入能力不同；Claude client 目前沒有自行預載 AGENTS／MEMORY 的專用參數，需依共同 prompt 指引使用可用讀檔工具，不能只憑 frontmatter 假設已載入。
- 專案提供 shell 可執行的 whiteboard／schedule／camera wrappers，不是所有 CLI 的原生 function tools；web search、看圖、瀏覽器控制及其他能力依 backend／安裝／授權而定。
- 對話氣泡只顯示純文字，文字輸入也可能走 TTS；格式化展示用白板。Antigravity、Codex、Grok 會限制或過濾操作旁白，不保證中間過渡語會送達家人。
- 一般 heartbeat 僅使用既有 context、不可寫檔或執行 shell；已確認排程收到獨立的 task prompt。兩者都不把完整白板本文注入無關背景回合。

## `semantic_chunker.py`

目前的切句規則如下：

- 只會在指定標點出現時切句
- 預設會搭配 layered config 讀入切分標點
- `flush()` 會把 buffer 剩餘內容一次吐出
- `reset()` 只負責清空 buffer，避免跨對話殘留

## `codex_cli_client.py`

- 使用 `codex app-server --listen stdio://`
- 啟動後會先做 `initialize`、`initialized`、`account/read`
- 若 `thread_id` 可恢復，會先嘗試 `thread/resume`，失敗再回退到 `thread/start`
- 每次對話使用 `turn/start`
- 回合中補充文字使用 `turn/steer`，以 `expectedTurnId` 指定目前回合
- 預設使用 `danger-full-access` + `approval_policy=never`，不依賴 app-server 的互動式 approval request
- 取消時會等 `turn/started` 後送 `turn/interrupt`，避免 `turn/start` response 與 started notification 之間的 race
- active turn 尚未產生文字時會定期送 `STREAM_ACTIVITY_KEEPALIVE`
- 會依 `item/started` 的 `phase` 過濾 `commentary`，只把 `final_answer` 或 phase 未知的內容往上層送
- `refresh_session()` 會在既有 app-server 連線上建立新 thread

## `antigravity_acp_client.py`

- backend key 為 `antigravity_cli`。模型查詢、登入與對話共用通過 Google 簽章驗證的 `agy acp --process-per-session`。
- 內建 ACP 支援以同一 session 的追加 `session/prompt` 補充目前回合。等待相關請求結束後才關閉共用的輸出串流。
- 初始 UI 可查詢 model 和 effort、登入 Google AI Pro，以及安裝或更新 Antigravity CLI。更新從官方 Registry 取得 Windows CLI，驗證 SHA256 和 Google Authenticode 簽章後才啟用。平常啟動可離線找到已啟用或本機已安裝的 CLI。
- 直接繼承 `ACPStdioClient`，與 OpenCode／Grok 共用 process ownership、JSON-RPC、session、streaming、permissions 與取消。
- 共用 Antigravity CLI 的個人登入快取。初始 UI 的 OAuth 登入指定 `oauth-personal`，每次建立或恢復 session 都驗證 Google AI Pro tier。子程序會移除 Google API、Cloud 認證與路由覆寫設定。
- 模型與 effort 使用 session `configOptions`。Gemini variant model 會轉換為 family 加 effort。預設模式為 `default`，權限請求依 `auto_approve` 和 `auto_approve_scope` 處理。
- 預設工作目錄為 `agent_workspace/`；缺少的 `AGENTS.md`／`MEMORY.md` 由公開 template 補齊，既有 private 檔案維持原內容。Context 透過正式 ACP prompt 載入。
- MCP servers 隨 session setup 傳入；`governess_filesystem` MCP 預設 roots 為 workspace、目前使用者 home（`~`）與 app 目錄，其他既存 task directory 可透過 `filesystem_roots` 設定；拒絕整個 volume root。
- 使用 `final_segment`，工具活動與 thought 只送 keepalive；對話持續使用同一個 server，避免每輪重新啟動。

## `claude_code_client.py`

- 使用 Claude Code CLI print mode `claude -p --input-format stream-json --output-format stream-json --verbose --include-partial-messages`。首則訊息與執行中的補充訊息都經由 stdin 傳入，收到 `result` 後關閉 stdin 並讀完輸出。
- 依官方 streaming 文件解析 `stream_event.event.delta.type == "text_delta"`，並保留舊版 top-level `content_block_delta` 相容性
- 會帶入 `project_dir` 作為 subprocess `cwd`
- public config 的 `permission_mode` 為空，不附加 `--permission-mode`，沿用 CLI 行為；`tools=default`。class／factory 未給此參數時的 fallback 是 `bypassPermissions`，若明確設定則會傳給 CLI，兩者不可混為同一個預設
- 會從 stream event 記住 `session_id`，下一次 request 以 `--resume` 延續上下文
- 遇到 tool/system/retry 類事件時送出 `STREAM_ACTIVITY_KEEPALIVE`，避免上層誤判 first-token timeout
- `refresh_session()` 只會清除 `session_id`。Claude Code `-p` 模式目前沒有長連線 `session/new`，所以下一次 request 會建立新 CLI session
- `cancel()` 透過結束 subprocess 完成

## `acp_stdio_client.py`

- 共用 ACP JSON-RPC stdio client，供 `opencode_cli_client.py`、`grok_cli_client.py` 與 `antigravity_acp_client.py` 使用。
- 負責 subprocess lifecycle、request/response future、`initialize`、`session/new`、`session/resume`、`session/load`、`session/prompt`、`session/cancel`。
- `agent_message_chunk` 會送進 UI/TTS；`agent_thought_chunk`、`tool_call`、`tool_call_update` 只轉成 `STREAM_ACTIVITY_KEEPALIVE`。
- 不記錄 raw ACP payload、prompt body、assistant chunk、thought chunk、tool raw input/output，避免 private memory 或 tool output 進入 log。
- 支援 backend-specific post-initialize hook、`allow_once` / `allow_always` approval scope，以及保留最後一段 assistant message 的 `final_segment` stream mode。

## `opencode_cli_client.py`

- 使用 `opencode acp --cwd <agent_workspace>`，不使用 `opencode run`。
- ACP `initialize` 使用 `protocolVersion: 1`，並檢查 response protocol version。
- session restore 優先 `session/resume`，沒有 resume capability 才 fallback `session/load`，最後才 `session/new`。
- `model` / `mode` 預設空值，代表沿用 OpenCode default；只有明確設定時才用 `configOptions` prevalidate，再送 `session/set_config_option`。
- `permission_mode: "yolo"` 會透過 `OPENCODE_CONFIG_CONTENT` 注入 `permission: "allow"`，並自動選擇 ACP permission request 的 allow 類選項。
- `enable_web_search: true` 會對 subprocess 設定 `OPENCODE_ENABLE_EXA=1`，讓 OpenCode 的 `websearch` tool 透過 Exa AI hosted MCP service 查詢網路；如需完全離線可在 local config 關閉。
- `AGENTS.md` 由 OpenCode project rules 載入；client 會驗證 required context，缺少時拒絕啟動。`MEMORY.md` 透過 runtime `instructions` 以 absolute path 預載。
- fresh clone 缺少 private `agent_workspace/AGENTS.md` 或 `MEMORY.md` 時，會從 `agent_workspace_template/` 補齊缺漏檔案，但不覆寫既有 private 檔案。

## `grok_cli_client.py`

- 使用 `grok agent stdio` 與 ACP protocol version 1。
- executable 依序檢查 explicit config、`%USERPROFILE%\.grok\bin\grok.exe` 與 `PATH`。
- `initialize` 後明確呼叫 `authenticate`，自動選擇 `XAI_API_KEY` 或既有 `cached_token`。
- Grok 會忽略 Git ignored instruction files，因此啟動時把 private `AGENTS.md` / `MEMORY.md` 寫入 temporary agent profile，設定 `agents_md: false`，session setup 後立即刪除。
- 預設自動選擇 ACP `allow_once`，避免把一次工具操作升級成整個 session 的永久允許。
- tool call 期間只送 keepalive，turn 完成後才送最後一段 assistant message，避免中間操作旁白進入 UI / TTS。
- model 與 reasoning effort 使用 CLI flags；Grok ACP `session/new` 目前不提供 `configOptions`。
- 預設停用 Grok subagents；`enable_web_search` 可控制 web / X search tools。

## `model_catalog.py` / `process_owner.py`

- 查詢 CLI 回報的模型與推理能力，處理 grouped config options、actual option IDs、模型切換後能力更新與分頁。
- 查詢用空白暫存 context，不把家庭記憶拿去測試模型；只有完成查詢與準備才進入真實 session。
- 更新／查詢有取消與 timeout；Windows Job 及 process owner 只清理本次啟動的子程序，不結束其他 CLI／Edge session。
