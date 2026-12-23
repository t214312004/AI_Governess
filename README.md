# AI Governess — 愛管家

### 住在你家電腦裡的 AI 語音管家

Windows 版已附 JiaHong 為愛管家創作的 Sophia 角色素材，供本專案使用。請依 [Live2D 安裝步驟](live2d/README.md)自行取得官方 SDK，未安裝時沿用原動圖。

愛管家是一個可以**用說的**跟它互動的桌面 AI 助手。它不需要手機、不需要智慧音箱，只要家裡有一台 Windows 電腦、一組麥克風和喇叭，就能成為你的家庭好幫手。

> 💡 **跟 ChatGPT 打字聊天不一樣，愛管家能聽你說話、用語音回答你，還能主動提醒你該做的事。**

---

## ✨ 它能幫你做什麼？

🗣️ **用說的就好**
不用打字，不用看螢幕。像跟家人講話一樣，說「愛管家，明天早上七點提醒我」就行了。

🧒 **陪孩子互動**
幫孩子回答功課問題、一起講故事、聊天解悶。每個家庭可以建立自己的故事世界觀，讓 AI 記住角色和劇情。

⏰ **主動提醒與排程**
可以建立一次性、每日或每週提醒與摘要報告；程式開著且待機時會檢查到期排程，附近沒人時，提醒會留在畫面上。另可啟用只讀的定期巡檢；排程不需要開啟巡檢也能運作。

🧠 **記得你的家庭大小事**
家庭成員的稱呼、偏好、作息習慣、常用的規矩——全部寫在你自己電腦裡的記憶檔案中。換了電腦也能帶走，不怕雲端服務關閉。

🧾 **把重點留在白板上**
有些內容用念的不夠清楚：清單、表格、讀書重點、食譜步驟、今天行程。愛管家可以把整理好的文字或圖片放到畫面左側的白板，也能直接執行本機 HTML 小遊戲與互動教材。你可以留在全螢幕畫面裡一邊操作、一邊用語音請愛管家修改；她說話時遊戲音量會自動降低。

🔧 **不只聊天，還能動手做事**
這是愛管家最特別的地方。背後的 AI 不是只會回答問題——它能**真正操作你的電腦**：讀檔案、查資料、執行腳本、整理筆記。這就像請了一個數位管家，不只會說話，還會動手幫你處理事情。

🔒 **你的隱私，你自己掌握**
家庭記憶、語音封存、排程資料、白板內容、設定檔與 logs 都保存在自己的電腦並排除於 Git；但選用 cloud-backed LLM、Groq STT、Edge TTS 或 web search 時，完成請求所需的文字、音訊或查詢仍會送到對應服務。

---

## 📸 畫面預覽

![Sophia 愛管家主畫面](docs/images/ui-screenshot.png)

---

## 🤔 跟 Siri、Google 助理有什麼不同？

| | Siri / Google 助理 | 愛管家 |
|---|---|---|
| **住在哪裡** | 雲端伺服器 | 你家的 Windows 電腦 |
| **AI 等級** | 功能受限的語音指令 | 最新 LLM（跟 ChatGPT 同等級） |
| **能做什麼** | 回答問題、設鬧鐘 | 回答問題、讀寫檔案、執行程式、排程任務、互動白板 |
| **記憶** | 存在別人的伺服器 | 存在你自己的電腦，隨時可帶走 |
| **隱私** | 由服務商管理 | runtime state 留在本機；依所選 backend 傳送必要資料 |
| **費用** | 綁定特定裝置 / 服務 | 免費、開源，你可以自己改 |
| **語言** | 多語但中文體驗一般 | 繁體中文優先設計 |

> 🔑 **關鍵差異：** 傳統語音助理只能執行預設好的指令（「明天天氣如何」）。愛管家背後的 AI 可以像真人助手一樣**理解你的需求並自己想辦法完成**，包括讀檔案、寫筆記、跑指令——這就是 LLM CLI Agent 的威力。

