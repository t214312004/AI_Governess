# HTML 互動白板

HTML 互動白板讓愛管家直接在全螢幕角色舞台內開啟本機網頁 app。它適合小遊戲、
互動教材、模擬器與不需要網路的視覺工具；使用者可以繼續和愛管家說話，不必退出
全螢幕或切換到外部瀏覽器。

## 白板顯示與每日額度

HTML 與內建音樂小天地各有每日額度，預設各為 30 分鐘。兩者使用相同的白板倒數與進度條，並各自保存用量。詳見[音樂小天地](music.md)。

白板可關閉或隱藏；隱藏後按舞台左下角的白板圖示恢復。HTML 隱藏時 renderer 會卸載，
重新顯示會載入原頁面；`localStorage` 保留，未保存的頁面記憶體狀態不保留。

關閉主程式時會保留當前白板及隱藏狀態；重開後依保存狀態恢復。只有明確關閉白板才會清除
active state。HTML 恢復時仍受當日剩餘額度限制；遊戲進度須由頁面使用 `localStorage` 保存。

每日 HTML 額度預設 30 分鐘，可在初始設定視窗修改。倒數只在 HTML 實際顯示時進行；
隱藏、關閉、鎖定桌面與系統睡眠不計時。額度用完後會關閉 HTML，當天仍可顯示
Markdown 與圖片。用量保存於 private `whiteboard_state/html-usage.json`，重新啟動不重置，
Taipei 每日 00:00 換日。manager 與 CLI 白板工具也會檢查同一份額度。

Sophia 也可透過 tool `hide` 暫時露出角色、`restore` 恢復；操作與 UI 按鈕共用持久化
狀態，不會在下一次輪詢時意外展開。隱藏保留原本 content id 與內容，`close` 則清除。
HTML 額度為 0 或讀寫紀錄失敗時不開放 HTML，仍可使用 Markdown／圖片。

## 系統需求

- Windows 10 或 Windows 11
- Microsoft Edge（Windows 一般會預先安裝）
- 已依主 README 完成 AI Governess 安裝
- `whiteboard.enabled` 保持為 `true`

這項功能使用 Windows 內建的視窗 API，將 Microsoft Edge app-mode 視窗裁切並固定在白板區。
Edge 保留自己的視窗啟用狀態，讓 Windows 輸入法在左右切換後能繼續組字。
程式啟動時若找不到 `msedge.exe`，白板會顯示錯誤訊息。

## 立即試用公開示範

Fresh clone 第一次啟動時，`agent_workspace_template/apps/` 會複製到本機 private
`agent_workspace/apps/`。公開版包含：

```text
ai_voice_assistant/agent_workspace/apps/html_whiteboard_demo/index.html
```

對愛管家說：

> 在白板打開 HTML 互動示範。

示範 app 可用方向鍵、WASD 或畫面按鈕移動圓球並收集星星，涵蓋 Canvas、動畫、
鍵盤、pointer/touch、Web Audio 與 `localStorage`。最高紀錄在關閉或重新開啟後仍會
保留。

## 與愛管家一起製作 app

可以直接提出完整需求，例如：

> 請在 `apps/math_game/` 做一個心算遊戲，完成後在白板打開讓我玩。

愛管家應將檔案放在自己的 app 資料夾，並使用 HTML whiteboard 開啟：

```text
agent_workspace/
  apps/
    math_game/
      index.html
```

新遊戲的正式成品應是單一、自包含的 `index.html`。CSS 與 JavaScript 直接內嵌，必要的
小型圖片與音效使用 inline SVG、data URL 或程式產生；不要依賴 CDN、remote API、外部
套件、build step、ES module import 或本機絕對路徑。這能讓同一份檔案直接在愛管家白板
與一般手機瀏覽器上使用。

### 桌面與手機相容標準

- 加入 `<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">`。
- 使用 responsive CSS 或依容器尺寸縮放 Canvas；監聽 resize／orientation change，避免固定
  1920×1080 排版。
- 使用 Pointer Events，並提供畫面上的觸控控制。鍵盤快捷鍵可以保留，但不能是唯一操作方式。
- 主要按鈕與控制區至少約 44 CSS px，使用 `env(safe-area-inset-*)` 避開瀏海與手機手勢區。
- 不依賴 hover、fullscreen、Edge 專屬 API 或桌面滑鼠；直向與橫向都要保持文字可讀、內容
  不溢出且能完成全部玩法。
