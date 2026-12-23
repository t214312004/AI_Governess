# Sophia v2-r22 全身模型與動作驗收

2026-12-16 · G2 外觀基準、G3 對話展示與 G4 表情及播放驗證。保留 v1 和已核准的 v11 臉部工程。這一輪只更動實驗室，未接入語音助理主程式。

## 離線展示與 G5 審片

[開啟審片頁](review.html) · [單檔互動模型](Sophia.html) · [離線 ZIP](Sophia-r22-review.zip) · [檔案清單及 SHA-256](review-package.json) · [離線驗證](offline-check.json)

在目前目錄直接開啟 review.html。若要換目錄使用，請完整解壓 ZIP 後開啟 review.html。只需要互動模型時，可以單獨複製 Sophia.html。這份檔案內嵌 Cubism Core、Framework、授權文件、模型、動作、30 張原畫、全身母圖、著色器和示範語音，無須啟動 Node 或愛管家。展示包供本機審查，未作對外發布或商業授權判定。

1. 先看五狀態對話、七姿勢 42 條轉場和一分鐘說話，再按需要看思考與說明、連續插話。畫面右側是目前目標姿勢的原畫，過渡期與獨立表情不一定有對應的原始影格。
2. 點「前格」「後格」逐格定位，按「標記此格」會先暫停並記住位置。分、秒、格以每秒 24 格計算，從第 0 格開始。儲存標記後可由下方時間碼回看原片。
3. 六個項目及審查結論都由使用者決定。分數與標記儲存在目前瀏覽器的本機草稿。換瀏覽器或搬移頁面後不保證保留。用「匯出評分與標記」下載 JSON，包含版本、檔案指紋、決定、各項分數和影片畫格。匯出不會上傳或修改正式程式。

### 驗證範圍

- 以獨立瀏覽器設定檔，將 ZIP 解壓到工作區外含中文和空格的目錄。Edge 159.0.4402.55 與 Chrome 159.0.8154.59 頁面均離線運作，未送出 HTTP / HTTPS 請求。兩者均載入 30 張原畫、全身圖、示範音檔及五支影片。實測播放、插話和再回覆、表情切換、儲存後重開、以標記回看、匯出和核對第 288 格。兩者各載入一次模型。自動測試的評分僅存在暫時設定檔，不計入使用者決策。
- [故障復原測試](recovery.json)從本機打包頁模擬缺少 moc3、姿勢設定或對話音檔、音檔格式錯誤、WebGL context loss。繪圖中斷時停止對話並提供重新載入。另測暫停畫面更新 3.7 秒、Web Audio 繼續播放，復原時直接跟上最新姿勢。未涵蓋所有作業系統休眠行為。
- [七姿勢與畫幅檢查](stage-check.json)涵蓋 320、640、960 CSS px。960 使用測試頁調寬第一欄。上半身顯示保留頭頂和左右邊界，下緣為預期裁切。[四種背景](stage-backgrounds.jpg)仍可見深底下裙襬和小腿邊緣的淺色殘邊。
- 以上為同一台 Windows 電腦的兩個瀏覽器，未做第二台實機驗證。本機常見安裝位置未找到 Cubism Editor 或 Viewer，尚未實開桌面工程與原生播放包。實體螢幕與喇叭延遲也尚未量測。先前的長測、錄影及其程式版本另列於下方。

### 重建及重測離線包

在實驗室目錄執行，沿用下列章節產生的影片及逐格紀錄，含 .cache/v2-all-frames/manifest.json 和 .cache/v2-speech-frames/manifest.json。重新製作影片後須一併更新審片資料。兩個瀏覽器測試會使用已安裝的 Edge 和 Chrome。

```powershell
$py = (Resolve-Path ../../ai_voice_assistant/venv/Scripts/python.exe).Path
npm.cmd run build
node tools/build-v2-offline.mjs
& $py -B -X utf8 tools/bundle-v2-review.py
$target = Join-Path $env:TEMP ('Sophia 展示 ' + [guid]::NewGuid().ToString('N'))
Expand-Archive -LiteralPath reports/v2-anatomy/Sophia-r22-review.zip -DestinationPath $target
node tools/check-v2-offline.mjs $target
node tools/check-v2-stage.mjs
node tools/check-v2-recovery.mjs
```

## G4 表情與播放驗證

