# 使用者介面層（UI）

## 正式啟動流程

`main.py` → `StartupWindow.prepare()` → 真實 `VoiceAssistant.prepare_for_gui()` → `session_window.VoiceAssistantUI.run()`。

- `startup.py`：五步設定為 AI 服務、聲音與裝置、互動與使用限制、進階選項、確認與啟動。可先儲存再啟動，查詢與 CLI 更新分開且可取消；進階可跨分類搜尋、還原分類並聚焦錯誤。完整操作見 [初始設定指南](../../docs/startup_setup_guide.md)。
- `advanced_settings.py`：進階頁的六個用途分類、卡片分組、簡短欄位名稱與搜尋文字；保存與驗證仍沿用原設定路徑。
- `settings_fields.py`、`core/settings_schema.py`：共用 enum、nullable seed、數值範圍、路徑瀏覽、多行文字與清單控制。
- `setup_managers.py`：喚醒詞格式／token 驗證與儲存、家人樣本匯入／錄製，以及角色／記憶編輯；只有明確保存操作才改動本機檔案。
- `startup_window.py`：非全螢幕視窗與背景準備工作；Tk 操作僅在主執行緒執行。設定原子寫入 private config，啟動失敗會嘗試回復設定並可重試；rollback 本身失敗會記入 logs。
- `llm/model_catalog.py`：向已安裝 CLI 查詢模型與能力，支援更新、取消、逾時與子程序清理。模型識別字沒有寫死在正式 UI。
- `theme.py`：初始設定與主畫面共用色票，以 Sophia 原有背景的暖白、木質棕、香檳金和人物服裝的霧藍色搭配。
- `session_layout.py`、`session_theme.py`：主畫面版面與視覺元件；初始設定沿用相同的品牌圖示與配色風格。
- `components.py`：共用向量圖示、選單與控制元件。
- `google_credentials.py`：第二步「聲音與裝置」的 Google API key 管理。可遮罩輸入、顯示新輸入、立即儲存或刪除本機 key；不預填舊 key，寫入失敗時保留舊值。使用環境變數時會標示來源，刪除本機 key 不會改動 Windows 環境變數。
- `audio_settings.py`、`audio_preview.py`：第二步可選麥克風／播放裝置、Local／Groq／Gemini STT 與 Edge／BlueMagpie／Gemini TTS；各服務有模型／key／音色等專屬欄位，隱藏時整區收合。5 秒錄音有音量指示，並提供裝置格式檢查、音檔辨識、試聽與停止；preview 與 session 使用同一裝置識別。Google 模型／音色清單可查詢。背景 worker 不操作 Tk，切頁／修改／關閉會取消並忽略舊結果，完整操作見 [初始設定指南](../../docs/startup_setup_guide.md) 與 [Gemini 語音指南](../../docs/gemini_audio_setup.md)。
- `session_window.py`：正式 UI，呼叫原有 `main_window.py` constructor，保留真實 callbacks、白板輪詢、排程、對話歷史及生命週期。

## 主畫面

- 初始設定按「啟動」後進入全螢幕。`fullscreen_host.py` 用 Windows monitor bounds 校正 DPI 尺寸。Alt+F4 退出，F11 與系統切換快捷鍵受全螢幕防護。Esc 交由目前的輸入法或控制項處理。
- 舞台沿用原有背景，優先顯示本機 Live2D 角色，並保留原有動圖。右側對話字級由初始設定決定，長對話與多行文字輸入都有捲動列。
- 麥克風與播音各有獨立圖示。播放期間麥克風顯示自動 mute；語音輸入模式下按 unmute 會打斷並收音。固定文字模式無法解除相對應圖示的停用。
- 打字與送出在忙碌期間仍可使用；待送訊息 FIFO 最多 10 則、每則最多 8,000 字，可取消或「打斷並送出」。待送清單限制高度並可捲動。
- 主畫面不提供 backend、model、effort、STT、TTS 設定切換。排程管理沿用原有功能。
- 右側輸入框 Enter 換行、Ctrl+Enter 送出；輸入與輸出獨立選擇，固定文字輸入搭配語音輸出仍會朗讀打字的回覆。右側對話標題旁的行事曆圖示開啟排程管理。

## 白板

- 對話標題旁的音符圖示開啟「音樂小天地」。`music_player_renderer.py` 與 `music_player/` 提供曲庫、創作表單、雙語風格與播放列。音樂小天地有自己的每日額度，並與 HTML 共用白板倒數顯示。詳見[音樂指南](../../docs/music.md)。

- Markdown、圖片與 HTML 使用原有 manager／工具協定。顯示白板時暫停使用者活動提示，隱藏或關閉後恢復。
- 關閉程式不清除白板內容與隱藏狀態；重開依保存狀態恢復 Markdown、圖片或 HTML。明確按白板關閉才移除 active state；HTML 仍受當日剩餘額度限制。
- `markdown_host.py` 管理 Markdown 的 callback 與 timer；內容填滿白板並支援捲動。
- `embedded_html.py` 將 Edge 設為主視窗的 owned window，依實際 render HWND 裁切到白板範圍並避開排程面板。Edge 處理左側的鍵盤與輸入法，Tk 處理右側對話。音樂與一般 HTML 共用這條焦點路徑。`windows_job.py` 管理本次啟動的 browser process tree。
- 隱藏後的恢復圖示固定於舞台左下角。HTML 隱藏時卸載 renderer，重新顯示會載入原頁面；固定 localhost origin／profile 保留 localStorage。頁面未自行保存的記憶體狀態不會保留。
- UI 按鈕與 CLI `hide`／`restore` 都由 manager 寫入 `hidden` 與 revision；輪詢套用同一份狀態，保留 Markdown widget／捲動位置，HTML 則卸載／重載。延遲的操作可用 content id 阻擋；新 `show-*` 會顯示新內容。
- `core/html_usage.py` 分別保存 HTML 和音樂小天地的每日用量，預設各 30 分鐘，Taipei 每日 00:00 換日。只對實際附著且可見的內容計時，用完會關閉該內容。隱藏、關閉、鎖定桌面與系統睡眠期間暫停計時。Markdown／圖片不限時。
- 紀錄寫入失敗或損壞時停用 HTML，避免額度被繞過。關閉 UI 前先結算額度，再停止 renderer、輸入監看與 Windows guards。
- CLI `status` 提供 manager 的 active／hidden state，以及 `html_quota` 和 `music_quota` 的秒數、可用狀態及原因。`shown` 代表待呈現的內容已寫入，renderer 的實際啟動結果由 UI 回報。