- Web Audio 必須在第一次 click／pointer／touch 後才啟動；紀錄與設定只存 `localStorage`。
- 完成前至少以一般桌面尺寸與窄版手機尺寸檢查，並實際走完 touch-only 操作流程。

遊玩後可以繼續用語音要求修改：

> 題目速度慢一點，答對時多一個動畫。

愛管家修改完原始檔後會重新載入目前白板。重新載入會重開本局；使用
`localStorage` 保存的資料則會保留。白板頂端也有「重新載入」、「音效開啟／關閉」、
「隱藏」與「關閉」圖示。

## 支援能力

| 能力 | 支援狀態 |
|---|---|
| HTML、CSS、DOM | 支援 |
| JavaScript、ES modules | renderer 支援；跨平台單檔遊戲應使用 inline classic script |
| Canvas 2D、WebGL | 由安裝的 Edge 與顯示卡能力決定 |
| `requestAnimationFrame`、timer | 支援 |
| 鍵盤、滑鼠、pointer、touch | 由內嵌 Edge 原生處理，支援方向鍵、空白、WASD 與 Windows 輸入法 |
| Web Audio、`audio`、`video` | 支援本機素材；首次播放仍需使用者輸入事件 |
| `localStorage` | 支援並保存在本機 `whiteboard_state/html_profile/` |
| 相對路徑素材 | renderer 支援；跨平台單檔遊戲應將小型素材內嵌 |
| 外部網站、CDN、remote API | 不支援；HTML app 的網路存取預設封鎖 |
| Python／主程式 bridge | 不提供任意 Python API；僅提供受限單向 `window.aiGoverness.sendMessage()`，將文字或資訊送入右側對話交由愛管家審核處理 |

入口檔案必須是 UTF-8 `.html` 或 `.htm`，大小上限預設為 5 MiB。CSS、JavaScript、
圖片、音效等資源必須放在入口檔案所在資料夾或子資料夾。

## 說話時自動降低遊戲音量

HTML 白板會在每份頁面最早期注入本機 audio bridge。當愛管家進入 `SPEAKING`
狀態時，Web Audio 與 HTML media 音量會平滑降至設定值，說話結束後恢復。鍵盤焦點依使用者點選的區域切換。

預設音量是 20%：

```json
{
  "whiteboard": {
    "html_audio_duck_volume": 0.2
  }
}
```

在 `config.local.json` 將值設為 `0.0` 可在愛管家說話時完全靜音，設為 `1.0` 則不
降低。有效範圍為 `0.0` 到 `1.0`。白板頂端的音效按鈕是使用者手動靜音，優先於
自動音量降低。

## Whiteboard CLI

通常由愛管家自行呼叫；開發或除錯時可從 `ai_voice_assistant/agent_workspace/` 執行。

先建立 payload：

```json
{
  "title": "HTML 白板示範",
  "html_path": "apps/html_whiteboard_demo/index.html"
}
```

將它存成 `tool_payloads/whiteboard/open_demo.json`，然後執行：

```powershell
..\venv\Scripts\python.exe tools\whiteboard_tool.py show-html --payload tool_payloads/whiteboard/open_demo.json
..\venv\Scripts\python.exe tools\whiteboard_tool.py status
..\venv\Scripts\python.exe tools\whiteboard_tool.py reload --content-id <content_id>
..\venv\Scripts\python.exe tools\whiteboard_tool.py hide --content-id <content_id>
..\venv\Scripts\python.exe tools\whiteboard_tool.py restore --content-id <content_id>
..\venv\Scripts\python.exe tools\whiteboard_tool.py get-content --content-id <content_id>
..\venv\Scripts\python.exe tools\whiteboard_tool.py close --content-id <content_id>
```

`content_id` 可避免延遲的 reload、hide、restore 或 close 誤操作較新的白板。
`reload` 只支援 HTML 且保留隱藏狀態；Markdown／圖片修改後要重新 `show-*`。

`status` 即使沒有 active content，也提供 `html_quota` 與 `music_quota`。下例節錄 HTML 剩下五分鐘時的回傳內容。

