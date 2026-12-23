# Sophia v2-r24 第三輪審片

[開啟審片頁](review.html) · [本輪逐格對照](marks.png) · [離線包](Sophia-r24-review.zip) · [互動模型](Sophia.html) · [上一輪意見](../../ACCEPTANCE.md#v2-r23-審片回查)

審片頁的「本輪回看」可直達上臂、起音、思考視線。空白鍵播放或暫停，左右鍵逐格比較。r23 的評分與標記仍對應舊版檔案。第三輪收到一筆[待機交握標記](../../ACCEPTANCE.md#v2-r24-第三輪審片回查)，可查看[第 248 格及原畫對照](review-idle.png)。六項評分和整合決定皆空白。這一版留在 G5 審片，未接入愛管家主程式。

## 同格對照

- [連續插話](events.mp4)第 53–58 格。屈肘時角色左上臂沿用 r22 的網格與形變。掃描 y = 475，外緣從 x = 506 收至 498，每格都與 r22 相同。前臂保留 r23 的袖厚、材質與肘部修正。舉食指的[腹前袖厚](support.png)是 72.42 px，原畫 72.58 px。代價是上臂靜態露出寬度回到 40.68 px，原畫 62.20 px。寬度包含軀幹遮擋，單位為 700 px 舞台像素。
- [思考與說明](explanation.mp4)第 32 格。ParamThoughtGaze 在 sending_1 生效，與眼球一起先於頭部轉動。畫面左、右虹膜中心分別向右移 6.06、9.01 個原圖像素。左右眼獨立眨眼、遮罩、下唇與其他六個主要姿勢都已檢查。保留共用臉部原畫，虹膜高光與眼型仍跟參考圖有些不同。
- 對話與逐格錄影改為讀取當下往前 1/24 秒的音訊，保留原有播放器和輕聲收口曲線。以相同音軌的 5 ms RMS 0.012 和嘴部 50 個暗像素作為[量測門檻](release-check.json)。正值表示開口晚於起音，影片每格約 41.7 ms。

| 連續插話 | r23 | r24 | r24 首個達標畫格 |
|---|---:|---:|---:|
| 第一次 | −10.0 ms | +31.7 ms | 64 |
| 第二次 | +15.0 ms | +15.0 ms | 174 |
| 第三次 | −26.7 ms | +56.7 ms | 307 |

兩支對話片的 15 個句尾均在檢查範圍內收口。連續插話第 84、85 格的嘴型開度為 0.55、0.49。這些是影片解碼結果，與即時播放分開列計。

## 即時播放及模型驗證

[Edge 即時同步](sync.json)使用 Web Audio 與畫面一起錄製，依四個閃光和提示音校正。對話八次起音差從 [r23](../v2-r23/sync.json) 的 −43 至 −14 ms 改為 −12 至 +33 ms，中位數從 −34 變為 +9 ms。三個提前值出現在合成脈衝。五段實際語句均晚 8 至 33 ms。播放器八次為 +2 至 +33 ms，兩路的停頓均閉口。對話輕聲收口為 +10 至 +40 ms，短句收口為 +111 至 +148 ms。播放器第一個合成脈衝收口為 +159 至 +190 ms。結果不含實體喇叭及顯示器延遲。

- [轉場](path-check.json)共 42 個方向、1,976 個取樣點，最大定位誤差小於 0.027 原圖像素。另取 24 fps 的 784 格轉場與七個主要姿勢，對三版 Cubism Core 匯出檔輸入相同手臂參數。[左上臂對 r22、另一上臂與四個前臂網格對 r23](review-geometry.json)的頂點最大差均為 0 px。
- [袖口](cuff-24fps-check.json)、[手掌](palm-24fps-check.json)、[袖長](sleeve-24fps-check.json)、[肘部色差](sleeve-join.json)、[下半身](full-check.json)和[插話](dialogue-events.json)通過既有檢查。45,316 對接縫取樣的 RGB 平均絕對差為 11.53。
- [Cubism Runtime](governess-v2-cubism-runtime.zip)含 83 個檔案。播放端需提供音訊與互動控制。[匯出警告](warning-review.json)仍有 186 筆，包括圖層、邊界、極端參數與解析度。桌面編輯器回讀、另一台實機與使用者質感驗收仍待完成。
- [離線解壓測試](offline-check.json)已在本機 Edge、Chrome 通過，包含五支影片、30 張參考圖、逐格跳轉、評分標記與匯出、插話和全身切換。另驗證[三種舞台寬度](stage-check.json)及[載入失敗復原](recovery.json)。

## 本機重建

在實驗室根目錄使用 PowerShell。沿用 [r22 錄影指令](../v2-anatomy/README.md)，影片輸出目錄改用 reports/v2-r24。保留 .cache/v2-r22-snapshot 和 .cache/v2-r23-snapshot，兩者是原生工程來源。上游 anatomy、legs 腳本仍供重建舊版，r24 直接從兩份完整工程合成。先啟動本機 Vite，逐步確認成功。

```powershell
$py = (Resolve-Path ../../ai_voice_assistant/venv/Scripts/python.exe).Path
$env:LAB_URL='http://127.0.0.1:5187'
wsl.exe -d Ubuntu-24.04 --user nobody --exec env PYTHONUNBUFFERED=1 PSD2LIVE_MCP_TIMEOUT=900 python3 -B tools/rig-v2-review.py
node tools/package-v2-anatomy.mjs
npm.cmd test
npm.cmd run build
& $py -B -X utf8 tools/bundle-v2-runtime.py
```

完成全部影片後，依 [r23 檢查順序](../v2-r23/README.md#重建順序)重測，將解壓檔名改為 reports/v2-r24/Sophia-r24-review.zip。另執行 `node tools/check-v2-review.mjs` 檢查原生模型。聲畫測試單獨執行。ZIP 驗證通過後，可用 `./tools/clear-v2-frames.ps1` 預覽可回收的逐格 PNG，加入 `-Remove` 才會刪除。保留 manifest.json 及 arm-track.json，若要重新編碼則先重錄對應影片。