[開啟展示頁](http://127.0.0.1:5187/v2-anatomy.html#expression-controls) · [15 秒有聲示範](explanation.mp4) · [三種手勢與三種表情](expression-grid.jpg) · [九組參數](expression-grid.json) · [兩次試播逐格紀錄](explanation.json)

### 操作和外觀

- 「表情」預設為「隨動作」。微笑、專注與疑問可配合不同手勢。切換時眉眼先動，頭部延遲 50 ms 起動，至 600 ms 到位。托腮、靠耳及雙手靠近下巴時，額外的頭部轉動縮至 28%。眨眼仍會完全閉合，語音仍控制開口。
- 按「試播思考與說明」可看一次偏頭托腮、抬手指示、攤掌和收手。中途選表情會接管後續表情，手勢繼續。手動點手勢可取消試播，切回原畫定位會還原原表情。按鈕只播動作。影片另從 3.875 秒開始搭配原有 demo.wav。
- [表情和動作時間表](../../viewer/v2-expression.mjs)由展示頁執行，未改原生模型、圖集或既有 42 條轉場。單獨載入 Runtime ZIP 不會自動加入這段動作。
- E02–E04、E06 的檢查包含九種靜態組合、正常播放與中途接管各 360 格。同一手勢換表情時兩臂參數相同。正常播放時微笑和疑問都可同時轉頭、開口和眨眼。中途接管在 5.5 秒改專注、6.5 秒停止語音、10.5 秒收手、11 秒還原表情。每格核對軀幹可見、雙手各一個手型、上臂在軀幹後方且前臂在前。這些檢查無法排除所有細微指尖碰撞。
- E07 的一項邊界是從正面攤掌直接翻到手背特寫。現有翻掌包含過渡角度，無法提供任意手背透視。超出現有視角時須先比對全身原畫、確認拇指方向和手腕落點，再從同一張全身圖擷取局部，沿用既有手腕和指節定位重做接縫與正反向驗證。

### 聲畫同步與音檔控制

[對話錄製](sync-dialogue.webm) · [播放器錄製](sync-player.webm) · [錄影解碼結果](sync.json) · [播放器操作](media-controls.json)

| 瀏覽器內錄製 | 校正用閃光相對提示音的中位差 | 原始起音差 | 校正後起音差 |
|---|---:|---:|---:|
| 五狀態對話 | −20.0 ms | −74 至 −16 ms | −54 至 +4 ms |
| 獨立播放器 | −34.5 ms | −22 至 +14 ms | +12.5 至 +48.5 ms |

起音差為第一次可見張口時間減聲音開始時間，負值表示嘴先動。每條錄影有三段測試音及五段本機合成語音，包含中文短句、長句、英文、低音量和快語速。16 次校正後絕對值皆小於 100 ms，停頓區段皆閉嘴。輸入 22,050 Hz，Web Audio 48,000 Hz。沒有把這台電腦的校正量寫進播放器。

- 用 MediaRecorder 同步錄製 WebGL 畫面和 Web Audio 輸出分支。獨立提示音及畫面左下角白色方塊共四次，取中位差估算錄製偏移，包含畫面取樣誤差。錄製器啟動後先暖機，校正區間內對話與播放器的最大畫格間隔分別是 60 與 41 ms。
- 分開讀取 WebM 的音訊與影片時間戳，音訊以 5 ms 視窗 RMS 超過 0.012 判定。固定上半身畫幅的嘴部區域 x=322–377、y=230–260，亮度 Y 小於 168 的像素達 50 個時視為可見開口。門檻以另一支 events.mp4 的說話畫格比對，避免把閉嘴唇線辨識成開口。畫幅、角色或配色改變後須重驗。這是瀏覽器內的量測，仍需實體螢幕和喇叭同步錄製才能檢查使用者端延遲。
- 播放器在暫停、靜音、音量歸零、跳到靜音段、換檔、轉入對話和停止後，觀察到開口量低於 0.03 的時間為 29.2–39.3 ms。托腮時播放語音會讓閉嘴遮罩暫時讓位，暫停後可恢復。另測續播、重播與兩種播放來源互換。

### 待機與快速換動作

[待機與切換紀錄](idle-redirects.json) · [42 條轉場檢查](path-check.json) · [即時事件](dialogue-events.json)

新版打包頁僅允許本機來源，待機 60 秒記錄 1,797 格、17 次眨眼及完整呼吸週期。重按同一姿勢 10 次未重置進度。每 200 ms 改變目標一次，共 25 次，再觀察三秒，240 格中沒有重複手型或舊狀態跳回。另測全部 42 條有向路徑、20 種跨狀態轉場及 1,976 個樣本。僅限制測試頁的網路請求，未變更系統網路設定。

### 桌面效能與長時間播放

- [前景長測](desktop-endurance.json)使用本輪開始時的 v2-CeU2Ch3r.js，Windows 11、Ryzen 7 260、Radeon 780M、1920 × 1200 / 165 Hz、Edge 159.0.4402.55，DPI 比例 1.25、視窗內容 968 × 710 CSS px、畫布 700 × 900。快速回應情境、30 fps、暖機一輪，測試視窗靜音。關閉自動化工具的焦點模擬，記錄分頁可見性、焦點、畫布位置、WebGL 狀態和每輪資源計數。首 5 分鐘獨立量測，後續時段同機亦有其他實驗室測試。
- 桌面共 125 輪，完成最後一輪時經過 1,813.53 秒。1,800 秒內取得 53,915 個畫格間隔，p50、p95、p99 依序為 31.4、39.2、40.2 ms，最大 109.1 ms。661 個間隔超過 40 ms，其中 3 個超過 100 ms。六個 5 分鐘區段的 p95 依序為 39.1、39.4、39.3、39.1、39.2、39.1 ms。未記錄到離開前景、分頁隱藏或 WebGL context loss。
- 125 輪都依序通過五狀態並回到待機。模型和 AudioContext 各一個，解碼一次。計入暖機，總共建立 126 個一次性音源，同時最多連接一個，每輪結束皆歸零。每輪結束時 JS heap 介於 24.4–37.1 MiB，前十輪平均 26.2、末十輪 27.8 MiB。這些值包括測試記錄，沒有量到 GPU 記憶體。
- [新版複測](candidate-performance.json)使用含表情及播放器修正的 v2-CwtL6OFc.js，在同機 Headless Edge 暖機後測 5 分鐘，跑完第 21 輪時達 304.56 秒。8,999 個間隔，p50、p95、p99 分別是 31.2、39.4、40.1 ms，最大 41.7 ms。96 個間隔超過 40 ms。模型與 AudioContext 各一個，音檔解碼一次，各輪結束後沒有連接中的音源。每輪結束時 JS heap 約 25–30 MiB。這次未重新跑新版的 30 分鐘桌面測試。

### 匯出警告與角度邊界

[原始 186 筆警告](../../models/v2-anatomy/export-warnings.json) · [分類和 Web SDK 實測](warning-review.json)

- 預設姿勢與 PSD 邊界差異共 170 筆，含 9 筆較大差異，來自張嘴及左右閉眼圖層在三個匯出階段的紀錄。筆數包含同一問題在不同階段的回報。
- X 軸 ±45° 和 Y 軸 ±30° 時，12 筆回讀缺少臉、右眉、思考嘴與遮罩的幾何資料。這些角度超出目前使用範圍。
- 另外有 2 筆 CMO3 睫毛小數層序、1 筆 Torso 圖集解析度及 1 筆重名圖層。待 Cubism Editor 與 Viewer 實開複驗，不從警告檔移除。
- 用現有 moc3 在 Web SDK 掃描左右轉頭 ±6°、俯仰 ±4°、側傾 ±6°。每軸取 5 點，搭配睜眼閉嘴、閉眼思考、半閉眼半開口和睜眼開口共 500 組。臉和右眉均可見，思考嘴與遮罩同步。七個受檢網格均有有限頂點值，顯示時邊界面積非零。此結果僅驗證受檢範圍，不代表 PSD 邊界已一致，也不代表可支援大角度轉頭。

### 重測 G4

在實驗室目錄用 PowerShell 操作。開發頁測試需另開 `npm.cmd run dev`。效能和同步測試使用打包頁面，建議個別執行。桌面測試會打開測試用 Edge，30 分鐘測試完成當輪後關閉。合成測試檔需要 Windows 本機 zh-TW 和 en-US SAPI 語音。測試用檔案寫在 .cache/v2-sync/。

```powershell
$py = (Resolve-Path ../../ai_voice_assistant/venv/Scripts/python.exe).Path
$env:LAB_URL = 'http://127.0.0.1:5187'
npm.cmd test
npm.cmd run build
node tools/check-v2-media.mjs
node tools/check-v2-idle.mjs
& $py -B -X utf8 tools/make-v2-sync.py
node tools/record-v2-sync.mjs
& $py -B -X utf8 tools/check-v2-sync.py
node tools/check-v2-expressions.mjs
node tools/record-v2-explanation.mjs
& $py -B -X utf8 tools/encode-v2-video.py .cache/v2-explanation reports/v2-anatomy/explanation.mp4 24
node tools/check-v2-warnings.mjs
node tools/check-v2-stability.mjs --candidate
node tools/check-v2-stability.mjs --desktop --long
```

## G3 連續插話與 G4 初測

[即時操作](http://127.0.0.1:5187/v2-anatomy.html#dialogue) · [24.6 秒含聲影片](events.mp4) · [八格預覽](events.jpg) · [逐格手型與參數](event-frames.json) · [音畫解碼](events-video.json) · [即時事件紀錄](dialogue-events.json) · [效能紀錄](performance.json)

選「快速回應」再按「試播五狀態對話」。角色在托腮動作完成前就轉向舉食指。按「模擬插話」後會停止並斷開上一個音源，先閉嘴，再恢復靠耳聆聽的微笑。按「立即回覆」可接續同一段對話，連點不會重排即將播放的語音。也可以選「等待 45 秒」觀察托腮思考，或在收音與思考期間提早回覆。這些操作都重播同一段示範音檔，沒有連接收音及實際助理。

影片在 4.75 與 10.25 秒插話，6.25 與 11.75 秒再要求回覆。第二次插話發生在舉食指轉往手放胸前的途中。第三段播放至結尾。24 fps 共 591 格，每格核對左右各一個手型、上臂在軀幹後、前臂和手在軀幹前。軀幹 opacity 與 1 的差異不超過 1.2 × 10⁻⁷。解碼後三段均有聲音，結束後略過三格 AAC 邊界再檢查到兩秒，靜音區峰值均為 0。

即時測試另在說話中、發聲前、再次說話中、等待回覆時插話。四次觸發後均在下一個觀測畫格看到嘴型歸零，當下連接音源數為 0。等待 45 秒時觀察到四次低頭閉眼，ParamMouthOpenY 最大值為 0。此處只測模型參數和 Web Audio 排程，實體播放延遲仍待同步錄音錄影。

### G4 初測環境與限制

正式打包頁面在 Headless Edge 159.0.4402.55、Radeon 780M、DPI 比例 1、700 × 900 WebGL 畫布下選擇 30 fps，暖機一輪後量測 300 秒，完成第 20 輪時共 303.74 秒。8,980 個畫格間隔的 p50、p95、p99 分別為 31.4、39.0、39.9 ms。60 個間隔超過 40 ms，其中一次達 123.1 ms。單一模型、單一 AudioContext、音檔解碼一次，連接音源最多一個，每輪結束皆歸零。每輪結束時 JS heap 約 24–30 MiB，僅反映 JavaScript 記憶體。

以上為先前無視窗初測，桌面前景 P01 與 30 分鐘 P02 的結果見[上方長測](#桌面效能與長時間播放)。數據取自加入連點防護與插話後微笑淡入前的快速回應自動連播，該路徑不按手動按鈕。手動事件與短片已用修正後版本重測。實體設備聲畫同步、跨環境和 G5 審查仍待完成。

### 重測事件及穩定性

先在實驗室啟動 `npm.cmd run dev`，另開 PowerShell 執行下列指令。效能測試另開本機 preview，請單獨執行。加入 `--long` 可改測 30 分鐘並輸出 endurance.json。

```powershell
$py = (Resolve-Path ../../ai_voice_assistant/venv/Scripts/python.exe).Path
$env:LAB_URL = 'http://127.0.0.1:5187'
node tools/check-v2-turns.mjs
node tools/record-v2-dialogue.mjs --events
& $py -B -X utf8 tools/encode-v2-video.py .cache/v2-event-frames reports/v2-anatomy/events.mp4 24
& $py -B -X utf8 tools/check-v2-dialogue-video.py --events
npm.cmd run build
node tools/check-v2-stability.mjs
```

## G3 五狀態對話與插話

[即時操作](http://127.0.0.1:5187/v2-anatomy.html#dialogue) · [38 秒含聲影片](dialogue.mp4) · [八格動作圖](dialogue.jpg) · [即時操作測試](dialogue-live.json) · [逐格參數](dialogue-check.json) · [影片解碼](dialogue-video.json)

按「試播五狀態對話」。前半段由待機、靠耳收音、低頭思考進入說話，依序舉食指、手放胸前、攤掌，說完雙手托腮等待回覆，最後回到待機。也可以在有語音時按「模擬插話」，語音停止，角色從當下姿勢轉向靠耳收音，再回到待機。切換手勢、原畫或巡迴試播會停止對話。

沿用 r22 模型、手型、袖口及 42 條轉場。收音時手放低，笑容隨 collecting_4 的表情稍微收起。思考時套用 sending_5 的頭部和眉眼，等待回覆時依序看向 hot_listen_2 和 hot_listen_3 的視線方向。這些細節由展示頁讀取現有 Reference 動作疊加，單獨載入 Runtime ZIP 不會自動播放對話。

[對話流程](../../viewer/v2-dialogue.mjs) 的收音與狀態事件由本機模擬，不使用麥克風或助理服務。即時頁面用 Web Audio 的 AudioContext.currentTime 排程 fixtures/audio/demo.wav，並以相同時間取樣驅動嘴型。插話會停止及斷開聲源，隨後靠耳時可能出現原有的聆聽微笑。載入中取消、播完重播、插話和切回手勢循環都在同一個模型上驗證。

影片以固定時間步長重播相同控制器，前 26.2 秒是正常流程，第二段從思考開始，約 31.46 秒時插話。H.264 影片 700 × 996、24 fps，共 911 格。解碼後核對兩段語音，避開 AAC 邊界的前三格，再檢查至結束後兩秒的靜音。瀏覽器測試量的是按下插話到觀察到嘴型參數歸零的時間，沒有量測喇叭和實體螢幕延遲。

### 重測對話

先保持本機 `npm.cmd run dev` 運作，在實驗室目錄另開 PowerShell。

```powershell
$py = (Resolve-Path ../../ai_voice_assistant/venv/Scripts/python.exe).Path
$env:LAB_URL = 'http://127.0.0.1:5187'
npm.cmd test
node tools/check-v2-dialogue.mjs
node tools/record-v2-dialogue.mjs
& $py -B -X utf8 tools/encode-v2-video.py .cache/v2-dialogue-frames reports/v2-anatomy/dialogue.mp4 24
& $py -B -X utf8 tools/check-v2-dialogue-video.py
```

## r22 垂臂輪廓與腹前袖緣

[靠耳實播](http://127.0.0.1:5187/v2-anatomy.html?pose=collecting_1) · [垂臂放大](relaxed-sleeve.jpg) · [三個靠耳姿勢](compare-relaxed.jpg) · [四個腹前姿勢](compare-contact.jpg) · [舉食指袖口](index-cuff.jpg) · [雙手托腮與垂臂](elbow-light.jpg) · [慢速正反向](palm-slow.mp4)

角色左臂位於畫面右側。r22 收窄上臂下半段，放下手時收回前臂靠近手肘的鼓起處，沿用原有布料、手型、骨長和手勢時間。抬手時袖布隨屈肘角度展開，原有的外側描線繞過肘尖。橫放在腹前時，袖口外側隨 CuffSlide 下垂，托腮抬高手時逐漸收回。左袖、陰影和軀幹上的投影都跟隨變形。沒有另外繪製手臂。

[原畫比對](revision-check.json) 在原圖座標 y=1140 至 1340 的每一列由右往左找第一個 alpha ≥ 128 的像素，與原畫同列比較，未平移對齊。色差是 360 × 568 px 區域的每色頻平均絕對差，含背景。以下數值由 r21 到 r22。

| 靠耳姿勢 | 外緣平均誤差 px | 外緣最大誤差 px | 區域 RGB 差 |
| --- | ---: | ---: | ---: |
| collecting_1 | 16.98 → 2.96 | 27 → 7 | 19.285 → 16.905 |
| collecting_2 | 21.93 → 7.91 | 31 → 12 | 19.845 → 19.028 |
| collecting_4 | 22.33 → 8.32 | 31 → 12 | 19.773 → 19.026 |

[陰影材質](../../tools/build-v2-elbow-light.mjs) 與[全身綁定](../../tools/rig-v2-legs.py)沿用 ForearmSideL 875、ElbowShadeL 876、ElbowInkL 877 的順序。陰影由前臂遮罩裁切，共用左肘旋轉和左前臂的 36 組關鍵形。ParamArmLeftElbowAngle 在 0° 以下透明，94° 時透明度參數為 0.68，151° 時達到 1，區段間線性插值。4,858 個取樣中有 4,023 個能看到陰影，3,899 個位於漸變區。陰影與袖面對應頂點的最大偏移為 0.0000 px。雙手托腮左肘亮度由 176.07 變為 176.41，原畫為 176.52。

另以七個端點的左袖最外緣檢查描線。在 y=1090 至 1320 共 231 列，從外緣往內 6 px 若找不到 alpha ≥ 128 且綠色通道 < 120 的像素，就記在 inkGaps。合計 1,617 列，r21、r22 與原畫分別有 105、6、0 列未找到深色描線。這是局部檢查，不能代表所有轉場中的線條都連續。

| 腹前手與袖口區域對原畫的 RGB 平均絕對差 | r21 | r22 |
| --- | ---: | ---: |
| 舉食指 | 25.070 | 24.662 |
| 單手托腮 | 27.874 | 27.677 |
| 手放胸前 | 24.550 | 24.357 |
| 攤掌 | 27.339 | 27.107 |

## 上下臂接縫回歸檢查

[垂臂與交握](sleeve-join.jpg) · [角色左臂](compare-join.jpg) · [角色右臂](compare-join-right.jpg) · [兩版慢速回放](palm-slow.mp4) · [接縫量測](sleeve-join.json) · [42 條續播](all-42.mp4)

r19 的肘尖陰影只跟著前臂，垂手與交握時會在上臂前方形成一圈深色的弧線。r20 把兩側上臂末端也納入同一組光影計算，讓暗部沿袖側延伸。在前臂靠近上臂處減弱重複的暗帶，保留內側折線。r21 沿用這項修正。

| 接縫每色頻平均絕對差（0–255） | r19 | r21 | r22 |
| --- | ---: | ---: | ---: |
| 靠耳時垂下的左臂 | 26.80 | 16.61 | 7.16 |
| 待機交握，左臂 | 31.03 | 12.94 | 7.86 |
| 待機交握，右臂 | 33.22 | 14.14 | 14.14 |
| 舉食指，腹前左臂 | 36.72 | 14.53 | 13.40 |
| 42 條轉場的有效取樣 | 33.81 | 14.35 | 12.76 |

[量測腳本](../../tools/check-v2-sleeve-join.mjs) 使用 24 fps 實播的 784 個轉場影格及 r22 的網格。沿上臂每隔 2 px 掃描一欄，在前臂交界兩側各取 4 px 處的布料，逐片核對重新匯出後的 UV 位移再比對三版，共 45,585 對。略過大於 105° 的屈肘、獨立的描線、折痕與新增的動態陰影圖層，未扣除軀幹等其他遮擋。這是布料交界的量測，不能當作整個畫面的改善比例。

表中三版材質都在同一份 r22 網格上取樣，故 r21 的取樣位置與上次報告不同。內側新增的短描線已烘焙進材質。若另限定三版交界兩側的綠色通道都 ≥ 135，剩 45,448 對，r21 的平均差 14.31，r22 為 12.57。部分橫放手臂的姿勢仍有色差。

## 支撐拳與袖布光影

[全案進度](../../PLAN.md#9-分階段工作與交付門檻) · [局部對照](compare-support.jpg) · [整條手臂](compare-arms.jpg) · [42 條續播](all-42.mp4) · [新舊慢速回放](palm-slow.mp4) · [量測資料](revision-check.json)

以原畫固定座標比較，舉食指與單手托腮各從肘尖下方 4 px 開始，向下掃描 26 列。在 x=780 至 949 尋找第一個膚色像素（R > 150、R−G > 20、R−B > 28），對原畫計算水平絕對差平均。此數值只衡量露出拳緣的位置，不能判斷指節是否完全吻合。右側袖緣另由 x=1290 至 1310 的 21 欄量測垂直位置。

| 姿勢 | r21 → r22 拳緣誤差 px | r21 → r22 右側袖緣誤差 px | r21 → r22 手部局部 RGB 平均絕對差 |
| --- | ---: | ---: | ---: |
| 舉食指 | 11.35 → 11.35 | 21.48 → 8.76 | 25.285 → 25.285 |
| 單手托腮 | 19.12 → 19.12 | 20.95 → 12.00 | 32.094 → 32.095 |
| 手放胸前 | 不承托 | 6.05 → 10.10 | 26.671 → 26.671 |
| 攤掌 | 不承托 | 28.76 → 31.43 | 28.674 → 28.674 |

角色左手的四個腹前姿勢共用 CuffSlide = −45。用肩部位置、上臂與前臂旋轉、前臂深度及腕角把拳面帶到肘下。沿用原有手型和骨長。不同動作的袖布下垂幅度仍有差異。下一步要讓靠胸時的袖緣和攤掌時的袖緣分別接近原畫。

[袖布材質](sleeve-material.json) 由 [bake-v2-sleeves.mjs](../../tools/bake-v2-sleeves.mjs) 讀取官方 Core 在預設姿勢的三角形座標，以左右肘為原點，在 UV 空間對十一個網格計算同一片明暗。保留原始圖集與透明度。動作打包時自動產生 sleeve-light.png，原生 model3 和 Runtime ZIP 可直接使用。此處理在 PSD2Live 匯出之後執行，僅重開製作工程看不到這層光影。陰影隨袖布變形，沒有動態光源。

按各自的肘線往上 9 至 36 px，取同一組 61 欄的平均亮度。七處與原畫的平均絕對差在 r17、r19、r20、r21、r22 分別為 30.72、2.48、4.51、1.94、1.89（0–255）。本版舉食指為 186.60，原畫為 187.99。肘形以 r17 為修改前基準，布料接縫數據以 r19 與 r21 為基準，其餘手部與影片以 r21 為基準。

## 抬手時的肘尖

[循環試播與同步放大鏡](http://127.0.0.1:5187/v2-anatomy.html?loop=elbows) · [舉食指肘尖](elbow-point.png) · [七處下緣對照](elbow-profile.png) · [逐欄位置與雜湊](elbow-profile.json) · [慢速正反向比較](palm-slow.mp4) · [舉食指](http://127.0.0.1:5187/v2-anatomy.html?pose=speaking_1)

r18 直接調整左右前臂、肘部描線和投影的原生關鍵形。手臂彎曲至 94° 以前沿用 r17 的外框，之後衣料往肘尖收窄。151° 附近的托腮和 178° 附近的舉食指有各自的垂墜方向。靠耳時再疊加側轉。沿用原有素材、骨長與手型，七個主要姿勢的關節位置不變。靠耳放鬆的 collecting_4 把右肘朝身體內側移 10 px、上移 3 px。依原先腕點重新求出上臂、前臂的投影深度與腕角。同步放大鏡預設追蹤右肘，點選人物可改看其他部位。右欄在轉場期間顯示目標原畫，姿勢停穩後比較。

在每個肘尖選定相同的 61 個原圖欄位，從袖布內往下找第一個深色或透明像素（綠色通道小於 105 或 alpha 小於 128）。「下緣誤差」取對原畫的垂直絕對差平均。「突出量」取中央一欄比兩端平均多往下延伸的距離，反映輪廓在這段範圍的彎曲程度。單位均為原圖 px。此量測不包含整條手臂的色差或手掌位置。

| 姿勢 | r17 下緣誤差 | r22 下緣誤差 | r17 突出量 | r22 突出量 | 原畫突出量 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 舉食指 | 10.70 | 0.79 | 4 | 9.5 | 12.5 |
| 攤掌 | 10.87 | 1.92 | 4.5 | 8.5 | 12 |
| 單手托腮 | 33.62 | 6.28 | 6 | 14 | 11.5 |
| 手放胸前 | 30.66 | 3.20 | 6.5 | 13 | 11.5 |
| 靠耳 | 11.36 | 1.43 | 4 | 7 | 11 |
| 雙手托腮 · 右 | 34.57 | 8.90 | 5.5 | 8.5 | 12 |
| 雙手托腮 · 左 | 30.33 | 6.62 | 5.5 | 6.5 | 9.5 |

## 其他預覽

- [全身驗收頁](http://127.0.0.1:5187/v2-anatomy.html?view=full) 保留七個手勢。可切換「上半身」、「全身」與「裙襬與雙腳」。預設雙腳站定，按「試播重心移動」可看腳底固定時的膝蓋和裙襬。展開關節控制可單獨調整左右髖、膝、踝。全身頁右側固定顯示全身母圖，切回上半身可選擇 30 格原畫。
- [全身靜態](full-body.png) · [重心及左右關節對照](leg-poses.jpg) · [27 秒全身動畫](full-body.mp4) 開啟重心試播。這是正面站姿的有限角度控制，沒有走路、全身轉向或深蹲動作。
- [27 秒上半身](transitions-demo.mp4) · [39.8 秒全部 42 條轉場](all-42.mp4) · [60 秒連續說話](speech-60s.mp4)。42 條巡覽無聲，其餘影片採用專案的 `fixtures/audio/demo.wav`，長片會循環。四支影片均為 700 × 900、24 fps，[已解碼至尾格](video-check.json)。兩部 27 秒影片包含低頭思考循環。
- [直接播放靠耳收音](http://127.0.0.1:5187/v2-anatomy.html?pose=collecting_1) · [手和袖口](elbow.jpg) · [三組手臂](compare-sleeve.jpg) · [耳側近照](compare-ear.jpg) · [側轉對照](turn.jpg) · [三組靠耳原畫](compare-listening.jpg) · [七組胸側對照](compare-chest.jpg) · [胸前與手臂](compare-arms.jpg) · [16 組五官](compare-faces.jpg)。新舊比較圖依序為 r21、r22、原畫。[七姿勢疊圖](seven-poses-sdk.jpg) · [表情](expressions-sdk.jpg) · [接縫](closeups-sdk.jpg) · [背景](backgrounds-sdk.jpg) · [轉場](transitions-sdk.jpg) · [動作拆格](motion-24fps.jpg) · [手型拆格](hand-turn-24fps.jpg)

## 右袖開合與轉場

[循環試播](http://127.0.0.1:5187/v2-anatomy.html?loop=sleeves) · [同一姿勢的五個開合角度](sleeve-roll.png) · [托腮轉場逐格圖](sleeve-switch.png) · [上版實播](sleeve-24fps-before.json) · [本版實播](sleeve-24fps-check.json) · [上版動作檔](sleeve-before.json) · [本版動作檔](sleeve-check.json)

r16 對齊了袖子長度，光帶與肘部陰影仍會在換圖時跳到另一側。r17 沿用現有分件，右前臂全程顯示同一個 ForearmSideR。袖口前緣沿腕部彎曲，ForearmOpenBackR 收在布料內側，展開時在手腕後方露出。肘線、布褶和投在胸前的影子跟著轉動。舊的 ForearmOpenFrontR 保留作獨立肘點標記，它和對應的投影均隱藏。

ParamArmRightOpenCuff 可連續調整。抬手時先轉動袖緣，衣料再沿前臂滑動。放下時順序相反。關節控制的「右袖口開合」每格為 0.01，手動檢查時也可調整「右袖口位置」。托腮固定圖採用 hot_listen_1，開合從 0 到 1，CuffSlide 從 −39 到 39，抵消前緣中央的 78 px 投影差。動作檔在兩個參數上都採用線性區段。實際 SDK 額外檢查了 2,976 個鍵格間的時間點。

| 24 fps，20 次開合 | r21 | r22 |
| --- | ---: | ---: |
| 右肘亮度差平均（0–255） | 0.77 | 0.77 |
| 右肘亮度差最大（0–255） | 1.76 | 1.76 |
| 袖緣三處露出的前臂長度差最大（px） | 4.00 | 4.00 |
| 袖子中央投影長度差最大（px） | 6.92 | 6.92 |
| 袖子覆蓋率差最大（百分點） | 0.56 | 0.56 |
| 全部路徑右肘亮度差最大（0–255） | 1.85 | 1.85 |
| 全部路徑右袖中央長度差最大（px） | 10.18 | 10.18 |

兩版都取開合跨過 50% 的相鄰兩格。以匯出的 ArtMesh 三角形反查圖集，在肘點的局部座標 x = −58 至 58、y = −40 至 64 每隔 1 × 2 px 量一次，取前後兩格皆不透明處的亮度絕對差平均。此數值反映布料本身，未計其他物件的遮擋。袖口掃描三線位於前臂中軸及兩側 32 px。袖長為肘到腕的投影距離扣除露出的前臂長度，會隨動作和透視變化。

## 42 條轉場的手掌大小

[循環試播交疊與攤掌](http://127.0.0.1:5187/v2-anatomy.html?loop=clasp) · [循環試播展指與翻掌](http://127.0.0.1:5187/v2-anatomy.html?loop=hands) · [十五段慢速並排比較](palm-slow.mp4) · [同腕點與前臂方向的輪廓疊圖](palm-overlay.png) · [新版 24 fps 逐格](palm-24fps-check.json) · [舊版 24 fps 逐格](palm-24fps-before.json) · [新版匯出動作](palm-check.json) · [舊版匯出動作](palm-before.json)

托腮轉靠胸時，右手先由 Hand05 鬆開至 Hand14，再轉到 Hand09，反向沿同一路徑收指。視線和眉毛提早引導手勢。腹前支撐手減少向鏡頭的擺動。原有兩組手掌循環仍可用，另有袖口循環可檢查抬手和落手。

每對數值都是相鄰兩格的絕對差。面積差除以兩格中較大的投影面積，其餘單位為原圖像素。兩版各自對全部換型取平均。兩版均有左手 36 次、右手 58 次，共 94 次。

| 換型指標 | r21 平均 | r22 平均 | r21 最大 | r22 最大 |
| --- | ---: | ---: | ---: | ---: |
| 手部投影面積相對落差 | 2.57% | 2.57% | 6.39% | 6.39% |
| 掌寬落差 | 11.20 | 11.20 | 37.03 | 37.03 |
| 腕點到指尖的距離落差 | 12.11 | 12.11 | 37 | 37 |
| 掌心橫向位移 | 2.58 | 2.58 | 8.27 | 8.27 |

從 Cubism Core 的 ArtMesh 和 atlas alpha 量測，沿手腕軸線剔除前臂，從腕點向指尖每 2 px 掃一列。投影面積含手指，未扣去其他部件的遮擋。以距腕點 45 至 115 px 的環帶內面積除以環帶厚度估算掌寬。指尖距離取半徑的第 99.8 百分位數，掌心橫移取環帶重心相對前臂中軸的變化。這些是畫面投影，無法直接反推真實骨長。AllFrames 另外統計每條路徑內所有相鄰格，不含停留和路徑邊界。

雙手托腮與右手靠胸之間的兩個方向各為 0.825 秒。兩版各 956 格，其中 784 格是轉場，其餘是姿勢停留。十五段慢速對照為 365 格、8 fps，較短的一側停在終點，沒有額外補間。[實播袖口](cuff-24fps-check.json) 雙手共 1,568 次取樣，最小連續重疊 20 px，未見側邊露出。

## 腹前支撐手與袖口

[舉食指預覽](http://127.0.0.1:5187/v2-anatomy.html?pose=speaking_1) · [舉食指局部](index-cuff.jpg) · [四組動作對照](compare-wrist.jpg) · [支撐手逐格圖](cuff-24fps.jpg)

Hand10 包含一截前臂，原本會跟著掌心整片旋轉，裁切邊從袖口下方露出。r12 在 14 個手型及其投影加入 −45°、−18°、0°、18°、45° 的腕角關鍵形。掌根附近保留固定的定位點，往肘側逐漸抵消手腕的旋轉，並依每款手型將皮膚中心對準袖口。r15 的舉食指姿勢把左袖口滑動量設為 −30，手背往肘部靠攏。Hand03 靠耳拇指以指根為支點向耳釘偏轉 9°。沿用原分件和骨長。

[r21 袖口量測](cuff-before.json) 與 [r22 袖口量測](cuff-check.json) 使用匯出模型的三角網格和圖集 alpha，門檻為 128。以原圖像素在前臂座標系內每 2 px 取一條橫線，每條線以 1 px 取樣。從袖口前緣沿中心計算連續重疊長度，在前緣往肘側 8 px 以上、布料寬度超過 88 px 的位置檢查皮膚是否從側邊露出。每個時點依序記錄角色左、右手的手型、重疊長度與側邊露出量。r11 到 r12，舉食指時支撐手的露出量從 14 px 降至 0，手放胸前和思考時分別從 17、16 px 降至 0。

r22 的 30 組 Reference、7 組 Gesture 共 562 個時點，42 條 Transition 共 1,976 個時點。左右共 5,076 次取樣。r22 的 Hand10 最小重疊 48 px。兩版所有手型的最小連續重疊均為 20 px，最大側邊露出都為 0。範圍限於這批匯出的動作關鍵格，未涵蓋所有滑桿組合、關鍵格間的插值或任意中斷。可用 `node tools/check-v2-cuffs.mjs .cache/v2-r21-snapshot` 重測舊版。

## 靠耳收音

[聆聽循環與換手近照](listening-detail.jpg) 的上排取自即時手勢，中排為雙手靠下巴轉到靠耳，下排為攤掌轉到靠耳。手背切換成掌心時，腕角與手型在同一時間點改變，隨後平滑回到靠耳角度。r11 以 collecting_1 為起點，沿用 Hand03。在手腕附近過渡到掌心往外偏轉 11.5° 的姿勢，讓前臂尾端藏進袖口。側轉時，上臂衣料往內收，前臂外套下緣和它在胸前的投影一起變形。肩、肘、腕的旋轉中心及骨長不變。用匯出後的左右袖面在不同彎曲角度與側轉的取樣，還原肘點並核對右肘的獨立定位網格。

選取「靠耳收音」停留幾秒，可以看到角色把手稍微放低再抬回來。collecting_4 的姿勢作為第二個定位，手肘、手腕與手指分別起動，4.8 秒回到起點。即時預覽與 Gesture_collecting_1 共用 viewer/v2-motion.mjs 的 listeningArm()。手勢以外的 Reference 動作仍各自保留 2.4 秒循環。影片的第一次靠耳停留包含完整循環。

[靠耳進出逐格近照](listening-24fps.jpg) 取自 24 fps 上半身影片，每行保留最靠近耳朵的十格。r10 直接從專案原畫 collecting_4 的 (898,430) 裁出 94 × 132 px 的[耳廓](../../authoring/v2-anatomy/parts/ListeningEar.png)，將耳釘中心由 (953,545) 對到 (966,534)。網格綁在 DeformFaceContour，放在臉部前、手掌後。ParamTorsoTurn 到 0.38 才開始顯示，0.68 時透明度參數為 0.55，到 1 時完全顯示。耳廓以耳釘為支點展開。750 個可見取樣中，最小有向面積比為 0.993，閉眼側傾測試中耳廓頂點最大移動 22.66 px。

沿用 Hand03，調整上臂透視、肘角、腕角與袖口位置。收指循環從姿勢本身的設定值開始並回到同一值。collecting_1、collecting_2 和 collecting_4 分別調整視線、頭部姿勢與嘴型。即時轉場在靠耳時帶出微笑，說話時由音訊接管。

選取「靠耳收音」後展開關節控制，可用「靠耳側轉」在正面和側轉姿勢之間比較。重設手動覆寫會回到目前的姿勢。ParamTorsoTurn 在靠耳動作為 1，其他六種手勢為 0。進入時由視線帶動軀幹，退出時手先離耳。轉場中途選別的姿勢會沿用當下角度。

以 collecting_1 的衣襟、側縫和腰線定位。胸前衣襟向畫面左側移動約 60 個原圖像素，側縫的移動量較小。頸部和裙襬交界保留原位。側轉和呼吸採用四個組合關鍵形，在同一個 Torso 上變形。頭頸圖層保留頭髮、耳朵和頸部，在原圖 y=720 到 755 之間淡出，完整領口跟隨軀幹。此動作沿用原有手型，只調整手臂姿勢與袖口。它只涵蓋靠耳方向的小幅側轉。

## 上臂與胸側遮擋

r7 的上臂在軀幹前面，遮掉了胸側和腰側的曲線。r8 在完整模型中將 UpperArmL、UpperArmR 的 drawOrder 設為 3、4，Torso 為 5，SkirtHem 為 6，軀幹投影為 7。前臂、肘線、袖口及手掌仍在最前方。手勢、表情參數與骨長沿用 r7。

[分件腳本](../../tools/pack-v2-legs.mjs) 以原有 Torso 作為底層，裁掉舊版被上臂遮住的袖窿殘邊。左右兩處接縫分別取自專案原畫 idle_listen_1.png，以原圖 (882,1000)、(1343,1000) 為錨點，按 1:1 比例旋轉 6° 後拼合。既有 Torso.png 和上臂原件均保持原樣。全身組裝時以 Jacket.png 放入同一個軀幹網格。

## 模型與來源

[Runtime ZIP](governess-v2-cubism-runtime.zip) 以 `original.model3.json` 為入口，83 個檔案。含 30 組 Reference、7 組 Gesture、42 組 Transition 及獨立 Balance、Contemplate 動作。Transition 驅動雙臂與軀幹側轉，表情及嘴型由播放端控制。保留 v11 的 1024 × 1024 原生畫布，角色延伸至畫布外，其他播放器需自行設定鏡頭。ZIP 內的 `viewports.json` 提供三組取景座標，屬於本實驗室的附加設定。可編輯工程為 [psd2live 專案](../../authoring/v2-anatomy/governess-v2-anatomy.psd2live)。[封裝紀錄](package-check.json) 包含 SHA-256 與警告數。

後續局部重繪依 [AGENTS.md](../../AGENTS.md) 從全身開始。有解剖錯誤就回到全身構圖重畫。只把核對過的局部裝回共用網格。

- [全身轉掌母圖](../../authoring/v2-anatomy/raw/sophia-full-turn-r5.png) 提供 [Hand13](../../authoring/v2-anatomy/refs/turn-full-crop-4x.png) 和下半身。[裙襬與膝蓋](../../authoring/v2-anatomy/refs/hem-detail-3x.png) · [腳踝與鞋](../../authoring/v2-anatomy/refs/feet-detail-3x.png) · [裁切與樞紐](../../authoring/v2-anatomy/legs-spec.json)。從母圖 (470,900) 等比例放大 1.93 倍到原畫空間 (1121,1870)，以透明邊界保留各關節定位。裙襬下方被遮住的大腿上段以原稿邊緣延伸，未製作脫離裙身的完整裸腿素材。
- [全身鬆指母圖](../../authoring/v2-anatomy/raw/sophia-full-release-r6.png) 與 [4 倍檢查](../../authoring/v2-anatomy/refs/release-full-crop-4x.png) 提供 [Hand14](../../authoring/v2-anatomy/parts/Hand14.png)。[裁切腳本](../../tools/pack-v2-edge.mjs) 將原圖腕點 (284,459) 置於 (133,187)，旋轉 180° 並等比例放大 1.86 倍。食指至靠胸正反向經過這個手型。
- [側掌全身母圖](../../authoring/v2-anatomy/raw/sophia-full-edge-r7.png) 的 [4 倍裁切檢查](../../authoring/v2-anatomy/refs/edge-full-crop-4x.png) 確認四指重疊、拇指藏在遠側。[Hand15](../../authoring/v2-anatomy/parts/Hand15.png) 將腕點 (265,425) 旋轉 180°、等比例放大 1.86 倍後對齊 (47,183)。靠胸至攤掌依序為 Hand09、Hand15、Hand13、Hand11，反向依相反次序播放。
- 雙臂沿用 416、376 px 的校準骨長。新增上臂與肘部弧度、往袖口收窄的輪廓，按原始網格同步肘線。袖口的內外層共用 CuffSlide。14 層可見投影沿手臂與腕關節移動，由同一個 Torso 遮罩裁出。臉部透過既有眉眼、視線、嘴寬、頭部參數調整。

## 低頭思考

按「試播低頭思考」會循環播放 Contemplate，右邊上半身對照採用 sending_5。2.4 秒內視線先動、雙眼閉合、低頭後稍停，抬頭時睜眼。關閉試播回到托腮，可隨時改選手勢。此動作使用原本的臉部參數，另在 MouthThinkXY 外層增加 ThoughtPitch。它跟隨此動作中一起變化的 ParamProportion、ParamBodyAngleY 和 ParamAngleZ，以 ParamProportion 作為驅動。其他播放器若獨立大幅調整這些參數，需另查嘴線位置。

[實際播放拆格](thought-sdk.jpg) · [73 點取樣](thought-check.json)。思考嘴型與原閉嘴網格的中心相對位移變化最大 0.306 px。注入語音訊號後思考嘴線和遮罩透明度均為零。中途切換至 speaking_7 後低頭參數歸零。

## 驗證和限制

- [SDK](sdk-check.json) 通過 30 格原畫參數與實際渲染順序核對。[路徑檢查](path-check.json) 涵蓋 42 條有向路徑、20 種跨狀態方向，[逐格結果](path-frames.json) 共 1,976 點。每點皆核對即時轉場和匯出 motion3 的上臂、軀幹與前臂渲染順序。未測得缺手、雙重手型、手部網格翻折、投影層錯配或軀幹遺失。由袖面回推的雙側投影骨長最大誤差為 0.0311 px。七手勢與全部轉場下半身位移均為零。
- [側轉實測](path-check.json) 包含 12 條進出靠耳的路徑，以及 21 個角度各配合 3 個呼吸值。軀幹三角形的最小有向面積比 0.683，未發現網格翻折。靠耳時胸前定位點向畫面左側移動 61.28 px。原圖 y ≥ 1752 的裙襬接點最大位移小於 0.001 px。
- [下半身檢查](full-check.json) 核對左右腿獨立控制、父子關節、裙襬和軀幹遮罩。41 個重心取樣的鞋子頂點單軸最大偏移 0.02246 px。各腿獨立滑桿採正面小幅外展，不能保證任意極端角度疊加時都符合人體運動。
- [原畫比對](revision-check.json) 可分別檢視整臂、肘部、袖口、支撐手和靠耳的區域差異。

- 左袖網格連同手動與角度取樣共 4,858 次，最小有向面積比 0.456。描線共 3,887 次可見取樣，最小有向面積比 1.000。
- [肘部下緣](compare-sleeve.jpg) 以原圖座標 x=690 至 775 共 86 欄、y=1000 至 1264 的最下方 alpha ≥ 128 像素比較。collecting_1、collecting_2、collecting_4 的垂直平均絕對誤差在 r21 與 r22 均為 2.2、2.86、7.13 px。這只代表該段外輪廓。
- [逐格量測](path-check.json) 記錄聆聽循環的 145 個時點，預覽與匯出手臂放鬆參數最大差 0.000016。右前袖共 4,556 次取樣，最小有向面積比 0.350，推算肘點與獨立標記最大相差 0.0330 px。另由 90° 至 195° 每度檢查一次，左右各 106 點。扣除關節旋轉後，肘尖延伸量每度最大變化為 0.811 px，袖布與肘尖描線最外頂點的相對距離變化不超過 1.30 px。手型 Hand03 內側五個指尖定位點在 896 個取樣中都保持順序，最小點距約 15.28 px。點距不能當作手指外緣的空隙。
- 深色背景下裙身和小腿邊緣仍有少量低透明度殘色，後續複驗。尚能看到翻掌時的輪廓切換、靠耳指距和側轉頭角度偏差，以及部分袖褶和接觸陰影的差異。靠耳放鬆的耳側區域色差維持 24.101。未逐一驗證所有指尖碰撞。匯出有 [186 筆警告](../../models/v2-anatomy/export-warnings.json)，包含預設姿勢與 PSD 邊界、AngleX/Y 極值回讀幾何不全、CMO3 睫毛分數繪製順序、Torso 畫布與圖集解析度差異和圖層重名。比 r20 增加的三筆是 ElbowShadeL 在產生模型、MOC3 和 CMO3 回讀時與 PSD 的預設邊界差。官方 Core 的動態取樣中陰影與左袖頂點重合，桌面 Cubism Viewer／Editor、主程式對話與實際影音延遲均待驗收。

## 重建與重測

在實驗室目錄使用 PowerShell，任一步驟失敗時先處理該錯誤。模型重建須有本機素材和 WSL2 工具。只測現有模型可從 `npm.cmd test` 開始，另開終端保持 `npm.cmd run dev` 運作。

```powershell
$py = (Resolve-Path ../../ai_voice_assistant/venv/Scripts/python.exe).Path
& $py -B -X utf8 tools/prepare-v2-anatomy.py
# prepare-v2-anatomy.py 會呼叫 pack-v2-legs.mjs。單獨更新耳廓、袖窿或裙襬時可重跑此步驟。
# node tools/pack-v2-legs.mjs
node tools/build-v2-elbow-light.mjs
if ($LASTEXITCODE) { throw "Elbow material failed" }
wsl.exe -d Ubuntu-24.04 --user nobody --exec env PYTHONUNBUFFERED=1 PSD2LIVE_MCP_TIMEOUT=900 python3 -B tools/rig-v2-anatomy.py
if ($LASTEXITCODE -ne 0) { throw 'Upper body export failed' }
wsl.exe -d Ubuntu-24.04 --user nobody --exec env PYTHONUNBUFFERED=1 PSD2LIVE_MCP_TIMEOUT=900 python3 -B tools/rig-v2-legs.py
if ($LASTEXITCODE -ne 0) { throw 'Full body export failed' }
node tools/package-v2-anatomy.mjs
npm.cmd test
npm.cmd run build
$env:LAB_URL = 'http://127.0.0.1:5187'
node tools/check-v2-anatomy.mjs
node tools/check-v2-paths.mjs
node tools/check-v2-cuffs.mjs
node tools/check-v2-full.mjs
node tools/check-v2-thought.mjs
node tools/check-v2-hand-loop.mjs
& $py -B -X utf8 tools/review-v2-anatomy.py
& $py -B -X utf8 tools/bundle-v2-runtime.py
```

`tools/compare-v2-revision.mjs` 另需本機 `.cache/v2-r21-snapshot` 或指定同結構的基準快照路徑。首次重建 r22 的袖形和陰影需要全身綁定。只有調整姿勢參數時可以略過兩階段綁定，更新 `parts-spec.json` 後重跑動作打包、建置和驗收。

### 重錄驗收影片

沿用上面的 PowerShell 環境。錄影工具按固定時間步長驅動 SDK，會更新對應的本機影格和報告。

```powershell
foreach ($item in 'demo,video,transitions-demo','full,full,full-body','all,all,all-42','speech,speech,speech-60s') {
    $mode, $folder, $name = $item.Split(',')
    $env:VIDEO_FRAMES_DIR = ".cache/v2-$folder-frames"
    node tools/record-v2-video.mjs $mode
    if ($LASTEXITCODE) { throw "Recording failed $mode" }
    & $py -B -X utf8 tools/encode-v2-video.py $env:VIDEO_FRAMES_DIR "reports/v2-anatomy/$name.mp4" 24
    if ($LASTEXITCODE) { throw "Encoding failed $mode" }
}
& $py -B -X utf8 tools/review-v2-film.py
& $py -B -X utf8 tools/check-v2-video.py

# 從剛才的 24 fps 續播取出實際手臂參數
$env:V2_ARM_TRACK='.cache/v2-all-frames/arm-track.json'
node tools/check-v2-cuffs.mjs
Remove-Item Env:V2_ARM_TRACK

# 以下比較另需本機的 r21 快照，肘尖對照另讀 r17 快照，布料接縫另讀 r19 和 r21 快照
$env:V2_SNAPSHOT='.cache/v2-r21-snapshot'
$env:VIDEO_FRAMES_DIR='.cache/r21-all-frames'
node tools/record-v2-video.mjs all
node tools/check-v2-cuffs.mjs $env:V2_SNAPSHOT
$env:V2_ARM_TRACK='.cache/r21-all-frames/arm-track.json'
node tools/check-v2-cuffs.mjs $env:V2_SNAPSHOT
Remove-Item Env:V2_ARM_TRACK,Env:V2_SNAPSHOT,Env:VIDEO_FRAMES_DIR
node tools/compare-v2-revision.mjs
node tools/check-v2-elbows.mjs
node tools/check-v2-sleeve-join.mjs
node tools/review-v2-palms.mjs
& $py -B -X utf8 tools/encode-v2-video.py .cache/v2-palm-frames reports/v2-anatomy/palm-slow.mp4 8
```