---

## 🧩 它怎麼運作的？

簡單來說：

> **你說話 → 電腦聽到 → 轉成文字 → AI 思考並回覆 → 念給你聽**

背後的技術流程：

```text
麥克風收音
  → 偵測是不是有人在說話（VAD）
  → 聽到喚醒詞「愛管家」
  → 語音轉文字（Whisper）
  → AI 大腦思考回覆（LLM）
  → 文字轉語音（TTS）
  → 喇叭播放
```

目前所有互動來源都由 v2.5 pipeline 統一協調 turn identity、搶佔、取消與延遲量測；它是唯一 runtime，不需要額外的啟用旗標。串流 TTS、自適應切句、parallel speaker 等效能選項仍可分別調整。

AI 大腦可以選擇不同的後端：Antigravity CLI（public default）、Grok Build、OpenCode CLI、OpenAI 的 Codex CLI，或 Anthropic 的 Claude Code。

在初始 UI 的「AI 服務」查詢模型後，支援的模型會顯示「啟用 Fast 模式」，預設關閉。Codex CLI 與 Claude Code 使用供應商的快速模式，實際可用性依帳號而定，可能增加用量或費用。OpenCode CLI 只在模型提供 `fast` variant 時顯示開關，開啟後會套用該 variant。

除了即時語音對話，獨立的 `SchedulePoller` 會在待機時檢查到期排程，public default 每秒檢查一次。排程可以只是單純提醒，也可以請 AI 到時間整理一份報告，等合適的家人回來時再顯示或朗讀。`heartbeat` 是另外的只讀巡檢功能，public default 關閉；它不負責喚醒已關閉的程式。白板則讓 AI 把較適合閱讀的內容留在畫面上。

---

## 🚀 安裝

需求：

- Windows 10 / 11
- Microsoft Edge（HTML 互動白板使用；Windows 一般會預先安裝）
- Python 3.11+ 建議
- Git
- Antigravity CLI（`agy`），預設 LLM backend `antigravity_cli` 會用到
- Node.js 18+ / npm，若使用需要透過 npm 安裝的 CLI backend 才會用到
- microphone / speaker
- 若改用其他 CLI backend，需自行安裝並登入對應工具，例如 `grok`、`opencode`、`codex` 或 `claude`

建立 Python virtual environment：

```powershell
cd ai_voice_assistant
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

若你有 NVIDIA GPU 並想使用 CUDA 加速 Whisper，可改裝 CUDA 版本：

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements-cuda.txt
```

CPU-only 使用者只需安裝 `requirements.txt`，不需要額外的 CUDA 套件。

下載 wake-word model：

```powershell
cd ..
powershell -ExecutionPolicy Bypass -File .\scripts\download_models.ps1
```

建立自己的 local config：

```powershell
copy ai_voice_assistant\config.example.json ai_voice_assistant\config.local.json
```

## 建議的語音設定

日常使用建議優先選：

- 語音辨識 STT：`groq`。它使用 Groq 的 Whisper transcription endpoint，速度快，不需要本機 GPU；但語音會送到 Groq API。若你要完全離線或不想把語音送出本機，才改用 local `faster-whisper`。
- 文字轉語音 TTS：`edge`（`edge-tts`）。這是目前最適合日常使用的預設選項，速度和穩定性都比 experimental local TTS 更適合家庭互動；合成文字會傳送至 Microsoft 的線上語音服務。若需要離線 TTS，請使用 experimental `bluemagpie`。

Groq API key 申請與設定：