```json
{
  "status": "empty",
  "active": false,
  "html_quota": {
    "status": "available",
    "daily_limit_seconds": 1800,
    "used_seconds": 1500,
    "remaining_seconds": 300,
    "available": true,
    "timezone": "Asia/Taipei",
    "message_for_user": "今日 HTML 尚有可用額度。"
  }
}
```

有 active content 時另回傳 `content_id`、`content_type`、`title` 與 `hidden`。
`html_quota.status` 為 `available`、`exhausted`、`disabled`（每日額度 0）或 `error`。
讀寫失敗時 `used_seconds`／`remaining_seconds` 為 null，不能解讀成 0 秒。
`show-html`／HTML `restore` 因額度被拒絕時，回傳 `blocked`、同一份 `html_quota`、
`block_reason`（`html_quota_exhausted`／`html_quota_disabled`／`html_quota_error`）及
可對使用者說明的 `message_for_user`。恢復失敗保留隱藏內容，當額度恢復後可再試。

剩餘時間是最近已保存的用量快照，UI 可見時約每 250 ms 更新，不是即時畫面證據。
`shown`／`hidden`／`restored` 表示 manager 接受操作；renderer 仍可能失敗。
`get-content` 對 HTML 只回傳入口路徑與 app metadata，不包含 DOM、截圖或遊戲即時進度。

## 安全與資料邊界

- `WhiteboardManager` 只接受 `agent_workspace/apps/` 底下的 HTML 入口。
- 本機 HTTP server 只監聽 `127.0.0.1`，並只提供入口檔案所在資料夾。
- 路徑解析後若離開 app 根目錄會回傳 `403`。
- Content Security Policy 與 Edge host resolver 會封鎖 remote script、fetch、frame、
  form submission 與外部 hostname。
- HTML app 沒有直接呼叫 Python API 或讀取其他 private workspace 檔案的 bridge；僅能透過注入的受限單向接口 `window.aiGoverness.sendMessage()`（`POST /__ai_governess/message`）將文字或附帶 JSON 送給愛管家作為新對話輸入。該接口受每次啟動產生的隨機 token、`Host`／`Origin` 驗證、active 白板檢查、冷卻節流、大小與排隊上限限制，且送出的內容會附帶來源標記並受愛管家原本的審查與授權規則約束，不會提升權限。
- app 原始碼、最高紀錄、Edge profile 與 active whiteboard state 都是本機 runtime
  data；`agent_workspace/` 和 `whiteboard_state/` 預設不提交 Git。

HTML app 仍是可執行程式碼。只執行自己建立或已檢查過的 app；若要把某款 app 放進
公開 template，先確認內容不含 API key、家庭資料、第三方未授權素材或 remote tracker。

## 疑難排解

**白板顯示找不到 Microsoft Edge**

確認下列任一路徑存在，或重新安裝目前支援的 Microsoft Edge：

```text
C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe
C:\Program Files\Microsoft\Edge\Application\msedge.exe
%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe
```

**修改後仍看到舊畫面**

按白板的「重新載入」，或請愛管家重新載入目前 HTML 白板。不要直接修改
`whiteboard_state/`。

**方向鍵沒有控制遊戲**

點一下左側遊戲畫面取得鍵盤焦點。若畫面有搜尋或文字欄位，直接點欄位即可使用 Windows 輸入法。
點右側對話區可回到對話輸入。白板開啟、重新載入和語音回應都不會主動切換輸入區域。

**沒有聲音**

Web Audio 通常需要第一次鍵盤、滑鼠或觸控操作才能開始。也請確認白板頂端顯示
「音效開啟」。

**想重設最高紀錄或 web storage**

完全關閉 AI Governess 與其 HTML 白板後，刪除本機
`ai_voice_assistant/whiteboard_state/html_profile/`。這會清除所有 HTML app 的 Edge
profile 與 `localStorage`。

## 開發驗證

修改 HTML whiteboard 核心程式後，請執行：

```powershell
cd ai_voice_assistant
.\venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_html_whiteboard.py tests/test_whiteboard_manager.py tests/test_whiteboard_tool.py tests/test_main_window.py tests/test_session_audit.py tests/test_session_integration.py
```

原生 UI／Edge 的 opt-in 測試方式見 [UI README](../ai_voice_assistant/ui/README.md)。

發佈前再執行完整 `pytest -q` 與 repository root 的 `scripts/pre_git_audit.ps1`。
