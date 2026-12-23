# Sophia v2-r23 第二輪審片

[審片頁](review.html) · [單檔互動模型](Sophia.html) · [離線包](Sophia-r23-review.zip) · [上一版](../v2-anatomy/review.html) · [首輪意見](../../ACCEPTANCE.md#v2-r22-審片回查)

審片頁下方的「本輪回看」可直接跳到輕聲、句尾、靠耳、肘部與袖型、托腮和眼皮。定位後按空白鍵播放，或用左右鍵逐格看。每一版的分數和標記都依檔案指紋分開保存。

## 修改範圍

- 對話、音檔播放器與逐格錄影共用 [v2 嘴型曲線](../../viewer/v2-voice.mjs)。輕聲增加可見開度，有聲時放慢收口，低於底噪門檻時加快閉嘴。插話、跳播、靜音保留原有的中止處理。
- 「思考、指示與攤掌」沿用姿勢的眼睛開度和眨眼，眉毛、視線和頭部動作仍由表情控制。手動選擇表情可使用原來的瞇眼幅度。
- 聆聽的耳廓分件固定在耳環附近，跟著臉部移動。轉身時只改透明度。手臂支撐在腹前時，外側上袖隨屈肘展開，前臂衣料內緣向下收。提高另一側肘尖的突出量，同步處理衣料、描線和投影。兩段袖布共用肘部的藍色明暗基準。
- 手型、臉部原畫、骨長與動作排程沿用 r22。單獨使用 [Cubism Runtime](governess-v2-cubism-runtime.zip) 時，音訊和說明表情仍需播放端驅動。離線審片包內含 SDK，限本機審查。主程式未接入。

## 回查結果

| 檢查 | r22 | r23 | 參考原畫 |
|---|---:|---:|---:|
| 舉食指時腹前袖厚 | 79.39 px | 72.42 px | 72.58 px |
| 舉食指時上臂露出寬度 | 40.68 px | 55.61 px | 62.20 px |
| 45,316 對接縫取樣的平均色差 | 12.52 | 11.52 | — |
| 連續插話第 84、85 格開口參數 | 0.27、0.20 | 0.49、0.44 | — |
| 說明第 32、135 格兩眼開度 | 0.88、0.72 | 1.00、1.00 | — |

- [轉場驗證](path-check.json)涵蓋 42 個方向、1,976 個取樣點。關節與剛性區基準的最大誤差小於 0.027 原圖像素。固定頭部、單獨旋轉軀幹時，耳廓網格最大位移小於 0.001 px。耳朵仍隨頭部轉動。
- [動作關鍵格](cuff-check.json)共 5,076 次左右手量測，另有 [24 fps 續播](cuff-24fps-check.json)的 1,568 次轉場量測。最小袖口重疊 20 原圖像素，兩者均未測得裸臂從袖側穿出。
- [說明動作](explanation.json)抽查第 32、50、90、135、200、270 格均維持正常睜眼，另測說話中自然眨眼與手動接管。對話和連續插話兩支 MP4 音訊與前版相符，15 個符合門檻的自然停頓均在最後有聲格的 1–2 格後低於開度 0.25。另測[插話和再次回覆](dialogue-events.json)與[媒體控制](media-controls.json)。
- [肘尖數據](elbow-profile.json)的舉食指突出量由 9.5 增至 14.5 原圖像素，原畫為 12.5。托腮仍偏尖。舉食指肘緣的垂直平均差從 0.79 增至 4.48 原圖像素，約為舞台 2 px。上臂外緣仍較圓，部分明暗交界也可辨識。原版可查 [r22 肘部數據](../v2-anatomy/elbow-profile.json)。
- [匯出警告](warning-review.json)保留 186 筆，含圖層、邊界和極端參數等項目。桌面 Cubism 工具回讀、第二台實機、實體聲畫延遲及使用者複評仍待完成。

### 輕聲收口複測

對同一段低音量語音，負值為提早閉口，正值為延後閉口。下表為兩格之間的量測區間。

| 播放路徑 | [r22 錄影回查](sync-before.json) | [r23 實播](sync.json) |
|---|---:|---:|
| 對話 | −396 至 −365 ms | −20 至 +8 ms |
| 音檔播放器 | −373.5 至 −335.5 ms | +33 至 +63 ms |

r23 對話與播放器各測八段，校正後起音差絕對值最大 43 ms，量測區間內畫格間隔最大 68 ms。一般語句的收口區間介於 −29 至 +107 ms，播放器第一個合成脈衝的收口區間為 +151 至 +182 ms。首次冷啟動錄影遺漏前兩次閃光，已捨棄。新版測試在首次校正前增加五秒暖機，保留暖機錄影，依四個校正點之間的原始格和錄影格檢查掉格與間隔。

## 量測方式

[眼皮、耳廓和嘴型](marks.png)從兩版 MP4 解碼同一格。對話與連續插話的[停頓檢查](release-check.json)以每格 RMS ≥ 0.012 且其後五格低於門檻，找出尾音落點，排除插話。記錄其後嘴型參數首次低於 0.25 的位置。參數只是判讀線索。

[實播同步](sync.json)另用 Edge 錄製畫面和 Web Audio 輸出，依音訊與影像的時間戳判斷起音及結束。取四次閃光與短音的偏移中位數校正。releaseIntervalMs 是最後一格可見開口到下一格之間，相對最後一個超過音量門檻的 5 ms 視窗結束時間的區間。負值代表提前。這項量測不涵蓋實體螢幕和喇叭。

[袖型對照](support.png)以同一畫幅比較舉食指、托腮、手放胸前、攤掌。[可見寬度](support.json)取舉食指原圖座標 y = 1050、1083、1110 三條水平線測上袖，x = 1255、1266、1277 三條垂直線測腹前袖管。以輪廓中心間距平均後除以 2.2，換算為寬 700 px 的舞台。這包括軀幹遮擋，不能解讀為骨頭或肌肉尺寸。

[接縫色差](sleeve-join.json)以新版網格重算舊版與新版材質，取轉場裡屈肘不超過 105° 的布料交界兩側各 4 px，比較 RGB 各色頻絕對差的平均值。此量測不含軀幹遮擋及另外繪製的陰影和折線，深屈肘請看[肘部輪廓](elbow-profile.png)。

## 重建順序

在實驗室根目錄使用 PowerShell，沿用 [r22 所列的工具和素材](../v2-anatomy/README.md)。保留 r22 的成片與本機快照，先執行兩階段綁定，再打包。每一步確認成功後才往下執行。

```powershell
$py = (Resolve-Path ../../ai_voice_assistant/venv/Scripts/python.exe).Path
$env:LAB_URL='http://127.0.0.1:5187'
foreach ($stage in 'anatomy','legs') {
    wsl.exe -d Ubuntu-24.04 --user nobody --exec env PYTHONUNBUFFERED=1 PSD2LIVE_MCP_TIMEOUT=900 python3 -B "tools/rig-v2-$stage.py"
    if ($LASTEXITCODE) { throw $stage }
}
node tools/package-v2-anatomy.mjs
npm.cmd test
npm.cmd run build
& $py -B -X utf8 tools/bundle-v2-runtime.py
```

另開終端保持 `npm.cmd run dev` 運作。沿用 r22 錄影參數和 .cache 目錄，所有新版影片輸出至 `reports/v2-r23/`。先錄製該版所有影片再執行下列比較。聲畫測試單獨執行。

```powershell
node tools/check-v2-anatomy.mjs
node tools/check-v2-support.mjs
node tools/check-v2-elbows.mjs
node tools/check-v2-sleeve-join.mjs
node tools/check-v2-paths.mjs
node tools/check-v2-cuffs.mjs
$env:V2_ARM_TRACK='.cache/v2-all-frames/arm-track.json'
node tools/check-v2-cuffs.mjs
Remove-Item Env:V2_ARM_TRACK
& $py -B -X utf8 tools/check-v2-video.py
& $py -B -X utf8 tools/check-v2-dialogue-video.py
& $py -B -X utf8 tools/check-v2-dialogue-video.py --events
& $py -B -X utf8 tools/check-v2-release.py
node tools/record-v2-sync.mjs
& $py -B -X utf8 tools/check-v2-sync.py
node tools/build-v2-offline.mjs
& $py -B -X utf8 tools/bundle-v2-review.py
node tools/review-v2-marks.mjs
node tools/check-v2-stage.mjs
node tools/check-v2-recovery.mjs
$target = Join-Path $env:TEMP ('Sophia r23 ' + [guid]::NewGuid().ToString('N'))
Expand-Archive -LiteralPath reports/v2-r23/Sophia-r23-review.zip -DestinationPath $target
node tools/check-v2-offline.mjs $target
```