1. 到 [Groq Console](https://console.groq.com/) 建立或登入帳號。
2. 打開 [API Keys](https://console.groq.com/keys)，按 `Create API Key` 建立 key。Groq 文件也建議把 key 放在環境變數，避免不小心寫進 codebase。
3. 在 Windows PowerShell 設定使用者環境變數：

```powershell
[Environment]::SetEnvironmentVariable("GROQ_API_KEY", "gsk_your_key_here", "User")
```

4. 關掉 PowerShell 視窗再重新開啟，確認目前 session 讀得到：

```powershell
$env:GROQ_API_KEY
```

5. 編輯 `ai_voice_assistant/config.local.json`，把 STT 切到 `groq`，TTS 保持 `edge`：

```json
{
  "whisper": {
    "backend": "groq",
    "groq": {
      "api_key": "",
      "api_key_env": "GROQ_API_KEY",
      "model": "whisper-large-v3"
    }
  },
  "tts": {
    "backend": "edge",
    "voice": "zh-TW-HsiaoChenNeural",
    "rate": "+0%",
    "volume": "+0%"
  }
}
```

`whisper.groq.api_key` 建議保持空字串，讓程式從 `GROQ_API_KEY` 環境變數讀 key。真的需要只針對這個專案設定時，也可以把 key 放在 `config.local.json` 的 `whisper.groq.api_key`；但不要放進 `config.default.json`、`config.example.json`、README 或任何會提交到 Git 的檔案。

目前預設模型是 `whisper-large-v3`，Groq 官方文件把它定位為高準確度、多語言的 speech-to-text model；若未來更重視成本或速度，可以再評估 `whisper-large-v3-turbo`。本專案目前的 public config 先保守使用 `whisper-large-v3`。

## Antigravity CLI 安裝與登入

預設後端 `antigravity_cli` 透過 `agy acp --process-per-session` 啟動 Google Antigravity CLI 的 ACP stdio server。愛管家會先尋找已啟用的受控 CLI，再查找 PATH 及 Google 的 Windows 預設安裝位置。執行檔須通過 Google Authenticode 簽章驗證。 [Google Antigravity ACP 文件](https://antigravity.google/docs/ide/extensions/acp/)

1. 執行 `.\start.bat` 或 `.\debug.bat`，在「AI 服務」選擇 Antigravity CLI。
2. 已安裝 `agy` 可直接按「查詢模型（不更新）」。需要安裝或更新時，按「安裝／更新 Antigravity CLI 並查詢模型」。
3. 若尚未在 Antigravity CLI 登入，按「登入 Google AI Pro 並查詢模型」，選擇具有 Google AI Pro 訂閱的個人帳號。
4. 從查詢結果選擇 Gemini model 和 effort，繼續啟動。

也可以從 PowerShell 安裝或更新：

```powershell
cd ai_voice_assistant
.\venv\Scripts\python.exe -B -m llm.antigravity_runtime install
.\venv\Scripts\python.exe -B -m llm.antigravity_runtime update
```

這兩個命令都從官方 ACP Registry 取得 Windows CLI，驗證 SHA256 與 Google 簽章後啟用。已驗證的版本可重複使用。受控 CLI 位於 `%LOCALAPPDATA%\AI_Governess\runtimes\antigravity-cli\`，更新失敗時仍可使用先前啟用的版本。 [ACP Registry 發行設定](https://github.com/agentclientprotocol/registry/blob/main/antigravity-acp/agent.json)

LLM 僅接受 `oauth-personal` 與已驗證的 Google AI Pro tier。子程序會移除 Google API keys、Google Cloud credentials 及 auth-routing overrides；驗證失敗時不送模型請求。Gemini 語音 STT／TTS 的 API Key 設定與這條 LLM 訂閱路徑分開。

預設使用 `mode: "default"`。工具權限請求依 `auto_approve` 及 `auto_approve_scope` 處理。每次建立或恢復 session 都會套用 model、effort 和 mode。同一連線可處理多輪對話。

預設工作目錄為 `ai_voice_assistant/agent_workspace/`；需要調整時請覆寫 `config.local.json` 的 `llm.antigravity_cli.project_dir`。既有 private `AGENTS.md`／`MEMORY.md` 不會被 template 覆寫。Native file tools 的 workspace boundary 由官方 server 決定；正式 `governess_filesystem` MCP 預設提供 workspace、目前 Windows 使用者的 home 與 app 目錄存取。位於 home 的 Desktop／Downloads 可直接使用，其他位置或轉址目錄可加入 `llm.antigravity_cli.filesystem_roots`；必須指定既存 task directory，不能授權整個 volume root。

## Codex CLI backend

`codex_cli` 使用 `codex app-server --listen stdio://` 維持長連線 thread，支援 streaming、session refresh 與 `turn/interrupt`。初始設定向 app-server 查詢模型與支援的 reasoning effort，CLI 更新另列為選用操作；若安裝來源不支援內建更新，請依官方指南更新後再查詢。

對話輸入框收到的補充文字會優先送進正在執行的回合。此功能透過 Codex app-server、Claude Code stream-json、Grok Build ACP、支援 steering 的 OpenCode，以及 Antigravity CLI 的內建 ACP 運作。後端缺少支援或拒收時，訊息會留在待送清單，等到可以開新回合再送出。

public default 使用 `sandbox: "danger-full-access"` 與 `approval_policy: "never"`。這等同本機 full-trust / YOLO 模式：Codex 不會等待互動式 approval，並可在作業系統帳號權限範圍內執行工具。請只在你信任的電腦、workspace 與語音輸入環境使用。

## OpenCode CLI backend

本專案也支援 `opencode_cli`。它使用 `opencode acp --cwd <agent_workspace>` 的長連線 ACP 模式，不使用單次 `opencode run`，因此可以串流回覆、保留連續對話、支援 cancel 與 tool call keepalive。

在 `config.local.json` 切換：

```json
{
  "llm": {
    "active_backend": "opencode_cli",
    "opencode_cli": {
      "project_dir": "./agent_workspace",
      "model": "",
      "mode": "",
      "permission_mode": "yolo",
      "auto_approve": true,
      "enable_web_search": true
    }
  }
}
```

`model` 與 `mode` 預設空字串，代表沿用 OpenCode 自己的 default。只有明確填入非空值時，程式才會透過 ACP `session/set_config_option` 設定，並先驗證 OpenCode 回傳的 `configOptions`。

`permission_mode: "yolo"` 會用 `OPENCODE_CONFIG_CONTENT` 對 OpenCode subprocess 注入 `permission: "allow"`，並自動回覆 ACP permission request。這是本機 full-trust 模式，不是 sandbox；請只在你信任的電腦與 workspace 使用。

`enable_web_search: true` 會對 OpenCode subprocess 設定 `OPENCODE_ENABLE_EXA=1`，讓 OpenCode 的 `websearch` tool 透過 Exa AI hosted MCP service 查詢網路。這不需要 Exa API key，但代表查詢內容會送到外部服務；如需完全離線或避免外部搜尋，請在 `config.local.json` 改成 `false`。

## 資料傳送與本機 logs

- `local` Whisper、BlueMagpie TTS、排程、白板及 private memory 可在本機處理；它們的 runtime files 會被 Git 排除。
- `groq` STT 會把錄音傳至 Groq；`edge` TTS 會把待合成文字傳至 Microsoft。
- Antigravity、Grok、OpenCode、Codex 與 Claude Code 是本機啟動的 CLI，但模型服務通常在雲端，prompt、private context 與工具結果可能由其供應商處理。實際 retention 依各 CLI／服務帳號政策為準。
- OpenCode Exa、Grok web/X search 或其他網路工具會把搜尋字詞及必要 context 傳至外部服務。
- `logs/llm_io-YYYY-MM-DD.log` 預設以 plaintext 保存完整 LLM input/output，保留 5 天；一般 debug log 位於 `logs/ai_voice_assistant-YYYY-MM-DD.log`。不要分享或提交這些檔案。

## Grok Build backend

`grok_cli` 使用 Grok Build 的 `grok agent stdio` ACP v1 長連線，支援連續 session、cancel、tool permission、web search 與 X search。請先依 [xAI Grok Build 文件](https://docs.x.ai/build/overview) 安裝，然後執行：

```powershell
grok login
grok models
```

若剛安裝後目前的 PowerShell 還找不到 `grok`，程式也會檢查 `%USERPROFILE%\.grok\bin\grok.exe`。

在 `config.local.json` 切換：

```json
{
  "llm": {
    "active_backend": "grok_cli",
    "grok_cli": {
      "project_dir": "./agent_workspace",
      "model": "",
      "reasoning_effort": "",
      "auto_approve": true,
      "auto_approve_scope": "once",
      "enable_web_search": true,
      "enable_subagents": false
    }
  }
}
```

Grok Build 會略過被 Git ignore 的 instruction files，因此 client 會在啟動時把 private `agent_workspace/AGENTS.md` 與 `MEMORY.md` 組成 temporary agent profile，完成 ACP session setup 後立即刪除。Grok 自己仍會把 session 保存在 `%USERPROFILE%\.grok\sessions`，內容也會送到 xAI model；請把這視為使用 cloud LLM backend 的資料邊界。

Grok 在 tool call 前可能先輸出操作旁白。為避免 UI / TTS 念出「我現在要搜尋」等中間過程，`grok_cli` 會保留 keepalive，但只把 turn 結束時最後一段 assistant message 交給上層。

第一次啟動時，程式會自動建立下列 private folders：

- `ai_voice_assistant/agent_workspace/`
- `ai_voice_assistant/voice_profiles/`
- `ai_voice_assistant/whisper_audio_archive/`

如果 `agent_workspace/` 裡缺少初始檔案，程式會從 `agent_workspace_template/` 複製一份乾淨模板。

## 啟動

一般啟動：

```powershell
.\start.bat
```

Debug 啟動：

```powershell
.\debug.bat
```

兩個入口都先開啟非全螢幕的初始設定視窗。預設值來自 `config.default.json` 與本機 `config.local.json` 合併後的設定；選好 backend、CLI 查詢的 model／effort、輸入與輸出方式及白板額度後，按「啟動」才進入全螢幕。主畫面不提供設定切換或退出按鈕，只有 **Alt+F4** 可以離開；F11、Esc 與原有 Windows 快捷鍵防護持續生效。

語音輸入與語音輸出可分別靜音。播放中仍可打字並送出，訊息會依序排隊，也可按「打斷並送出」。固定文字模式的麥克風或播音圖示維持停用。排程管理沿用原有功能。

初始設定依序為「AI 服務」、「聲音與裝置」、「互動與使用限制」、「進階選項」、「確認與啟動」。模型／推理強度向已安裝的 CLI 查詢；可先保存其他設定，稍後再登入、查詢與啟動。裝置、STT／TTS、金鑰、喚醒詞／聲紋都有操作入口，細節見 [初始設定指南](docs/startup_setup_guide.md)。正式畫面要更換設定時，請用 Alt+F4 關閉後重新啟動。

主畫面左側是 Sophia 角色舞台，右側是可捲動的對話與多行輸入框。**Enter 換行，Ctrl+Enter 或送出圖示送出**；待送訊息最多 10 則，每則最多 8,000 字，可逐則取消。輸入與輸出分別設定：即使選擇固定文字輸入，只要語音輸出開啟且未靜音，打字的回覆也會朗讀。麥克風圖示控制收音靜音；播放期間點它會打斷並收音。播音靜音停止音訊，文字回覆仍會繼續。右側「對話」標題旁的行事曆圖示開啟排程管理。

## HTML 互動白板

公開版附有一款不需下載素材的 HTML 互動示範。Fresh clone 第一次啟動後，可以直接對愛管家說：

> 在白板打開 HTML 互動示範。

請愛管家製作新遊戲時，成品會採用單一、自包含 `index.html`，並以 responsive layout、
Pointer Events 與畫面觸控控制同時支援桌面白板及手機常見瀏覽器。

示範支援 Canvas 動畫、方向鍵、WASD、畫面按鈕、Web Audio 與最高紀錄保存。你也可以請愛管家在 `agent_workspace/apps/<app_name>/` 建立自己的遊戲，完成後直接放到白板試玩；後續用語音要求修改時，她會更新原始檔並重新載入目前白板。

HTML app 在本機 Edge renderer 內執行，只能取得自己 app 資料夾裡的資源，預設禁止外部網路存取。愛管家說話時，遊戲音量會自動降低，說完後恢復；白板頂端提供重新載入、音效開關、隱藏與關閉圖示。隱藏後從舞台左下角恢復，也可直接請 Sophia 隱藏／恢復；隱藏保留內容，關閉才清除，兩者與 tool 共用狀態並跨重啟保存。

HTML 每日額度預設 30 分鐘，可在初始設定修改；只有白板內容實際可見時才計時，隱藏、關閉、鎖定桌面與系統睡眠時不扣額度。紀錄保存於 Git ignored 的 `whiteboard_state/html-usage.json`，重新啟動不會重置；額度用完後仍可顯示 Markdown 與圖片。工具端也會檢查額度。

Sophia 查詢白板 `status` 時，即使目前沒有內容，也能取得 `html_quota` 的每日額度、已用／剩餘秒數與可用原因。HTML 開啟／恢復被拒絕時，工具會說明是時間用完、每日額度設為 0 或紀錄讀寫失敗。

完整操作方式、支援 API、CLI、安全邊界、設定與疑難排解請參閱 [HTML 互動白板指南](docs/html_whiteboard.md)。

## 設定檔

設定採 layered config：

- `ai_voice_assistant/config.default.json`：public 預設值，會提交到 Git。
- `ai_voice_assistant/config.example.json`：給新使用者參考與複製。
- `ai_voice_assistant/config.local.json`：每台機器自己的設定，不會提交到 Git。

建議新使用者只改 `config.local.json`。

常見設定：

- `llm.active_backend`：預設 `antigravity_cli`；也可改成 `grok_cli`、`opencode_cli`、`codex_cli` 或 `claude_code`
- `whisper.backend`：建議日常使用 `groq`；若要完全離線則使用 `local`
- `whisper.groq.api_key_env`：預設 `GROQ_API_KEY`，用來讀取 Groq API key
- `whisper.model_size`：Whisper model size
- `whisper.device`：`cpu` 或 `cuda`
- `tts.backend`：建議日常使用 `edge`
- `tts.voice`：Edge TTS voice
- `pipeline_v2_5.*`：v2.5 pipeline 的效能與佇列調校；pipeline 本身固定使用，不另設 `enabled` 旗標
- `speaker_recognition.enabled`：是否啟用說話者辨識
- `whisper_audio_archive.enabled`：是否保存送進 Whisper 的語音
- `interaction.voice_input` / `voice_output`：本次啟動的語音輸入／輸出，兩者獨立；固定文字輸出不啟動播音
- `heartbeat.enabled`：是否啟用只讀待機巡檢，public default 為 `false`；與排程開關獨立
- `schedule.enabled`：是否啟用本機排程管理
- `whiteboard.enabled`：是否啟用畫面白板
- `whiteboard.max_html_bytes`：HTML 入口檔案大小上限，預設 5 MiB
- `whiteboard.html_daily_minutes`：HTML 每日額度，預設 30，初始設定接受 0–1440；0 代表當日不開放 HTML
- `whiteboard.html_audio_duck_volume`：愛管家說話時 HTML app 的音量比例，範圍 `0.0`–`1.0`，預設 `0.2`

## 建立自己的記憶

每個使用者都應該擁有自己的 private memory，而不是使用別人的。

第一次啟動後，可以編輯：

- `ai_voice_assistant/agent_workspace/MEMORY.md`
- `ai_voice_assistant/agent_workspace/AGENTS.md`
- `ai_voice_assistant/agent_workspace/ARCHIVE.md`
- `ai_voice_assistant/agent_workspace/GAMES.md`
- `ai_voice_assistant/agent_workspace/STORIES.md`
- `ai_voice_assistant/agent_workspace/TOOLS.md`

這些檔案已被 `.gitignore` 排除。你可以在裡面寫自己的家庭規則、稱呼、偏好、故事設定與本機工具說明。

`AGENTS.md` 管理 Sophia 的行為與 UI 認知，`TOOLS.md` 管理操作契約；`MEMORY.md` 保存家庭事實。Bootstrap 只從 `agent_workspace_template/` 補上缺少的檔案，更新公開 template 不會自動覆寫既有 private 提示詞。維護時需將相關規則同步到本機，保留家庭資料。

## 說話者辨識

如果你想讓系統知道「可能是誰在說話」，可以在 `voice_profiles/` 建立資料夾：

```text
ai_voice_assistant/voice_profiles/PersonA/sample_01.wav
ai_voice_assistant/voice_profiles/PersonB/sample_01.wav
```

`voice_profiles/` 是 private data，不會提交到 GitHub。

---

## 技術架構

以下內容主要面向開發者與 AI agent。

### Pipeline

```text
sounddevice 錄音
  -> silero-vad 判斷語音起訖
  -> sherpa-onnx 偵測喚醒詞
  -> local faster-whisper 或 Groq Whisper 轉文字
  -> LLM backend 串流回覆
  -> Edge TTS 或選用 BlueMagpie 合成語音
  -> sounddevice 播放
```

GUI 使用 `customtkinter`，正式入口為 `main.py` → `ui/startup_window.py` → `ui/session_window.py`。`ui/main_window.py` 提供共用 callbacks、白板與排程管理；正式畫面版面位於 `ui/session_layout.py`。角色狀態動畫的 runtime layered assets 放在 `ai_voice_assistant/assets/states/layers/`。

主要程式位於 `ai_voice_assistant/`。

### Schedule 與白板

Schedule 是本機狀態，不依賴外部行事曆服務。`ScheduleManager` 負責 `ai_voice_assistant/schedule_state/` 裡的 schedules、runs、drafts 與 pending reports；`SchedulePoller` 與 heartbeat 獨立，只有程式開著且 `IDLE_LISTEN` 待機時才執行到期任務。LLM 不直接改 JSON，而是透過 `ai_voice_assistant/agent_workspace/tools/schedule_tool.py` 建立、確認、編輯、停用或刪除排程，payload 放在 `agent_workspace/tool_payloads/schedule/`。

目前支援一次、每日與每週提醒／LLM 摘要，未開放 interval 或到期操作網站、系統、相機、帳號等外部工具。報告正文注入與 delivered 標記由 app 管理；工具只列出待領報告資訊。操作與 payload 見 [排程指南](docs/schedule.md)。

白板由 `WhiteboardManager` 管理，durable state 和 materialized assets 放在 `ai_voice_assistant/whiteboard_state/`。LLM 透過 `ai_voice_assistant/agent_workspace/tools/whiteboard_tool.py` 顯示 Markdown、單張圖片或 `agent_workspace/apps/` 內的互動 HTML，並可查詢、重新載入或關閉。Markdown 與圖片是 display-only；HTML mode 以受限的本機 HTTP server 和嵌入式 Edge app window 支援 Canvas、JavaScript、輸入事件、Web Audio 與 `localStorage`。

### Public Source vs Private Data

這個 repo 採用「source code 可開源、private runtime state 留在本機」的設計。

會提交到 GitHub 的內容：

- source code：`core/`、`llm/`、`tts/`、`ui/`、`utils/`
- tests：`tests/`
- public config：`config.default.json`、`config.example.json`
- private memory template：`agent_workspace_template/`
- public HTML whiteboard demo：`agent_workspace_template/apps/html_whiteboard_demo/`
- 文件、授權、啟動腳本

不會提交到 GitHub 的內容：

- `ai_voice_assistant/config.local.json`
- `ai_voice_assistant/agent_workspace/`
- `ai_voice_assistant/schedule_state/`
- `ai_voice_assistant/whiteboard_state/`
- `ai_voice_assistant/voice_profiles/`
- `ai_voice_assistant/whisper_audio_archive/`
- `ai_voice_assistant/logs/`
- downloaded models under `ai_voice_assistant/models/`
- local `venv/`

這樣你可以保留自己的家庭記憶、排程、白板內容、聲音樣本、錄音、LLM 設定與 logs，同時仍然能跟別人共享 bugfix 和功能改進。

### 開發與測試

安裝開發 dependencies：

```powershell
cd ai_voice_assistant
.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

執行測試：

```powershell
.\venv\Scripts\python.exe -m pytest -q
```

開源前檢查 private paths：

```powershell
cd ..
powershell -ExecutionPolicy Bypass -File .\scripts\pre_git_audit.ps1
```

### GitHub 發布前流程

本專案已使用 Git；提交前先檢查變更、stage，再執行 audit：

```powershell
git diff --check
git add .
powershell -ExecutionPolicy Bypass -File .\scripts\pre_git_audit.ps1
git status --short
# 確认 audit 顯示 [OK] 後再 commit
git commit -m "Describe the public source change"
```

請確認 `git status --short` 裡沒有：

- `config.local.json`
- `logs/`
- `whisper_audio_archive/`
- `voice_profiles/`
- `agent_workspace/*.md`
- `models/` 內下載的模型
- `venv/`
- `.venv-bluemagpie/`
- `tts_eval_outputs/`

## BlueMagpie TTS（選用）

預設 TTS backend 仍是 `edge-tts`。BlueMagpie TTS 已整合為可選的 experimental local backend，但需要另外建立 `ai_voice_assistant/.venv-bluemagpie`，並自行準備或下載模型與 voice conditioning assets。

目前 BlueMagpie local TTS 生成速度明顯慢於 `edge-tts`，不適合作為公開專案的預設或日常主力 TTS。建議只把它當作 offline/local fallback：例如網路 TTS 不可用、需要測試本機模型、或可以接受較長延遲時使用。

公開 repo 不包含 speaker centroid `.pt`、prompt WAV、reference WAV 或真實語音樣本。啟用 BlueMagpie、製作自己的 `.pt`、準備語音提示 prompt WAV 的步驟請看：

- `docs/bluemagpie_tts_setup.md`

## 安全提醒

這個專案可能會使用 microphone、speaker、keyboard/mouse activity、LLM CLI 和本機工具。若你把 LLM backend 設成高權限模式，例如 OpenCode `permission_mode: "yolo"`、`danger-full-access`、`approval_policy=never`、`--yolo` 或 `bypassPermissions`，請確認 workspace 內沒有你不希望 LLM 工具讀取或修改的檔案。

public default config 會盡量避免提交本機 private 資料；你可以在自己的 `config.local.json` 裡調整 backend 權限、網路搜尋與本機工具行為。

## 授權

Source code 使用 MIT License。模型、語音、圖片與 generated assets 可能有不同授權或來源限制，請參考：

- `LICENSE`
- `ASSET_LICENSE.md`
- `THIRD_PARTY_NOTICES.md`
- `SECURITY.md`

操作指南、模組文件與歷史 audit 的入口見 [文件索引](docs/README.md)。歷史 audit 的測試數字與實機狀態只代表記錄當時。

---

> AI Governess 的核心理念是：**AI 助手可以開源，但你的家庭記憶、聲音與日常資料應該留在你自己的電腦裡。**