## Live2D 角色

Windows 的正式對話視窗預設開啟 `ui.live2d_enabled`。可以在初始設定的進階選項搜尋「啟用 Live2D 角色」並關閉，下一次進入對話就會使用原動圖。`ui.animation_foreground_y_offset_px` 沿用原圖座標，負值向下。

本機安裝包位於 `ai_voice_assistant/assets/live2d/`，由 Git 忽略。缺少安裝包或停用時不啟動角色用的 Edge。若已備妥實驗室的 `node_modules`、Cubism SDK for Web 5-r.5、r25 模型和 `reports/v2-r25/package-check.json`，可從專案根目錄重建。

```powershell
Push-Location prototypes/live2d_character_lab
try { npm.cmd run build:session } finally { Pop-Location }
```

- `live2d_controller.py` 在角色首次成功繪製後才停用動圖。若已啟用的舞台故障，先回到目前狀態的動圖，3 秒後在舞台可見時重新載入一次。重載期間保留動圖，成功後接續最新狀態。初次載入失敗或同一場對話再次故障時維持動圖。白板開啟時暫停繪製，關閉後沿用當前狀態。
- `live2d_renderer.py` 使用獨立 Edge 設定檔和 Windows Job。僅在 127.0.0.1 的臨時連接埠提供清單內的資源、背景、垂直位移和狀態事件。角色不接收文字、原始錄音或 TTS 音檔。
- `core/audio_player.py` 只在角色就緒後保留限量音量數值。播放回呼以最終 int16 緩衝區計算 RMS，並以 PortAudio 的 DAC 時間估算播放位置和句尾。嘴型最多預留 30 ms 給畫面渲染，無有效裝置時鐘時不提前。靜音與插話會使舊音量失效。
- 初次進入 Live2D 對話時向 PortAudio 請求 `latency="low"`，減少靜音與插話時已排程的音訊。如果裝置在建立串流時回報 PortAudioError，會沿用同一個裝置與取樣設定改試預設緩衝。停用 Live2D 時沿用原本的串流設定。

[Windows 原速實錄與原畫比對](../../prototypes/live2d_character_lab/reports/v2-r25/session/index.html) · [原生視窗實測與已知限制](../../prototypes/live2d_character_lab/reports/v2-r25/session/results.md)

## `animation_controller.py`

- 從 `assets/states/` 載入狀態動畫檔或 numbered PNG frames，並支援從 `assets/states/layers/` 合成共用背景與各狀態 foreground frames
- 各狀態 frame 數量可不同，依檔名數字排序
- 若圖片不存在，會退回純文字狀態顯示
- 支援依舞台大小重算圖片尺寸
- 只保留最近兩種尺寸的圖片快取，避免頻繁 resize 時記憶體持續上升

## `global_input_monitor.py`

- 基底 `GlobalInputMonitor` 優先使用 Tk 綁定、不可用才退回 `pynput`；正式 session 的 `SessionInputMonitor` 因內嵌 Edge 有獨立 event loop，固定使用 `pynput`，並沿用本 app 的前景範圍檢查
- 鍵盤按鍵或滑鼠超過門檻位移時，會呼叫 `assistant.on_user_activity()`
- 啟用狀態、滑鼠位移門檻與是否要求前景使用本次啟動選定的設定
- 這個提示流程只會在語音模式且 `IDLE_LISTEN` 狀態下啟動

## `html_whiteboard.py`

- 啟動僅監聽 `127.0.0.1` 的 app server，並拒絕離開 HTML 入口資料夾的路徑
- 透過 CSP 與 Edge host resolver 限制 HTML app 的外部網路存取
- 在 app script 執行前注入 audio bridge，支援自動 ducking 與手動靜音
- 基底 renderer 保留 localhost keyboard fallback，供舊版視窗實作使用
- 使用固定、Git ignored 的 `whiteboard_state/html_profile/` 保存 `localStorage`

## 驗證

一般回歸測試：`venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider`。

原生 UI／Edge 測試須在可互動的 Windows desktop 單獨執行：先設定 `$env:AI_GOVERNESS_NATIVE_TESTS='1'`，再執行 `venv\Scripts\python.exe -B -m pytest -q -s -p no:cacheprovider tests/test_native_session.py`。測試使用暫存設定與 workspace，`-s` 避免 Windows Tcl 與 pytest fd capture 影響後續 Tk root 的建立。
在 Windows 使用 Microsoft 注音的中文模式時，加上 `$env:AI_GOVERNESS_BOPOMOFO_TESTS='1'` 可驗證組字、Enter 確認和 Esc 取消。
