# Sophia v2-r25 第四輪審片

[開始審片](review.html) · [12 條交握轉場慢播](clasp-12.mp4) · [第 248 格與原畫](marks.png) · [互動模型](Sophia.html) · [離線包](Sophia-r25-review.zip)

對應[上一輪標記](../../ACCEPTANCE.md#v2-r24-第三輪審片回查)。先看慢播前四秒，左邊是 r24，右邊是 r25。畫面左側的手是角色右手。兩版以同一格對齊，動作為半速，標記格特別停留 1.5 秒。這段無聲對照另附在本頁。要匯出分數與標記，請在審片頁按「交握手腕」，或按「收手入待機」從前面看起。

## 修改與取捨

- 沿用原始交握手型。只在 Hand01 及 CastHand01 的腕骨至掌根間調整網格，保留關節定位帶、指節及手指繪圖。手腕隨前臂轉向，袖口靠近掌根，減少腕部外側突出的折角。
- 保留肩高、上臂及前臂骨長與屈肘角度。把待機右上臂角度由 3.25° 改為 5.55°，前臂深度從 1 降到 0.9。袖口沿前臂移動，先翻過腕部再滑動，收手時按相反次序落定。共用袖子、描線及材質沿用 r24。肘部下緣和內側摺線仍比原畫平緩。
- [同格量測](clasp-check.json)對齊 r24、r25 的 700 px 舞台及原畫裁切區域。以影像上方為起點，量同一段外輪廓向下的高度差。這兩個數字描述線條走向，並非關節角度或手臂粗細。

| 第 248 格 | r24 | r25 | 原畫 |
|---|---:|---:|---:|
| 腕部下緣，x = 304 至 316 | 11 px | 4 px | 2.73 px |
| 肘部下緣，x = 205 至 245 | 12 px | 17 px | 26.37 px |

28 格待機的腕線落差由 10–11 px 降到 4–5 px，肘線由 12–13 px 變成 17 px。六次回待機及六次離開均有重測。全片 956 格的姿勢時間表與 r24 相同，其他 30 條轉場的 534 格手臂參數維持一致。

## 回歸檢查

- [42 條轉場](path-check.json)共 1,976 個取樣點，兩側定位最大誤差小於 0.027 原圖像素，手部沒有翻面或失去可見手型。[待機袖口中心](cuff-check.json)與手部重疊由 108 增到 132 原圖像素。另有 [24 fps 袖口](cuff-24fps-check.json)、[袖長](sleeve-24fps-check.json)、[掌寬](palm-24fps-check.json)和[接縫色差](sleeve-join.json)的量測結果。
- [交談與插話](dialogue-events.json)、[音檔控制](media-controls.json)、[視線與手臂網格](review-geometry.json)、[下半身](full-check.json)與 32 項單元測試通過。影片起音與收口見[成片檢查](release-check.json)。[即時聲畫同步](sync.json)以 Edge 的 Web Audio 搭配 MediaRecorder 測量。對話和播放器各測八次，校正後起音差分別為 −6.5 至 +34.5 ms 及 −4.5 至 +24.5 ms，負值表示嘴型先動。兩路停頓時都能閉嘴。
- [Cubism Runtime](governess-v2-cubism-runtime.zip)含 83 個檔案。[匯出警告](warning-review.json)仍有 186 筆，包括邊界、極端參數、圖層和解析度。[離線驗證](offline-check.json)涵蓋 Edge 和 Chrome 的五支影片、30 張原畫、標記匯出與互動模型。桌面編輯器回讀、第二台電腦及實體喇叭延遲未驗證。G5 等待使用者審片，尚未接入主程式。

## 本機重建

保留 .cache/v2-r24-snapshot 的原生工程、模型、reports/v2-r24/package-check.json 及 .cache/v2-all-frames 兩份 JSON。從實驗室根目錄執行，另開 PowerShell 保持本機 Vite 運作。

```powershell
$py = (Resolve-Path ../../ai_voice_assistant/venv/Scripts/python.exe).Path
$env:LAB_URL='http://127.0.0.1:5187'
wsl.exe -d Ubuntu-24.04 --user nobody --exec env PYTHONUNBUFFERED=1 PSD2LIVE_MCP_TIMEOUT=900 python3 -B tools/rig-v2-clasp.py
node tools/package-v2-anatomy.mjs
npm.cmd test
npm.cmd run build
& $py -B -X utf8 tools/bundle-v2-runtime.py
```

沿用 [r24 重建及檢查順序](../v2-r24/README.md#本機重建)，審片檔案輸出至 reports/v2-r25，解壓檔名為 Sophia-r25-review.zip。完成 all-42.mp4 後再執行下列命令。審片頁產生後執行 `node tools/review-v2-marks.mjs`。

```powershell
& $py -B -X utf8 tools/check-v2-clasp.py
node tools/review-v2-clasp.mjs
& $py -B -X utf8 tools/encode-v2-video.py .cache/r25-clasp-film reports/v2-r25/clasp-12.mp4 12
```
