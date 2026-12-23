# G2 七姿勢原生模型

[開啟獨立預覽](http://127.0.0.1:5187/seven-poses.html) · [原生模型包](governess-cubism-runtime.zip) · [七姿勢對照](seven-endpoints.jpg) · [手腕、手肘局部放大](hand-detail.jpg)

每列圖由左至右為官方 Cubism SDK 畫面、原畫、兩者各半的疊圖。三欄使用同一個視窗與裁切座標。網頁可選 30 個來源影格、調整原畫透明度、暫停及試播音訊。點選手腕、拇指或眉毛可同步放大兩側的相同位置。鏡射勾選會翻轉兩個檢視窗，角色左右以未鏡射的原畫為準。[16 張不同原畫的五官疊圖](faces.jpg) · [靠耳袖口與靠胸手腕](cuff-and-chest.jpg) · [三個動作循環的局部連拍](native-loop-detail.jpg)

模型包解壓後以 `original.model3.json` 開啟。它引用一份 moc3、材質、動作、表情與參數顯示資訊。`Gesture_` 開頭的七組 motion 只控制身體。`Reference_` 開頭的 30 組 motion 另外設定臉部，相同來源影格共用 motion 檔。播放音訊時可獨立控制 `ParamMouthOpenY`。

托腮與舉食指的 06，以及靠胸的 10，共用角色左拳 ArtMesh。三個姿勢各自調整左拳藏入袖口及右肘下方的位置。左右肩、肘、腕可分開微調。舉食指姿勢另有局部彎指控制，其他手型的指節以各自的原畫姿勢呈現。下拉選單直接定位端點，七姿勢間的 42 條連續轉場另列 G3。

## 重現檢查

在實驗室執行 `npm.cmd run dev`，另開 PowerShell 執行 `node tools/check-seven-poses.mjs`。可透過 `LAB_URL` 指定其他本機 preview port。接著用專案 Python 執行 `tools/review-seven-poses.py --verify-runtime`，從 SDK 的透明畫面建立三欄疊圖，解壓模型包並以包內檔案重跑播放測試。[SDK 量測](sdk-check.json) · [三個姿勢的角色左袖外緣量測](left-sleeve-edge.json)

左右臂各七個位置可獨立指定。49 種配對的檢查範圍是各側部件顯示正確、軀幹固定。224 組肩或肘控制取樣比較實際手部 ArtMesh 各頂點間的距離，並測量另一側的位移。這兩項數據可查出換件串動、手部異常拉伸；不同手勢相交時的前後遮擋仍須看畫面。

三張既有的臉部基準保留原參數，其餘 13 張不同原畫在固定臉部區域比對 RGB 平均絕對差，調整小角度轉頭、俯仰、側傾、視線及部分嘴型。明暗、原畫筆觸、頭型與嘴部輪廓仍會造成差異。[參數與每張原畫的擬合結果](../../../design/seven-pose-face-fit.json)

## 本版實測與目視差異

本版重新解壓 37 個模型資源後，30 個來源影格均只出現指定的兩個手部 ArtMesh。224 次肩肘取樣的最大手部頂點間距變化為 0.399 原圖像素以內，另一側位移為零。20 個 v11 臉部網格在三組頭部、眼睛、嘴型組合的頂點與透明度差均為零。音檔播放時嘴部有反應，暫停及靜音會閉嘴。[模型包驗證與 SHA-256](package-check.json)

目視仍可辨認三處差異。靠胸的手腕內側有一小段深色輪廓被藍袖蓋過，靠耳收音時垂手腕部比原畫細，閉眼托腮的嘴角與頭部俯角仍有差距。最後一項可在 `sending_5` 疊圖辨認。完整 G2 質感仍待驗收。[袖口放大](cuff-and-chest.jpg) · [臉部放大](faces.jpg) · [固定臉部區域的色差](face-rgb-error.json)

## 製作來源

1. 在實驗室用專案 Python 執行 `tools/prepare-seven-poses.py`，由共用軀幹與原畫局部備好 PNG。
2. 從此目錄在已配置的 Ubuntu WSL 執行 `python3 -B tools/rig-seven-poses.py`。它建立可編輯的 PSD2Live 工程，結束編輯程序後另起程序重開並匯出。
3. 回到 Windows 執行 `node tools/package-seven-poses.mjs`，寫入標準 motion 及模型索引，再執行 `npm.cmd run build`。

[可編輯工程](../../../authoring/seven-poses/governess-seven-poses.psd2live) · [Cubism 模型索引](../../../models/seven-poses/original.model3.json) · [匯出器讀回警告](../../../models/seven-poses/export-warnings.json)

官方桌面 Cubism Viewer (for OW) 的開檔與目視結果仍待補記。PSD2Live 對部分 CMO3 網格邊界有讀回警告，需在 Cubism Editor 確認後，才能將 CMO3 視為已驗證的編輯交付物。
