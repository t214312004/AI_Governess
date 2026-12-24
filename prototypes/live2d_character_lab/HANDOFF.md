# 愛管家（Sophia）Live2D 模型接手交接書

## 2026-12-24 · v3-r7 實心手肘與連續極座標黑線外框＋原圖級 Hand07 重繪＋雙側上臂圓潤外弧（已安裝至主程式）

- **目前活躍版本為 `v3-r7`**（針對 `v3-r6` 逐圖 5 處標註回饋逐一徹底根治）：
- **1. 消除彎肘半透明透色與缺邊（`speaking_1` 178° 彎肘 & `idle->coll` ~95° 中途彎肘）**：
  - 於 `tools/prepare-v3-parts.py` 刪除 `ForearmSide` 上帽的 22 px 透明淡出（`rim_inner_soft`），改為全程實心不透明（`alpha = 255` 至 `CAP_R - 0.5` 配 2 px AA），徹底根除彎肘時後方粉紅手掌或白色背景透出布面的問題；同時在 `bake-v3-sleeves.mjs` 將帽緣額外壓暗柔化至 `0.10` 以維持直臂無接縫。
  - 以與 `ForearmSide` 相同的連續 SDF 距離場生成無鋸齒 `2.70 px` 炭黑弧線 `ElbowInk`（`-180°..-104°`）與 `ElbowTip`（`-120°..+4°`），並於 `tools/rig-v3-anatomy.py` 的 `finish_contours()` 導入**極座標隨彎角展開（`phi_end = bend - 180° + 5°`）**與 `72° -> 88°` 提早顯現曲線：90°–115° 彎肘時外框 100% 飽滿圓潤且精準停於上臂邊界（不切入布面），178° 折肘時展開至 `+3°` 與前臂內側線無縫相接，零斷線。
- **2. 修復待機直臂內側邊界黑線缺口（`Straight Elbow`）**：
  - 刪除 `prepare-v3-parts.py` 中 `inner_taper_w` 對 `y = CAP_R..CAP_R + 26` 內側黑線的誤刪，僅保留 `yyf < CAP_R` 圓帽內側描線清除，恢復 100% 連續無缺口的直臂內側炭黑外框。
- **3. 重繪 `hot_listen_1` 畫面右側背面手（`Hand07`）**：
  - 參照原圖 `hot_listen_1.png` 專用重繪 `832×1248` 獨立 3/4 背面左腕手 `raw-hand-07-v7.jpg`（移除舊版外翻突出拇指塊、爪狀手指與 `1.85 px` 淡棕細線），校正 `-2.8°` 筆直手腕並提取為均勻炭黑描線（`3.32 px`、`[21, 11, 11]`）與一致膚色（`[250, 218, 203]`），同步歸零 `PALM_BIND`/`SKIN_CENTER` 並校準 `FLEX["Hand07"]`，使 `hot_listen_1` 雙手合握幾乎與原圖無異。
- **4. 雙側上臂外側邊界圓潤外弧（左右手對稱修正）**：
  - 於 `tools/rig-v3-anatomy.py` 的 `shoulder()` 移除舊版 `UpperArmL` 內削項，並對左右上臂對稱施加平滑外凸曲線 `out_sign * 13.0 * outer_side * sin(pi * u)^0.72`，消除兩側上臂過於削直的觀感且絕不產生過凸腫塊。
- **品管證據**：
  - 五大姿勢原圖像素差圖、三方比較與 14 秒 30 FPS 實機錄影：`reports/v3-r7/forensic/`（`diagnose-arms-after.png`、`forensic-v2-vs-v3r7-vs-gt.png`、`v3-r7-live-audit.mp4`、`sending-eye-closeup.mp4`）。
  - Stage 3 官方 Cubism Web SDK 5-r.5 圖表：`reports/v3-r7/stage3-qa/`（`closeups-v3.png`、`transitions-key-v3.png`、`endpoints-v3.png`、`physics-sway-v3.png`、`qa-metrics.json`）。

---

## 2026-12-24 · v3-r6 綜合 v3-r4 圓潤手肘與 v3-r5 自然皺摺／合身袖口＋肩膀無縫對齊＋舉手過胸後翻轉節奏（已由 v3-r7 取代）

- **目前活躍版本為 `v3-r6`**（針對 `v3-r5` 逐圖 7 處標註回饋一次收斂到位）：
- **1. 上臂自然外弧＋圓潤無縫手肘（綜合 `v3-r4` 手肘優點與 `v3-r5` 皺摺／袖口優點）**：
  - 於 `tools/prepare-v3-parts.py` 與 `tools/rig-v3-anatomy.py` 恢復上臂柔和外凸弧度（`0.064 * arc`），消除上臂削直感。
  - 將 `UpperArm` 下肘帽與 `ForearmSide` 上肘帽恢復滿圓半徑 `CAP_R = 69 px`（`sleeve_profile` 微調為 `0.020 + 0.055 * bulge`），根除 `v3-r5` 橢圓窄肘造成的尖細手肘與外框缺口；肘下仍優雅收往 `v3-r5` 的統一合身袖口。
  - 於肘部重疊區 `±55 px` 將上下臂布面收斂至同一條天藍→紫藍水平漸層（保留上臂／前臂中段的繪製布面微皺摺），並將 `ForearmSide` 上內緣描線平滑漸隱、柔化 `ElbowFold` 內折線，徹底消除 90° 彎肘與待機肘的兩圖接痕。
- **2. 肩膀無縫對齊**：
  - 飽滿 `UpperArm` 上肩帽弧線（`1 - t^2.45`）並將 `speaking_1/3/7` 與 `sending_1` 的 `sy` 自 `25–26` 拉回 `10–12`，消除肩線落差。
- **3. 延後畫面左手舉起翻轉 180° 至超過胸部高度**：
  - 修改 `viewer/v2-motion.mjs`（同步更新 `tests/v2-motion.test.mjs` 35/35 通過）：從待機合掌（`Hand01`）舉手至 `collecting_1` / `speaking_1` / `speaking_7` 時維持手背朝外直到通過胸部高度（`swapR = 0.68`，`t <= 0.50` 皆維持 `Hand01`），再經 `Hand14`（直立微轉）→ `Hand13`／`Hand15` 於胸上自然翻轉朝外；放下時則對稱於高處先收轉再落回腰前。
- **品管證據**：
  - 四組重點原圖差圖、三方比較、3 倍特寫與 20 格轉場：`reports/v3-r6/forensic/`（`diagnose-arms-after.png`、`forensic-v2-vs-v3r6-vs-gt.png`、`v3-r6-live-audit.mp4`）與 `reports/v3-r6/stage3-qa/`（`closeups-v3.png`、`transitions-key-v3.png`、`endpoints-v3.png`）。

---

## 2026-12-23 · v3-r5 自然布面皺摺雙袖＋全姿勢統一合身袖口＋原圖級 Hand01/Hand04 重繪與待機握腕校準（已由 v3-r6 取代）

- **目前活躍版本為 `v3-r5`**（保留 `v3-r4` 全部去腫塊、無縫肘部與 `refine_eye_blink` 閉眼骨架／節奏升級，並針對 `v3-r4` 檢視回饋完成 4 項高精細度原圖對齊精修）：
- **1. `idle_listen_1` 畫面左手（`Hand01`）原圖級重繪＋自然覆握畫面右手腕**：
  - 根因：舊版 `Hand01.png` 輪廓偏方硬且缺拇指輪廓，加上 `rig-v3-anatomy.py` 中 `PALM_BIND["Hand01"]` 遺留 `shift = -34 px` 將手掌往袖口回縮，使左手無法覆握住右手腕。
  - 修正：參照原圖 `idle_listen_1.png` 專用重繪 `832×1248` 近景 `raw-hand-01-v5.jpg`（含柔圓指節、四指微捲與右側拇指弧度），以 `-8.4°` 校正筆直手腕並 3× Lanczos 提取（膚色 `[250, 218, 204]`、描線 `2.77 px`）；移除 `-34 px` 回縮偏移，並將 `idle_listen_1` 姿勢校準至畫面左手自然覆握畫面右手腕與袖口交界。
- **2. 左右上臂與前臂（`UpperArmR/L`、`ForearmSideR/L`）自然合身布面層次與微皺摺**：
  - 根因：`v3-r4` 袖子過於直筒平滑，且 `bake-v3-sleeves.mjs` 舊版程式碼覆寫了 84%–94% 藍袖像素成單一平塗色，抹除了布料層次。
  - 修正：重新繪製含柔和紫藍內側陰影與細緻布面微皺摺之 `raw-upper-arm-v5.jpg` 與 `raw-forearm-side-v5.jpg`，以 1D 高斯平滑 `normalize_sleeve_taper()` 保留優雅微收腰輪廓與零鋸齒描線，並移除 `bake-v3-sleeves.mjs` 的平塗覆寫層以 100% 呈現繪製皺摺與光影；於 `rig-v3-anatomy.py` 恢復柔和的 `0.038 * arc` 外套垂墜。
- **3. `speaking_3` / `speaking_7` 畫面左袖口收斂＋全姿勢袖口外觀統一**：
  - 根因：`rig-v3-anatomy.py` 的 `right_sleeve()` 在 `opening=True` 時把袖口橫向撐寬 `+26.5%`、邊緣下扯 `+30 px` 形成喇叭口，且舊版背面內襯 `ForearmOpenBackR.png` 兩側帶尖角。
  - 修正：將開袖變形大幅收斂為自然微透視（`dx += 0.045 * x * flare`、`dy += 9 * (x/58)^2`），並於 `prepare-v3-parts.py` 以 `build_consistent_open_cuff_back()` 依 `ForearmSideR` 同寬同色同線寬重製圓潤無尖角之 `ForearmOpenBackR.png`，使全部 7 組標準姿勢呈現一致的合身米白針織袖口。
- **4. `collecting_1` 畫面右手（`Hand04`）原圖級重繪與垂臂對齊**：
  - 參照原圖 `collecting_1.png` 專用重繪 `832×1248` 近景 `raw-hand-04-v5.jpg`（圓弧拇指、細緻虎口縫隙與自然垂放層次五指，膚色 `[250, 219, 204]`、描線 `2.72 px`），並移除舊版 `PALM_BIND`/`SKIN_CENTER` 偏移與微調垂臂位置至與原圖重合。
- **品管證據**：
  - 四大重點前後與原圖像素差圖：`reports/v3-r5/forensic/diagnose-arms-after.png`、`forensic-v2-vs-v3r5-vs-gt.png`。
  - 14 秒五狀態 30 FPS 實機錄影：`reports/v3-r5/forensic/v3-r5-live-audit.mp4`。
  - Stage 3 官方 Cubism Web SDK 5-r.5 圖表：`reports/v3-r5/stage3-qa/`（`endpoints-v3.png`、`closeups-v3.png`、`transitions-key-v3.png`、`physics-sway-v3.png`、`qa-metrics.json`）。

---

## 2026-12-23 · v3-r4 雙袖重繪去腫塊與對接無縫化＋SENDING 閉眼骨架與節奏全面重製（已由 v3-r5 取代）

- **目前活躍版本為 `v3-r4`**（針對 `v3-r3` 實機檢視發現的三項具體瑕疵逐一根除：畫面右上臂外凸、待機肘部腫脹與接縫／右下臂過長、以及 `SENDING` 慢速閉眼不自然）。
- **1. `speaking_3` / `speaking_7` 畫面右上臂（`UpperArmL`）異常粗大與外凸根治**：
  - 根因：`tools/rig-v3-anatomy.py` 遺留於手肘彎折 `80°..94°` 時將 `UpperArmL` 外緣額外膨脹 `+35 px` 的邏輯，疊加 `arc/flare` 與過大肩部偏移造成上臂明顯凸出。
  - 修正：刪除遺留 `+35 px` 上臂膨脹並大幅收斂 `arc/flare` 與 `sleeve_profile()`；重繪兩張乾淨無硬折線之專用 `832×1248` 外套袖子（`raw-upper-arm-v4.jpg`、`raw-forearm-side-v4.jpg`），並將 `speaking_3`/`speaking_7` 畫面右臂微調貼合原圖自然肩袖輪廓（`diagnose-arms-after.png` 零紅色外凸）。
- **2. `idle_listen_1` 肘部腫脹、上下臂接縫與畫面右下臂（`ForearmSideL`）比例失衡根治**：
  - 根因：`sleeve_profile()` 膨脹手肘圓帽達 `+24.6%`，舊袖子有高反差斜折紋在未柔化圓帽邊界撞線，且舊設定左／右前臂 `forearm_depth` 嚴重不對稱（`L=0.02` vs `R=0.90`）導致畫面右下臂比原圖垂低 `104 px`。
  - 修正：以 `build_sleek_sleeves_v4()` 統一新袖天藍外套色（`[190, 219..220, 232]`）、米白袖口（`[253, 236, 220]`）與描線粗細（`2.75–2.99 px`），上帽內側做 18px 平滑融邊，重作只作用在上肘內折之柔和 `ElbowShadeL.png` 並調柔 `bake-v3-sleeves.mjs` 人工帽緣壓暗；同時將 `idle_listen_1` 雙臂調整為對稱人體比例（`R: upper_deg=6.6, elbow_deg=-67.0, forearm_depth=0.58`; `L: upper_deg=-6.6, elbow_deg=67.5, forearm_depth=0.46`），肘部纖細、上下臂完全無接縫、雙袖口與合掌位置對稱自然。
- **3. `SENDING` 閉眼「過程長相＋速度」雙重根治**：
  - 根因診斷（見 `reports/v3-r4/forensic/diagnose-sending-eyes.png` 與 `eye-open-sweep.png`）：
    1. **骨架幾何問題**：`polish-v11` 的 `SharedLidL/R` 變形器在閉眼時將開眼上睫毛整片垂直壓扁至 `0.025`，導致 `EyeOpen = 0.12..0.30` 時上睫毛細成 `1.5–2 px` 細線，同時閉眼睫毛也被壓成 `2.3 px`、白鞏膜（`ArtMeshFaceDetail8/9`）卻在 `0.02` 就跳滿不透明度，形成「無睫毛白縫」怪象。
    2. **速度與視線問題**：舊版 `sending_1` 維持仰視（`ParamEyeBallY = +0.14`）並以緩慢 550ms/800ms 五次 S 曲線拉長停留在怪異半閉區間的時間。
  - 雙管齊下修正：
    - 在 `tools/rig-v3-legs.py` 新增 `refine_eye_blink()`（以 `ArtMeshEyewhite` 上緣無因次精準鎖定睫毛下緣零縫隙、僅在局部空間補償上睫毛厚度，並消除開／閉睫毛交疊重影、延後鞏膜開啟至 `0.13..0.22`），使 `EyeOpen = 1.00 → 0.00` 每一階（包含慢動作逐格檢視）皆維持豐盈自然睫毛。
    - 在 `viewer/v2-motion.mjs` 與 `viewer/v2-session.ts` 新增 `contemplateBlend(seconds)`（並更新 `Contemplate` 動作檔與單元測試 `35/35`）：先自然低垂視線（`ParamEyeBallY -= 0.42`）、再以重力加速人類閉眼曲線 `1 - u^2.15`（`150 ms` 閉眼 / `180 ms` 張眼）與從容點頭節奏（`700–800 ms`）自然銜接。
- **品管證據**：
  - 前後手臂輪廓差圖與 `EyeOpen` 逐階特寫：`reports/v3-r4/forensic/`（`diagnose-arms.png` vs `diagnose-arms-after.png`、`eye-open-sweep.png`、`forensic-v2-vs-v3r4-vs-gt.png`）。
  - 動態實拍 MP4 檢核：`reports/v3-r4/forensic/sending-eyes-closeup.mp4`（30 FPS 近景閉眼全過程）與 `reports/v3-r4/forensic/v3-r4-live-audit.mp4`（14 秒 30 FPS 五狀態實機）。
  - Stage 3 官方 Cubism Web SDK 5-r.5 圖表：`reports/v3-r4/stage3-qa/`（`endpoints-v3.png`、`closeups-v3.png`、`transitions-key-v3.png`、`physics-sway-v3.png`、`qa-metrics.json`）。

---

## 2026-12-23 · v3-r3 五張過渡手專用高解析重繪＋全角色膚色／衣色／描線一致性精修（已由 v3-r4 取代）

- **目前活躍版本為 `v3-r3`**（基於 `v3-r2` 全面重繪 5 張專用 `832×1248` 近景過渡手並完成全角色定量膚色／衣色／邊界黑線粗細統一校準）。
- **5 張過渡手部原圖級重繪（`authoring/v2-anatomy/raw/v3/raw-hand-{13,14,15,16,17L}-v3.jpg`）**：
  - 捨棄舊版從全身圖裁切放大之過渡手，改以純白底 `832×1248` 單手近景專用規格重繪 `Hand13`（微傾攤掌）、`Hand14`（垂直張掌）、`Hand15`（四指橫向並列自然半彎）、`Hand16`（四指橫向並列柔握半拳）、`Hand17L`（左手垂落半彎），並以 2× Lanczos 降採樣提取（零放大模糊、零白點鋸齒、零人工接腕）。
  - 4 張右手（`Hand13`–`Hand16`）共用完全一致的縮放倍率（`80/168 = 0.4762`），轉場時手腕寬（`79–80 px`）與掌寬（`153–160 px`）完全穩定不跳動。
- **全角色定量一致性校準（`reports/v3-r3/stage1-qa/consistency-audit-v3r3.json`）**：
  - **膚色一致**：將 `Hand04` 與 5 張新重繪手從偏暖黃 `[255, 228, 209]` 統一校準至原畫手部標準 `[250, 219..220, 204..205]`（與 `Hand08`/`Hand09`/`Hand11` 誤差 `≤ 1 RGB`）。
  - **邊界黑線與內折線粗細／色相一致**：將 `Hand04` 與 `Hand13`–`Hand17L` 紅褐細線統一深黑化並以 SDF 平滑校準至 `2.55–2.62 px`、`RGB [20..21, 11..12, 11..12]`，與 `Hand11`/`Hand12`（`2.47–2.58 px`）、`UpperArm`/`ForearmSide`（`2.63–2.70 px`）及 `Torso`（`[22, 15, 16]`）無縫一致。
  - **衣服顏色一致**：天藍外套（`RGB 188–192, 219, 232–233` vs 原畫 `[189, 216, 232]`）與米白滾邊／袖口／洋裝（`RGB 251–254, 234–237, 219–221` vs 原畫 `[252, 236, 220]`）全件誤差 `≤ 3 RGB`。
- **品管證據**：
  - Stage 1 手部線條與全角色一致性稽核：`reports/v3-r3/stage1-qa/`（`hands-lineart-compare-v3r3.png`、`consistency-audit-v3r3.json`）。
  - GT / `v2-r25` / `v3-r3` 高倍對照圖與 14 秒 30 FPS 實機多狀態影片：`reports/v3-r3/forensic/`（`forensic-v2-vs-v3r3-vs-gt.png`、`v3-r3-live-audit.mp4`）。
  - Stage 3 官方 Cubism Web SDK 5-r.5 實拍品管圖表：`reports/v3-r3/stage3-qa/`（`endpoints-v3.png`、`closeups-v3.png`、`transitions-key-v3.png`、`physics-sway-v3.png`、`qa-metrics.json`）。

---

## 2026-12-23 · v3-r2 商用級畫質精修（已由 v3-r3 取代）

- **目前活躍版本為 `v3-r2`**（保留 `v3-r1` 的全部拆層物理、解剖正確過渡手、60 FPS 五狀態演出與 `ArtMeshFace` 671 頂點拓撲，並逐項修正所有 `v3-r1` 視覺退步；舊版 `v2-r25` 完整備份仍保存於 `.cache/v2-r25-backup/`）。
- **逐項根除 `v3-r1` 退步並補齊商用級精度**：
  - **上下手臂、袖口與身體畫質恢復 100% 原生高解析度**：捨棄 `v3-r1` 從全身 A-pose 放大 3–7 倍的 48px 模糊袖子，完整還原專用高解析單件素材（`Torso 675×1185`、`UpperArmR/L`、`ForearmSideR/L`、`ForearmOpenFrontR/BackR`、`ElbowInk/Tip/Fold/ShadeL`、`Hand01..12`、`MouthThink/Mask`），並新增多圖集動態烘焙工具 `tools/bake-v3-sleeves.mjs`，於 `original.4096/sleeve-light-00.png` 烘焙平滑上下袖布料光影與 `ElbowShadeL` 肘部陰影，徹底消除鋸齒黑線、袖口模糊與垂臂「蘑菇肘」。
  - **下巴輪廓、頸部、雙耳與髮絲 2236×2024 原圖級精拆**：以無眉無眼之 `v11` (`SharedSkinContinuous-hair-v11.png`) 連通膚色區（含外耳種子）進行精準遮罩分割，保留 100% 銳利下巴深色描線（`y=528..532`）、原生頸部光影與鎖骨、雙耳歸位至 `SharedSkinV2`、原生抗鋸齒髮際線與外輪廓，完全消除下巴線消失、殘留假眉、耳部漏粉與髮尾雜點。
  - **過渡手部 `Hand13`–`Hand17L` 向量級描線重建與單調手勢弧線**：以 4× Kramer-Bruckner 無振鈴形態學衝擊濾波器（PDE Shock Filter）＋2× 平滑有號距離場（SDF）重塑統一 `~3.0 px` `#221416` 均勻動漫描線與乾淨手腕延伸段，完全消除深色背景上的白點鋸齒邊、手腕縱線與指尖交叉；將 `speaking_3 ↔ speaking_7` 橋接改為 100% 單調手腕旋轉弧線 `4 ↔ 7(Hand14) ↔ 6(Hand13) ↔ 5`。
  - **動作與物理細修**：`viewer/v2-motion.mjs` 加入 `SENDING（閉眼）→ SPEAKING` 甦醒張眼曲線（`ease(t, 0.0, 0.22)`），消除抬手初期半閉眼遲滯；`tools/rig-v3-anatomy.py` 與 `viewer/v2-physics.mjs` 收斂髮絲／耳環擺幅與阻尼，確保晃動自然且無分層縫隙。
- **嚴謹視覺與動態影片品管證據**：
  - Stage 1 拆層與手部描線對照：`reports/v3-r2/stage1-qa/`（`head-decomposition-v3r2.png`、`hands-lineart-compare-v3r2.png`）。
  - 高倍率 GT / `v2-r25` / `v3-r2` 三方對照圖與 14 秒 30 FPS 實機多狀態影片：`reports/v3-r2/forensic/`（`forensic-v2-vs-v3r2-vs-gt.png`、`v3-r2-live-audit.mp4`），對照舊版問題檔 `reports/v3-r1/forensic/`。
  - Stage 3 官方 Cubism Web SDK 5-r.5 實拍品管圖表：`reports/v3-r2/stage3-qa/`（`endpoints-v3.png`、`closeups-v3.png`、`transitions-key-v3.png`、`physics-sway-v3.png`、`qa-metrics.json`）；`nanErrors: []`、`consoleErrors: []`。
  - 完整性與回歸驗證：`.\live2d\install.cmd --verify` 通過（24 檔、`manifestSHA256 = 46fdefee20d9c8973253af48f2b07b2363984dc8d70b5ba2eaa7243eb8b9748c`），實驗室 `npm.cmd test` 34/34 通過、`npm.cmd run build` 通過、主程式 `tests/test_live2d.py` 16/16 通過、`pre_git_audit.ps1` `[OK]`。
  - 重建管線：`tools/prepare-v3-parts.py` → WSL2 `tools/rig-v3-anatomy.py` → `node tools/pack-v3-legs.mjs` → WSL2 `tools/rig-v3-legs.py` → `node tools/bake-v3-sleeves.mjs` → `node tools/package-v2-anatomy.mjs` → `node tools/render-v3-qa.mjs` → `node tools/forensic-audit.mjs` → `npm.cmd run build:session`。

---

## 2026-12-22 · v3-r1 全面質感升級（已由 v3-r2 取代）

- **目前活躍版本為 `v3-r1`**（取代 `v2-r25`，舊版完整備份於 `.cache/v2-r25-backup/`）。
- **頭部／頭髮／頸部／耳環拆層與次級彈簧物理**：
  - `ArtMeshFace` 完整保留 v11 既核准的 671 頂點臉部拓撲與五官關鍵形（`SharedSkinV2.png` 無眼無眉無嘴乾淨膚底），透過 PRIO 4-byte float32 `draw_order` 精準修補至 `20`，建立物理正確的前後層序：`Legs 0..2 → UpperArm 3..4 → HairBack 5 → Neck 6 → Torso 8 → SkirtHem 9 → Cast 10 → ArtMeshFace 20 → Eyes/Brows/Mouth 30..62 → Earrings 63 → HairSideL/R 64..65 → ListeningEar 66 → HairFront 68 → Forearms/Hands 874..889`。
  - 新增 `ParamHairSideL`、`ParamHairSideR`、`ParamEarringSwing`，重用 v11 既有 `ParamHairFront`、`ParamHairBack`；所有髮片／耳環／頸部變形皆於 root 畫布像素空間先完成再 `bind(..., space="canvas")`，完全消除 Warp Deformer 本地座標拉絲問題。
- **漸縮插畫級袖口與 16 組解剖正確手部**：
  - `UpperArmR/L`、`ForearmSideR/L` 取自無遮擋下袖母圖並保留 `#1C1518` 描線與天藍賽璐璐光影；右前臂維持連續袖口變形（無鬼影交疊）。
  - 右手擴充至 10 款（`Hand01,03,05,08,09,11,13,14,15,16`）、左手擴充至 6 款（`Hand02,04,07,10,12,17L`），以解剖驗證的 `Hand13`–`Hand17L` 取代舊版畸形過渡手，停用破壞性 2D 壓縮（`viewer/v2-finger-curl.mjs` 改為 no-op），並於 `viewer/v2-motion.mjs` 上線新橋接路徑且限制 `Flex <= 0.45`。
- **60 FPS 演出與純 JS 彈簧物理**：
  - 新增 `viewer/v2-physics.mjs`（2 階阻尼彈簧擺動，驅動 5 個髮絲／耳環次級參數）。
  - `viewer/v2-session.ts` 升級至 60 FPS，並強化五狀態演出（`IDLE_LISTEN` 含 `altFace` 輕瞥、`COLLECTING` 傾聽微擺、`SENDING` 週期 `thinkFace`／`sending_5` 閉眼點頭思考、`SPEAKING` RMS 對嘴＋嘴寬／微笑連動與微點頭、`HOT_LISTEN` 專注視線變化）。
- **視覺品管與安裝驗證**：
  - 官方 Cubism Web SDK 5-r.5 實拍品管圖表位於 `reports/v3-r1/stage3-qa/`（`endpoints-v3.png`、`closeups-v3.png`、`transitions-key-v3.png`、`physics-sway-v3.png`、`qa-metrics.json`）；`nanErrors: []`、`consoleErrors: []`。
  - Stage 1 拆層品管圖表位於 `reports/v3-r1/stage1-qa/`。
  - 建置與完整性驗證：`.\live2d\install.cmd --verify` 通過（24 檔、`manifestSHA256 = 18772b2291ae47bf67b40fe86dc6ad551376a04038daa361d5c952a7dcdce561`），實驗室 `npm.cmd test` 33/33 通過、`npm.cmd run build` 通過、主程式 `tests/test_live2d.py` 16/16 通過、`pre_git_audit.ps1` `[OK]`。
  - 重建管線：`tools/prepare-v3-parts.py` → WSL2 `tools/rig-v3-anatomy.py` → `node tools/pack-v3-legs.mjs` → WSL2 `tools/rig-v3-legs.py`（內建 `-Xmx6g` 匯出與 `ArtMeshFace` `draw_order` 修補）→ `node tools/package-v2-anatomy.mjs`（保留原生圖集 `texture_00..02.png`）→ `node tools/render-v3-qa.mjs` → `npm.cmd run build:session`。

---

## 2026-12-21 · 結案與清理

- Sophia r25.04 原始碼交付已完成：GitHub main 為 54469d7bf308bf364acbe887a47d1a8baea2a94d。雲端乾淨 clone 核對角色、建置檔及公開 npm 依賴；Windows 另從 GitHub 乾淨 clone，依 SOP 安裝及實測五狀態、全螢幕、白板、回退。完整回歸 1,406 通過、43 項選配跳過。
- 已永久刪除確認可丟棄的 21,704 個檔案，合計 3,278,710,672 bytes：12,173 份已逐一核對保留副本雜湊的隔離檔、拋棄式測試複本及快取、四份本機審查投影、可重建的實驗室 dist。下方「未發布」「仍可從隔離區還原」及投影位置為交接當時狀態，不再適用。需使用實驗室 dist 的工具先在實驗室目錄執行 npm run build。
- 清理後重新核對 71 個重建輸入、31 張原畫／背景 PNG、三份模型匯出檔、63 個維護備份，以及已安裝的 24 個 runtime 檔、manifest 和背景。保留編輯工程、分層素材、歷史回退所需的來源、可重製工具和必要驗收基準。未動其他工作或使用者資料。
- 這是原始碼交付結案，並非完整商用認證。最終版整合長跑的資源趨勢、實體喇叭與麥克風插話、可重新散布的 Windows 安裝包授權，沒有在本次結案驗收通過。

詳見 [本機維護與刪除紀錄](../../live2d/local-review/MAINTENANCE.md)。

最後更新為 **2026-12-21**。每次收到新標記、完成修正或更新驗收結果時，同步更新本交接書。

目前是 **v2-r25，使用者已同意開始整合，已接入本機主程式**。[整合與回退](../../ai_voice_assistant/ui/README.md#live2d-角色) · [第 248 格對照](reports/v2-r25/marks.png) · [審片頁](reports/v2-r25/review.html) · [驗證與重建](reports/v2-r25/README.md) · [離線包](reports/v2-r25/Sophia-r25-review.zip)。整合決定沒有代填第四輪分數，商用驗收仍需另外確認。

### 第四階段 · Git 與 Windows 最終本機候選

[本機審查入口](../../live2d/local-review/README.md) · [精選補丁](../../live2d/local-review/candidate.patch) · [38 個路徑](../../live2d/local-review/allowlist.json) · [讀者安裝](../../live2d/README.md) · [編輯與復原](../../live2d/local-review/MAINTENANCE.md)。JiaHong 已確認 Sophia 為原創角色，六檔供本專案使用。以 HEAD 7d2682a 為基底，32 個文字變更與 6 個素材在獨立本機候選內。原工作區 index 未動，未提交、推送、開 PR 或發布。不要整份加入共用工作區的未提交檔。

**ASR 啟動修正已納入本機候選**。[相對前版的 5 檔差異](../../live2d/local-review/asr-only.diff) · [完整 pytest](../../live2d/local-review/full-suite.json) · [封鎖情境 A/B](../../live2d/local-review/policy-probe.json) · [最終核對](../../live2d/local-review/final-check.json)。文字模式延後載入語音元件。VAD 或本地辨識遇到可辨識的 Windows 政策封鎖時，本次使用文字輸入並提示原因，保留語音輸出與原設定。Python 3.14.4 乾淨基底 1,384 項通過，候選 1,406 項通過，各有相同的 43 項 opt-in 跳過。此機未重現實際政策封鎖，模擬 ctranslate2._ext 拒載時原基底收集 exit 2、候選 exit 0。原生視窗另驗提示、麥克風鎖定與輸出設定。最終投影為 assembled-final，補丁 SHA-256 為 `b83e1588d6e25171058dec0eb7531224570edb0010c0af8bb746c9a225eede11`。前版清單與證據存於 before-asr。

SDK ZIP 與目錄使用預設角色安裝，輸出 24 份和 manifest 與第四階段一致。主程式加強清單、背景、路徑和 notices 驗證。乾淨本機 Git 複本 77 項 Python 通過，實驗室 36 項通過，原生視窗驗證五狀態、全螢幕、白板、首次恢復與再次回退。兩邊 pre_git_audit 均 [OK]。本機 WSL 重新開啟可編輯 rig，83 檔逐一相同。隔離重複試作 12,173 份，可還原。原工程與必要快取已索引。下一步由獨立複核者確認、提交推送後才做雲端乾淨 clone。正式 Windows 打包另按 [Release 清單](../../live2d/RELEASE.md)確認第三方條款。

### 第四階段補充 · 英文語尾與插話

[離線複驗](reports/v2-r25/session4-tail/results.md) · [實錄嘴型](reports/v2-r25/session4-tail/native.png) · [同句 A/B 與插話 C](reports/v2-r25/session4-tail/mouth.png)。原驗收包保留。Dot 另回報固定文字、隔離 LLM 的兩次真實 Gemini TTS 串流 HTTP 200。新句起音差約 7 ms，英文尾音後至參數低於 0.05 約 142 ms。打斷後嘴型約 10 ms 歸零，舊聲估計約 122 ms 才結束。僅一次，以 DAC 時鐘估計，未量到喇叭聲。

本輪僅離線分析。固定英文 900 組相位模擬中，低於 0.05 的中位數為 +141.7 ms，四種實際繪製相位在 +55–80 ms 就已符合原閉口像素判準。移除低能量尾音後 873 組收口時刻相同。模擬打斷後已有 122.1 ms 音訊交給裝置，下一回呼已全零。維持第四階段程式、手勢和所有時間常數不變。先前「未測」為當時狀態，目前仍未驗證實體聲學輸出、完整 LLM 與語音插話。重現入口為 tools/session4-tail.py 及 tools/session4-tail.mjs。

### 第四階段 · 收拳接觸已裝入主程式，待複驗

[Windows 原速 A/B](reports/v2-r25/session4/index.html) · [第 590–601 格逐格並排](reports/v2-r25/session4/contact.png) · [實測與手動驗證](reports/v2-r25/session4/results.md) · [離線包](reports/v2-r25/Sophia-r25-Windows-stage4.zip)。解壓後開啟 session4/index.html。第三階段原片及原驗收包保留，第四階段安裝版 session.js 為 8ef335ea…，版本詳見 [manifest](reports/v2-r25/session4/manifest.json)。

第三階段原片 597 → 598 格（19.909 → 19.941 s）半彎手指直接切成拳頭。第四階段在 viewer/v2-session-hands.mjs 與 viewer/v2-finger-curl.mjs 延續 Hand13 → Hand05 的指節位移與陰影。B 第 595–596 格指尖接觸拇指，597 格側握後收緊，596 → 597 格放大仍看得出掌紋換面。120 Hz 換面兩側指端伸距差 45 → 2 px，面積差 7,596 → 546 px²，掌寬差 6.52 → 9.45 px。四條路徑兩側各 419 點，最小袖口重疊 24 px，側漏 0。翻掌、支撐手、臉、動作端點和聲音時鐘都維持第三階段。

npm test 36 項通過。B 正常速度實錄 1,051 格，擷取間隔 p95 38.28 ms、最長 67.81 ms。雙音軌片解碼 231 格，Edge 視窗回報掉 1 格。英文收口 A +124.1 ms、B +106.2 ms，原因未定。上一階段的前景長測、白板、全螢幕與回退未重跑。真正雲端串流、語音插話、喇叭與長期記憶體仍待驗。

第四階段在 lab 執行 node tools/check-session-hands.mjs、node tools/check-v2-cuffs.mjs --session4、node tools/session4-audit.mjs。比對需本機 session4/baseline 的第三階段程式。製片順序為 tools/session3-media.py --stage4、tools/session3-frames.mjs --stage4、tools/session3-media.py --stage4 --compose、tools/check-session3-review.mjs --stage4 --window、tools/package-session4.py。重錄請另開版本保留本輪證據。

### 第三階段 · Windows 退修基準

[第三階段離線頁](reports/v2-r25/session3/index.html) · [獨立驗收包](reports/v2-r25/Sophia-r25-Windows-stage3.zip) · [實測、重現方式與手動項目](reports/v2-r25/session3/results.md) · [端點對照](reports/v2-r25/session3/endpoints.png)

第二階段退修，保留原片與離線包。以原片 15.75–16.05 s 扶胸翻掌、19.55–19.75 s 兩手收至下巴為準。[第三階段原片](reports/v2-r25/session3/native.mp4)改用 Hand13 側掌與分指收握，保留臉、端點、音訊時鐘與 r25 共用模型。[冷啟動及回退](reports/v2-r25/session3/switches.json)已測。[前景長測](reports/v2-r25/session3/foreground.json) 1,800.93 秒、90 輪、p95 37.3 ms、最長 67.5 ms，超過 100／250／1,000 ms 皆為 0 次。停用收音時追問回到待機，實收四種狀態。暖機後 Edge 記憶體仍有上升，未判定 P02 資源通過。

[原速雙音軌](reports/v2-r25/session3/compare.mp4)涵蓋 14.08–21.76 s。兩邊各 231 格，兩條 AAC 各 180 包均與原片一致。有視窗 Edge 實播掉 1 格，逐格查詢直接取自 A、B 原片。手腕檢查退出 0，雙側各 419 點最小重疊 24 px、側漏 0。退出 1 來自本機影片畫布的 toDataURL 來源限制，改以 Edge 擷取已繪製頁面，148 次媒體時間核對一致。重點複驗 B 第 477 格轉掌、592–598 格收握，最後切入握拳仍看得出輪廓變化。

- [同步複查](reports/v2-r25/session3/sync-audit.json)保留原片 B 英文收口 +124.1 ms。兩版各重錄四次，A 亦有 +122.0 ms。起音中位數 A +16.90、B +10.95 ms，英文收口 A +94.25、B +99.25 ms。固定輸入下 1,050 格嘴型參數差 0，未見持續性回歸，長尾仍待實體驗證。
- [五狀態補測](reports/v2-r25/session3/gestures.json)單獨排入追問回呼。[離線插話](reports/v2-r25/session3/stream-fixture.json)以測試 SSE 驅動真實本機解析與取消，軟體回呼靜音 18.02 ms。未代開麥克風。正式雲端、語音插話、喇叭端、商用品質未驗。
- 主程式已安裝第三階段 session.js（50783aaf…），只在對話視窗套用 v2-session-hands.mjs、v2-finger-curl.mjs。原 42 動作審片頁仍使用 v2-motion.mjs。舞台運行中首次故障回退後，等 3 秒嘗試重建一次，重建期間保留動圖。不要重跑第二階段封裝腳本。

### 愛管家整合（第二階段）

**交付入口**　[離線驗收頁](reports/v2-r25/session/index.html) · [整包下載](reports/v2-r25/Sophia-r25-Windows-review.zip) · [原畫、動作位置與實測報告](reports/v2-r25/session/results.md)。驗收頁可匯出帶主片 SHA-256 的逐格標記。

- 最終版 Windows 全螢幕前景 300.39 秒，20 輪，焦點檢查 3743/3743，畫格間隔 p95 37.0 ms，最大 62.5 ms。初測的 1024 幀版本曾停頓約 1.07 秒。獨立背景長測 30 分鐘、100 輪，模型載入一次，但有一次 1.06 秒間隔。完整主程式連跑 30 分鐘及實體聲畫延遲未驗，不能視為 P02 或商用品質通過。
- 211 項 Python 回歸通過、18 略過，另有 1 項 Windows 原生整合與 32 項動畫測試通過。保留 r25 模型，九段轉場 45 格抽查未見斷腕。回看舉指時肘線、袖口與 15.7–16.1 秒轉掌速度。

第二階段已錄製 [Windows 正常速度主片](reports/v2-r25/session/native.mp4)，35 秒內依序包含待機、收音、思考、說話與等待追問。沿用 r25 原模型及貼圖。測試以預先合成的 Windows SAPI 語音送入實際 PortAudio 回呼，音軌取自靜音輸出前。對話由測試排程觸發，未連線至 LLM，也沒有量到喇叭與螢幕的實體延遲。

- 修正裝置緩衝仍有尾音時 `is_playing` 過早結束。嘴型讀取已排程音量，最多補償 30 ms 畫面延遲。無 DAC 時鐘時不提前取值。
- 正式交付的五支實錄統一採 24 kHz／512 幀。[主片四段起音](reports/v2-r25/session/native-check.json)介於 −13.1 至 +23.5 ms。[測試片八段起音](reports/v2-r25/session/sync-check.json)介於 −6.8 至 +32.0 ms，負值為嘴先張開。初測的 1024 幀不是主程式預設值。
- Live2D 啟動時指定低延遲串流，裝置拒絕建立時會改試預設緩衝。[靜音與插話](reports/v2-r25/session/cut-check.json)量到命令後 47.2、54.6 ms 收嘴，已排程音訊仍有 104.8、116.4 ms。每 150 ms 檢查渲染視窗時重用同一組 Win32 函式。

[主程式實測與重跑指令](reports/v2-r25/session/README.md) · [回應中](reports/v2-r25/session/SPEAKING.png) · [插話收口](reports/v2-r25/session/interrupted.png) · [收起白板](reports/v2-r25/session/restore.png)

- `npm run build:session` 校驗 r25 的模型與姿勢檔並建立本機 `ai_voice_assistant/assets/live2d/`，已排除於 Git。執行主程式時不需啟動 Vite。保留 Cubism 告示，公開散布前需確認 SDK 與素材授權。
- `session_window.VoiceAssistantUI` 使用 `Live2DController`，五個狀態對應七個姿勢。正式畫面依舊沿用 2109×1909 背景與垂直位移，完整下半身仍在模型內。SPEAKING 依序切換 1、3、7、3，從當下姿勢轉入下一狀態。維持 r25 幾何、貼圖與手型。
- `AudioPlayer` 在最終 int16 輸出計算每段最多 20 ms 的 RMS，對齊 PortAudio 預計播放時間。獨立 Edge 子視窗只接收狀態、暫停標記、音量及重置序號。白板顯示時暫停繪製。停用、資源缺失、WebGL 異常或逾時會沿用原動圖。

### 本輪結果與下一步

- 已處理[第三輪標記](ACCEPTANCE.md#v2-r24-第三輪審片回查)。角色右手在畫面左側。修改 `Hand01`、`CastHand01` 的掌根弧度與 `idle_listen_1` 的手臂姿態，調整進出交握時的翻袖速度。肩高、骨長、指節、眼神及聲畫邏輯保持原設定，沒有重繪。
- [第 248 格量測](reports/v2-r25/clasp-check.json)中，腕線高低差從 11 降至 4 px，原畫約 3 px。肘線從 12 增至 17 px，原畫約 26 px。肘部仍偏平，內側衣摺較淡。已檢查 28 格待機、12 條進出及其餘 30 條轉場，未發現斷腕、翻面或手型遺失。
- 下一步以主程式真實 TTS 對話確認起音、停頓、插話及長時間運作。若需回查掌根與肘形，參考 [all-42.mp4](reports/v2-r25/all-42.mp4) 第 226–254 格。若需新視角原畫，依 AGENTS.md 先畫全身再等比例裁切。
- 目前 models/v2-anatomy、authoring/v2-anatomy 與工具對應 r25。原生工程由 tools/rig-v2-clasp.py 讀取 .cache/v2-r24-snapshot。請保留 r22、r23、r24 快照、成片、manifest.json 和 arm-track.json。逐格 PNG 在離線包驗證後清除。

### v2-r24 第三輪紀錄

r24 恢復 r22 上臂、保留 r23 前臂，修正起音和托腮視線。已核對 `Sophia-v2-r24-review.json` 的指紋和五支成片，六項評分及整合決定皆空白。[原標記及待機回查](reports/v2-r24/review-idle.png) · [r24 重建](reports/v2-r24/README.md)。

### v2-r23 第二輪紀錄

當時為 **v2-r23，G5 第二輪已收標記，分數及結論留空**。[新版審片頁](reports/v2-r23/review.html) · [回查結果與重建](reports/v2-r23/README.md) · [逐格對照](reports/v2-r23/marks.png) · [袖型對照](reports/v2-r23/support.png)。已依五筆標記調整輕聲與尾音、說明眼皮、耳廓、腹前上下袖比例、手肘與布料。保留原手型、臉部工程、骨長與動作時間。[第二輪回查](ACCEPTANCE.md#v2-r23-審片回查)確認三處待處理。恢復 r22 上臂並保留 r23 前臂，檢查對話起音提早，托腮視線更靠畫面右方。未接入主程式。

### v2-r22 首輪紀錄

[審片頁](reports/v2-anatomy/review.html) · [單檔互動模型](reports/v2-anatomy/Sophia.html) · [離線展示包](reports/v2-anatomy/Sophia-r22-review.zip) · [製作與驗證](reports/v2-anatomy/README.md#離線展示與-g5-審片)。解壓到專案外後，同機的 Edge 和 Chrome 均能以瀏覽器離線模式播放。新增模型或設定檔缺失、音檔故障與 WebGL 中斷提示。[六項評分及五筆標記](ACCEPTANCE.md#使用者質感評分)已回查。聲畫同步 3/5，先處理輕聲與句尾收口，另有腹前袖型比例、肘部材質與輪廓、說明動作瞇眼及靠耳時耳廓變大。使用者尚未選擇審查結論。未接入主程式。

先看[整體進度](PLAN.md#9-分階段工作與交付門檻)、[本輪比較與重建](reports/v2-anatomy/README.md)、[垂臂輪廓](reports/v2-anatomy/relaxed-sleeve.jpg)、[腹前投影](reports/v2-anatomy/compare-contact.jpg)、[42 條續播](reports/v2-anatomy/all-42.mp4)與[原畫同步檢查](http://127.0.0.1:5187/v2-anatomy.html?loop=elbows)。G3 已可獨立試播。G4 尚待實體聲畫同步、第二台機器和 Cubism 桌面工具複驗。

[思考與說明](reports/v2-anatomy/explanation.mp4) · [九組表情](reports/v2-anatomy/expression-grid.jpg) · [即時操作](http://127.0.0.1:5187/v2-anatomy.html#expression-controls) · [G4 測試與重建](reports/v2-anatomy/README.md#g4-表情與播放驗證)。viewer/v2-expression.mjs 新增微笑、專注、疑問和一次性動作，預設沿用原畫表情。播放器已修正托腮嘴型遮擋及跳播後開口殘留。r22 的模型與材質未改。桌面前景長測採本輪初始版，暖機後 30 分鐘完成 125 輪，整體 p95 為 39.2 ms。新版另測 Headless Edge 5 分鐘，完成 21 輪、p95 為 39.4 ms。16 段瀏覽器錄影校正後最大起音差 54 ms。186 筆匯出警告已分類，500 組小角度參數檢查通過，原始警告保留。本機未找到 Cubism Editor 和 Viewer。桌面回讀和實體聲畫驗證尚待完成。

[五狀態對話](reports/v2-anatomy/dialogue.mp4) · [展示與檢查方式](reports/v2-anatomy/README.md#g3-五狀態對話與插話) · [即時操作](http://127.0.0.1:5187/v2-anatomy.html#dialogue)。本輪沿用 r22 的原生模型與動作包。viewer/v2-dialogue.mjs 用時間安排狀態和表情，viewer/v2-anatomy.ts 由 Web Audio 播放現有示範音檔，支援停止與插話。狀態由展示頁模擬，未接麥克風與助理事件。正常流程、說話中斷、載入時取消、重播、切換手勢與 42 條路徑已測。新增[快速回應和連續插話影片](reports/v2-anatomy/events.mp4)及[測試紀錄](reports/v2-anatomy/README.md#g3-連續插話與-g4-初測)。已測 45 秒等待、發聲前後插話及手動接續回覆。Headless Edge 30 fps 暖機後量測 5 分鐘，p95 為 39 ms，20 輪共用同一個模型和 AudioContext。本段為先前 G3 初測，最新結果見上方 G4。依使用者偏好，局部差異保留紀錄，日常播放未見明顯問題就往下個階段推進。

r22 在 tools/rig-v2-legs.py 的全身綁定調整左袖，tools/rig-v2-anatomy.py 延伸屈肘外側描線，tools/bake-v2-sleeves.mjs 銜接上下臂明暗。原有姿勢、手型、動作時序未變。靠耳垂臂取 201 列，外緣平均誤差 16.98 → 2.96 px。腹前袖緣的平均誤差，舉食指 21.48 → 8.76 px，單手托腮 20.95 → 12.00 px。基準為 .cache/v2-r21-snapshot 和 .cache/r21-all-frames，布料接縫另讀 r19 快照，肘尖另讀 r17 快照。

已知差異包括靠胸和攤掌時的袖緣、靠耳指距與托腮表情。若要補繪仍依全身母圖流程。以下為歷史記錄，報告內同名影片及比較圖會更新到最新版。

r21 重開全身工程，加入由屈肘角度控制的 ElbowShadeL，另調整腹前左手和袖口投影。雙手托腮時左肘亮度 194.95 → 176.07，原畫 176.52。七處肘尖亮度平均誤差 4.51 → 1.94。42 條轉場的布料接縫平均差維持 14.09。重建先用 node tools/build-v2-elbow-light.mjs 產生材質，再跑綁定與打包，詳見本輪報告。對照基準為 .cache/v2-r20-snapshot 和 .cache/r20-all-frames。接縫量測保留 r19 基準。匯出警告 186 筆，新增三筆為左肘陰影的預設位置與 PSD 邊界差，尚待桌面版確認。

r20 只更動袖布材質。重建時執行 node tools/package-v2-anatomy.mjs，會呼叫 tools/bake-v2-sleeves.mjs，從保留的原始圖集產生亮度銜接的上下臂。基準在 .cache/v2-r19-snapshot 及 .cache/r19-all-frames。錄製全部轉場後執行 node tools/check-v2-sleeve-join.mjs。42 條路徑有效布料接縫的平均 RGB 差從 32.61 降到 14.09。圖集 alpha、moc3、動作和手型維持不變。

r19 沿用 r18 全身 moc3，改四個角色左臂姿勢並加上兩側肘部光影。舉食指及托腮的拳緣水平誤差分別降至 11.35 和 19.12 px。變更姿勢須同步 tools/prepare-v2-anatomy.py 的 define_seven_poses 與 authoring/v2-anatomy/parts-spec.json。執行 node tools/package-v2-anatomy.mjs 會從原始 texture_00.png 重算 sleeve-light.png，再由 model3 載入。請保留原圖集。r18 快照在 .cache/v2-r18-snapshot 和 .cache/r18-all-frames。肘尖輪廓比較仍從 r17 開始。

下一輪要保住支撐手與肘尖的接觸，調整外側袖形、折角及手臂在腰間的投影。檢查待機和舉食指整臂差距，以及靠耳、托腮表情。需要補畫仍先做全身母圖。以下為歷史記錄，報告內同名影片和對照圖會更新至最新版。

r18 對照[舉食指局部](reports/v2-anatomy/elbow-point.png)、[七組肘尖與原畫](reports/v2-anatomy/elbow-profile.png)和[慢速正反轉場](reports/v2-anatomy/palm-slow.mp4)。修正舉手時兩側肘部過圓。tools/rig-v2-anatomy.py 的 elbow_keys、elbow_drape 控制布料、描線和投影。94° 以前維持既有外框，151°、178° 分別對應斜向托腮與直立抬手。保留原骨長、手型、前臂遮擋與 r17 右袖連續開合。tools/package-v2-anatomy.mjs 的 relaxedArm 另將靠耳放鬆的肘點往身體移 10 px、上移 3 px，保持腕點與手掌方向。

以官方 SDK 渲染圖逐欄量測，舉食指肘尖下緣平均偏差由 10.70 降至 0.84 px，靠耳放鬆的 86 欄外輪廓誤差由 12.62 降至 7.13 px。重測時執行 tools/check-v2-elbows.mjs、tools/check-v2-paths.mjs 與 tools/check-v2-cuffs.mjs。r17 基準位於 .cache/v2-r17-snapshot 和 .cache/r17-all-frames，兩份原生工程在 .cache/r17-test。下一輪優先處理支撐手偏內、肘部光影和袖帶折角，保留肘尖收窄和下緣量測。需要補畫時仍從全身母圖開始。

r17 請看[袖口循環](http://127.0.0.1:5187/v2-anatomy.html?loop=sleeves)、[固定托腮姿勢的開合](reports/v2-anatomy/sleeve-roll.png)、[袖緣逐格圖](reports/v2-anatomy/sleeve-switch.png)、[十五段慢速比較](reports/v2-anatomy/palm-slow.mp4)及[42 條續播](reports/v2-anatomy/all-42.mp4)。右前臂一直使用同一個 ForearmSideR，後襯隨手腕角度收合。ParamArmRightOpenCuff 與 CuffSlide 必須連續插值。原生網格見 tools/rig-v2-anatomy.py 的 right_sleeve、lining、finish_contours 及 bind_cast。原本的 ForearmOpenFrontR 只用作獨立肘點定位，不顯示。雙手托腮與手放胸前互轉各延長 4 格。

24 fps 共 956 格，20 次翻袖中點的肘部亮度差平均由 11.55 降至 0.67（0–255），三處袖緣的裸露長度單格落差最大由 14 降至 4 px。全部路徑右袖中央投影長度最大單格變化由 12.46 降至 10.18 px，翻袖中點的最大值由 6.48 增至 6.92 px。重建後要跑 tools/check-v2-cuffs.mjs、tools/check-v2-paths.mjs 及影片逐格檢查。上版快照位於 .cache/v2-r16-snapshot，錄影基準位於 .cache/r16-all-frames。r16 的兩份原生工程與 .cache/r15-test 同名檔案雜湊相同。

r16 對齊兩款袖子沿前臂的長度，在換圖時同步切換 CuffSlide 和 OpenCuff。r17 已改成同一張前袖連續開合。托腮轉靠胸仍用 Hand05 → Hand14 → Hand09，反向也經過鬆指。

r15 調整 Hand13、Hand15、左袖垂墜與腹前陰影，新增交疊與攤掌循環。

r14 修正展指與側掌，新增展指循環。維持 r12 的袖口檢查、r13 的掌根對位。重新比較請參照報告的 r17 快照指令。調整手型時保留正反向逐格量測和 AllFrames 同手型內變化。

r13 校正 14 款手型的掌根與轉場。tools/rig-v2-anatomy.py 的 PALM_BIND、TURN 決定掌根、掌寬和轉向。viewer/v2-motion.mjs 控制收指、腕角與換型時機。腕角、收指與手型的離散鍵須同格切換。繼續保留 r12 袖口檢查及全身母圖流程。

r12 修正[舉食指時腹前的手腕](reports/v2-anatomy/index-cuff.jpg)。Hand10 帶著一截前臂，舊版跟著手掌轉動時，裁切邊會從袖口下方露出。14 個手型和投影均改用腕角關鍵形，掌根以上逐漸跟隨前臂。調整腹前支撐手與攤掌的袖口位置，以及靠耳拇指的角度。參見[四組對照](reports/v2-anatomy/compare-wrist.jpg)和[逐格圖](reports/v2-anatomy/cuff-24fps.jpg)。重建手部綁定需跑上下兩階段，打包後用 node tools/check-v2-cuffs.mjs 驗證實際網格和圖集。後續優先精修腹前手掌輪廓、抬肘時與手背的接觸、翻掌過渡，保留既有骨長和上臂遮擋。若需補畫仍先用全身母圖確認姿勢，再裁切放大。

r11 更新[靠耳袖形與手腕](reports/v2-anatomy/elbow.jpg)。Hand03 靠腕處彎折，前臂末端收進袖口，側轉帶動上臂收折、肘部布料與投影。collecting_1 和 collecting_4 的右臂姿勢分別在 tools/prepare-v2-anatomy.py 與 tools/package-v2-anatomy.mjs。即時靠耳與 Gesture_collecting_1 共用 4.8 秒的 listeningArm()。原生編輯工程須重建上下兩階段才能保留上述袖形。請看[放鬆及換手逐格圖](reports/v2-anatomy/listening-detail.jpg)。雙手靠下巴與靠耳之間已補償掌心角度，仍有手背切換到掌心的輪廓差異。接下來可精修過渡手型、拇指與耳釘距離、髮側和五官的側轉，保留已校準的骨長和 v11。

r10 從專案原畫 collecting_4 裁出 ListeningEar，與頭部共用 DeformFaceContour，隨 ParamTorsoTurn 展開。微調 Hand03、腕角、上臂透視和三組靠耳表情，匯出的手勢循環保留起始收指量。請看[耳側三組對照](reports/v2-anatomy/compare-ear.jpg)和[進出靠耳逐格圖](reports/v2-anatomy/listening-24fps.jpg)。三組五官的平均色差都降低，但 collecting_1 胸側偏差增加。後續優先修正肘部位置、靠耳指距和袖口，保留上臂在 Torso 後、前臂在前的順序。側轉頭角仍受 v11 限制。

r9 針對 [靠耳收音](http://127.0.0.1:5187/v2-anatomy.html?pose=collecting_1) 加入 ParamTorsoTurn。原畫與手勢共用同一張軀幹網格，側轉與呼吸交叉綁定，並沿用 r8 的上臂遮擋。領口由 Torso 負責，頭頸銜接由 tools/pack-v2-legs.mjs 裁出 HeadNeck.png，於全身組裝時套入。請在全身組裝後比較[側轉與原畫](reports/v2-anatomy/compare-listening.jpg)。

r8 依使用者的原畫觀察修正[上臂與軀幹遮擋](reports/v2-anatomy/compare-chest.jpg)。在完整工程中，左右上臂在軀幹後方，肘部、前臂、袖口與手掌都在軀幹前方。外套袖窿使用 idle_listen_1 左右兩處既有衣褶。分件見 tools/pack-v2-legs.mjs，最終繪製順序在 tools/rig-v2-legs.py。重建後需檢查 SDK 的 renderOrder，包含原畫定位、即時轉場和匯出動作。

r7 加入 [側掌全身母圖](authoring/v2-anatomy/raw/sophia-full-edge-r7.png) 的 Hand15，靠胸至攤掌依序為 Hand09 → Hand15 → Hand13 → Hand11。袖口內襯、肘線和胸前投影已同步。按「試播低頭思考」可檢查 2.4 秒的 Contemplate 循環。嘴型的 ThoughtPitch 跟隨控制與下半身一起在第二階段加入。後續優先檢視 [指尖和手腕交接](reports/v2-anatomy/hand-turn-24fps.jpg)、靠耳的手指間距、袖褶和 [轉頭五官](reports/v2-anatomy/compare-faces.jpg)。

**重建時必須先做上半身，再組裝全身。** `tools/rig-v2-anatomy.py` 只建上半身。先執行 `node tools/pack-v2-legs.mjs` 分件，在前一個 WSL 匯出成功後以相同環境執行 `tools/rig-v2-legs.py`，再依序打包動作、建置、驗收。少了第二階段會遺失整個下半身、最終遮擋順序、靠耳耳廓、思考嘴型跟隨與肘部描線修正。七個原有姿勢保持腳站定，重心試播須另開。保留原 v11 畫布與臉部工程，外部播放器全身取景請讀取 ZIP 內的 `viewports.json`。

**使用者指定的後續局部重繪方式**：先依角色原畫繪製從頭到腳、包含完整動作的全身圖。核對全身比例與動作後，從同一張圖裁出局部並等比例放大，逐一檢查解剖與遮擋，再裝回原生模型。局部有錯就回全身重畫。不要單獨生手、手指或其他局部，不採用先前單手生成的草稿。詳見 [AGENTS.md](AGENTS.md)。r5 的 Hand13 來源為 `authoring/v2-anatomy/raw/sophia-full-turn-r5.png`，裁切與腕點由 `tools/pack-v2-edge.mjs` 及 `side_hand()` 記錄。

> **給下一位接手 AI Agent 的 30 秒速讀**
> - 本專案位於 `prototypes/live2d_character_lab/`，目前活躍版本為 **`v2-anatomy`（v2-r18）**，與舊版 **`seven-poses`（v1）** 完全隔離。
> - **四大不可破壞鐵則**：
>   1. **絕不修改或覆寫 `models/seven-poses/` 與 `authoring/seven-poses/`**（v1 基準原封不動，SHA-256 錨點見下文）。
>   2. **必須完整保留使用者已核准的 v11 臉部工程**（`authoring/polish-v11/shared-face-rig-v11-polish.psd2live`，經 `tools/preserve-gesture-face.py` 位元級還原）。
>   3. **絕不只憑 JSON 數值判斷無瑕疵**——每次修改後都必須目視檢查官方 Cubism Web SDK 渲染圖（4 張審查圖）與 24 fps 轉場影片／高密度拆格圖。
>   4. **Windows PowerShell 5.1 環境規則**：禁用 `&&` / `||`（改用 `;` 與 `$LASTEXITCODE`）、禁用裸 `curl` alias、檢查含中文 UTF-8 無 BOM 檔案時優先用 Python `-X utf8` 或 `.NET UTF8Encoding`，勿因終端亂碼誤判檔案損毀；禁止改動 `venv/`、`.pytest_cache/`、`__pycache__/`、`logs/` 與 `ai_voice_assistant/agent_workspace/AGENTS.md`。

---

## 一、版本演進總覽（v1 → v2-r1 → v2-r2/r3 → v2-r4）

為避免重複踩坑或誤刪關鍵修正，下表完整記錄各版本解決的問題：

| 版本 | 核心目標 | 關鍵突破與已解決問題 | 保存位置 |
|---|---|---|---|
| **v1 (`seven-poses`)** | 首版單一模型七姿勢 | 建立 v11 臉部基準與單實例概念；但以 graph-cut／外推補圖造成部件畸形，單網格 `smoothstep` + 等向縮放造成手臂香蕉折、袖寬縮放與中間格弦縮。 | `models/seven-poses/`（原樣鎖定） |
| **v2-r1** | 骨架與分件重構 | 改採 **3 層巢狀 `Rotation Deformer`** 剛體鏈 + 1D 軸向景深 + 獨立乾淨分件；徹底消除剛體漂移與袖寬變形（`maxSleeveWidthDriftPx = 0`）。但初版手繪貼圖質感與原畫尚有差距。 | `reports/v2-anatomy/r1-baseline/` & `authoring/v2-anatomy/r1-baseline/` |
| **v2-r2 / v2-r3** | 原畫級美術質感升級 | 使用 ImageGen 對照原畫重繪無臂軀幹、天藍針織上臂／前臂／立體開口袖與垂手（`authoring/v2-anatomy/raw/*-v2.jpg`）；修正 `mesh_get_topology` 父層局部座標 bug 啟用全部 44 組軸向 deform batch；以無嘴版 v11 皮膚重建零光暈 `MouthThinkMask`。 | 已整併至 `v2-r4` |
| **v2-r4（目前活躍）** | 1:1 解剖接合精校 + 24 fps 轉場影片驗證 | 針對使用者實測指出的「待機交握 (`idle_listen_1`) 手腕斷裂且未握上另一隻臂」與轉場生硬問題：<br>1. 實作全手型裸腕中軸自動對中（`Hand01` `+29 px → 0 px`，收細至 `76 px`）與 `166 px` 深度入袖 + 加高 3D 開口袖（`337 px`），全部 14 組姿勢臂實心嵌入深度 `>= 62 px`。<br>2. 校準全 7 姿勢實體接觸與零掉肩落差（`sy ∈ [-4..+4]`），左手 `wrist_deg = 0` 消除袖口下緣 2 px 露膚縫。<br>3. 升級為**三段式手肘（`ElbowInk` + `ElbowTip` + `ElbowFold`）**，消除深彎外肘多餘小勾與直臂灰白接縫。<br>4. 在 `viewer/v2-anatomy.ts` 實作生物力學轉場編排（肩→肘→腕層級重疊動態、`±5.5°` 手腕慣性拖曳、語境感知切換時機、解交握／肘托拳避讓弧、轉場眨眼、待機微動），並建置 24 fps MP4 錄影管線完成逐格目視複驗。 | `models/v2-anatomy/`、`reports/v2-anatomy/` |

---

## 二、接手後 3 分鐘快速啟動與目視檢查

1. 進入目錄：`prototypes/live2d_character_lab`。
2. 雙擊 [start-lab.bat](start-lab.bat)（或在 PowerShell 執行 `npm.cmd run dev`），啟動本機服務（預設 `http://127.0.0.1:5187`）：
   - **v2-r4 主驗收頁**：`http://127.0.0.1:5187/v2-anatomy.html`（若瀏覽器曾開過舊版，請按 **`Ctrl+F5`** 清快取）
   - **v1 基準對照頁（未修改）**：`http://127.0.0.1:5187/seven-poses.html`
   - **實驗室首頁**：`http://127.0.0.1:5187/`
3. 在 `v2-anatomy.html` 可直接測試：
   - 點擊 7 個標準姿勢按鈕或「自動展示全部轉場」（驗證 42 條有向即時轉場與中途打斷）。
   - 下拉選單切換 30 格來源原畫（特別檢查 `sending_5` 閉眼托腮思考嘴）。
   - 拖拉左右臂 17 條獨立滑桿確認任何角度下剛體與袖寬恆定。
   - 切換 4 種背景（淺色、深色、透明格線、綠幕）、開啟「疊合原畫」與點擊畫布觸發 1:1 同步放大鏡、鏡射翻轉，以及播放本機測試音檔驗證 `ParamMouthOpenY` 嘴型同步與 `MouthThink` 自動讓位。
4. 先目視檢視現有 v2-r4 官方 Cubism Web SDK 5-r.5 實拍證據：
   - [七姿勢全身實拍與原畫對照](reports/v2-anatomy/seven-poses-sdk.jpg)
   - [六大重點部位高倍特寫](reports/v2-anatomy/closeups-sdk.jpg)
   - [六組跨姿勢即時轉場連拍（0% → 100%）](reports/v2-anatomy/transitions-sdk.jpg)
   - [四背景去背邊緣檢查](reports/v2-anatomy/backgrounds-sdk.jpg)
   - [24 fps 全轉場實拍影片（290 幀，12.1s，本機 gitignored 產物）](reports/v2-anatomy/transitions-demo.mp4)

---

## 三、核心座標系、解剖常數與骨架層級

### 3.1 四套座標系對照（修改幾何前必讀）

| 座標空間 | 尺寸 / 範圍 | 換算關係 | 使用位置 |
|---|---|---|---|
| **來源原畫空間 (`source`)** | `2236 × 2024` | 基準空間（對應 `ai_voice_assistant/assets/states/layers/*.png`） | `prepare-v2-anatomy.py`、`parts-spec.json` |
| **v11 工程畫布空間 (`canvas`)** | `x_c = x_s - 600.0`, `y_c = y_s` | `CANVAS_OX = 600.0` | `rig-v2-anatomy.py`（`layer_set_canvas_rect`、根節點 deformer `origin`） |
| **`SharedSkinContinuous` 貼圖空間 (`v11`)** | 貼在來源 `(753, 123)` | `V11_DX = 753, V11_DY = 123`（驗證 RMSE `0.02`） | `build_shared_skin_v2()`、`build_mouth_think()` |
| **Viewer WebGL 視口 (`view`)** | `1400 × 1800` | `left = -188`（即來源 `x = 412`）, `top = 145`（即來源 `y ∈ [145..1945]`） | `viewer/v2-anatomy.ts`、`review-v2-anatomy.py` |

### 3.2 統一對稱解剖常數（定義於 `tools/prepare-v2-anatomy.py` 與 `parts-spec.json`）

- `X_MID = 1114.0`（原畫與 v11 領口對稱中軸）
- `SHOULDER_Y = 824.0`（`CAP_R = 69` 肩帽頂點位於 `y = 755`，與軀幹真實斜肩線 0 px 相切，無泡泡袖凸起）
- `SHOULDER_HALF_SPAN = 258.0` → 右肩心 `(856, 824)`、左肩心 `(1372, 824)`（左右以**角色自身**為準，畫面左為角色右臂）
- `L_UPPER = 416.0` → 靜止肘心 `y = 1240`（對齊原畫腰線）
- `L_FOREARM = 376.0` → 靜止腕心 `y = 1616`
- `SLEEVE_W = 138`、`CAP_R = 69`（圓形關節帽半徑）、`FOREARM_BLUE_LEN = 224`、`CUFF_H = 78`（側閉口袖從肘心到底共 `302 px`）

### 3.3 PSD2Live 3.6.7 Deformer 層級樹（`tools/rig-v2-anatomy.py`）

```text
Root
├── [v11 既有人頭與臉部 20 個 ArtMesh + 既有頭頸 Deformer（經 preserve-gesture-face.py 位元保留）]
│   └── SharedSkinContinuous（僅以 rebuild_mesh=False 換成無肩無重影領口的 SharedSkinV2.png）
├── Torso (order=0)
├── MouthThinkXY [Rotation Deformer, origin=(511.6, 571.0), keyed to ParamAngleX(±6) × ParamAngleY(±4)]
│   └── MouthThinkTilt [Rotation Deformer, local origin=(0,0), keyed to ParamHeadTilt(±6)]
│       ├── MouthThinkMask (order = max(v11 mouth/lowerLip orders) + 1)
│       └── MouthThink     (order = max(v11 mouth/lowerLip orders) + 2)
├── ShoulderShift_Right [Rotation, canvas origin=(256, 824), ParamArmRightShoulderX/Y (-25..25)]
│   └── ShoulderRot_Right [Rotation, local (0,0), ParamArmRightUpperAngle (-45..60)]
│       ├── UpperArmR (order=4, 1D 軸向縮短 ParamArmRightUpperDepth 0..1 → shaft ×0.62)
│       └── ElbowRot_Right [Rotation, local (0, 416) → UpperDepth 縮短 L_UPPER*0.38, ParamArmRightElbowAngle (-195..195)]
│           ├── ForearmOpenBackR  (order=882, OpenCuff=1 顯示, 1D 軸向縮短)
│           ├── ForearmSideR      (order=886, OpenCuff=0 顯示, 1D 軸向縮短 + CuffSlide)
│           ├── ForearmOpenFrontR (order=886, OpenCuff=1 顯示, 1D 軸向縮短)
│           ├── ElbowInkR         (order=887, 15°..42° 漸現外肘輪廓)
│           ├── ElbowTipR         (order=888, 92°..140° 漸現深彎肘尖)
│           ├── ElbowFoldR        (order=889, 50°..105° 顯現內肘摺線，>=135° 淡出至 0)
│           └── WristRot_Right [Rotation, local (0, 376) → ForearmDepth 縮短 L_FOREARM*0.35, ParamArmRightWristAngle (-45..45)]
│               └── Hand01 / Hand03 / Hand05 / Hand08(+IndexCurl) / Hand09 / Hand11 (order=884)
└── ShoulderShift_Left [Rotation, canvas origin=(772, 824)] → ShoulderRot_Left → ElbowRot_Left → WristRot_Left
    ├── UpperArmL (order=2)
    ├── ForearmSideL (order=876), ElbowInkL (877), ElbowTipL (878), ElbowFoldL (879)
    └── Hand02 / Hand04 / Hand07 / Hand10 / Hand12 (order=874)
```

> **關鍵層序設計**：右臂前臂／手部（`882..889`）恆高於左臂前臂／手部（`874..879`），確保 `idle_listen_1` 右掌交握在左腕上方、`sending_1`/`speaking_1`/`speaking_3`/`speaking_7` 右肘壓在左手上方；而 3D 開口袖採三明治層序 `ForearmOpenBackR (882) < Hand* (884) < ForearmOpenFrontR (886)`，讓手腕真正從立體中空袖口伸出。

---

## 四、全部 26 件 RGBA 部件與美術來源清單

全部產出位於 `authoring/v2-anatomy/parts/`（另加 `SharedSkinV2.png`），規格鎖定於 [parts-spec.json](authoring/v2-anatomy/parts-spec.json)。標註 `[ENV]` 的 6 個可變形部件在匯入 PSD2Live 時先用 `.cache/v2-anatomy-envelopes/` 實心白矩形建規則網格，再 `layer_replace_image(rebuild_mesh=False)` 換上真圖，避免羽化細邊產生退化三角形。

| 部件名稱 | 尺寸 (`w×h`) | 來源座標 `(x, y)` | `order` | 樞軸 / 腕點 | 來源美術與關鍵規格 |
|---|---:|---|---:|---|---|
| `SharedSkinV2.png` | 同 v11 | `(753, 123)` | v11 既定 | v11 | 保留頭、完整捲髮、耳環、頸與圓領（`y_v11 <= 725`），清除藍肩與雙領襟重影 |
| `Torso` | `675×1185` | `(784, 705)` | `0` | — | 由 `raw/raw-torso-v2.jpg`（0 px 對齊 `idle_listen_1`）去背，保留斜肩線、洋裝斜向高光、腰帶與外套下擺陰影，袖窿漸層延伸至 `y_src = 998` |
| `UpperArmR` / `UpperArmL` `[ENV]` | `138×554` | `(787,755)` / `(1303,755)` | `4` / `2` | `(856,824)` / `(1372,824)` | 由 `raw/raw-upper-arm-v2.jpg` 製作並鏡像，保留 `#C0DBE9` 天藍、純白外緣高光、`#94B2CE` 陰影與深藍肩縫線 |
| `ForearmSideR` / `ForearmSideL` `[ENV]` | `138×371` | `(787,1171)` / `(1303,1171)` | `886` / `876` | `(856,1240)` / `(1372,1240)` | 由 `raw/raw-forearm-side-v2.jpg` 製作（已移除頂緣白亮邊以實現直臂無縫融合），具 3D 微曲象牙袖口 |
| `ElbowInkR` / `ElbowInkL` | `53×70` | `(787,1172)` / `(1388,1172)` | `887` / `877` | `pivot_local` `(69,68)` / `(-16,68)` | 程式精繪：`15°..42°` 漸現，僅含純外側弧 `[-180°..-106°]` |
| `ElbowTipR` / `ElbowTipL` | `106×49` | `(816,1171)` / `(1306,1171)` | `888` / `878` | `pivot_local` `(40,69)` / `(66,69)` | 程式精繪：`92°..140°` 漸現，補齊深彎肘尖外緣 `[-124°..-20°]` |
| `ElbowFoldR` / `ElbowFoldL` | `60×27` | `(863,1220)` / `(1305,1220)` | `889` / `879` | `pivot_local` `(-7,20)` / `(67,20)` | 程式精繪：中彎內肘細皺褶，僅在 `50°..105°` 顯示、`>=135°` 淡出至 0 |
| `ForearmOpenFrontR` / `ForearmOpenBackR` `[ENV]` | `138×337` | `(787,1171)` | `886` / `882` | `(856,1240)` (`seam_y=237`) | 由 `raw/raw-forearm-open-v2.jpg` 拆分前後片並加高至 `337 px`，暖色內襯，消除開口袖空洞 |
| `Hand01`（右交握） | `228×450` | `(806,1443)` | `884` | `wrist_local (50.0, 173.0)` | 來自 `standard-hands/elbow-length/`，裸腕中軸已自動歸零（原偏移 `+29 px`）、收細至 `76 px`、入袖尾長 `166 px` |
| `Hand02`（左交握） | `353×460` | `(1230,1443)` | `874` | `wrist_local (142.5, 173.0)` | 來自 `standard-hands/elbow-length/`，裸腕自動對中、入袖尾長 `166 px` |
| `Hand03`（右靠耳） | `219×451` | `(771,1443)` | `884` | `wrist_local (84.77, 173.0)` | 來自 `standard-hands/elbow-length/`，自動對中 + `166 px` 尾長 |
| `Hand04`（左垂手） | `149×490` | `(1295,1477)` | `874` | `wrist_local (77.25, 139.41)` | 由 `raw/raw-hand-04-v2.jpg` 精繪（原圖粉嫩膚色 + 珊瑚袖口落影 + 自然腕寬），尾長 `131.4 px` |
| `Hand05`（右托腮/靠下巴） | `158×417` | `(788,1443)` | `884` | `wrist_local (68.0, 173.0)` | 來自 `standard-hands/elbow-length/`，自動對中 + `166 px` 尾長 |
| `Hand07`（左靠下巴） | `240×360` | `(1224,1443)` | `874` | `wrist_local (147.5, 173.0)` | 來自 `standard-hands/elbow-length/`（原偏移 `-17 px` 已修正）+ `166 px` 尾長 |
| `Hand08`（右舉食指） | `170×487` | `(788,1443)` | `884` | `wrist_local (67.5, 173.0)` | 來自 `standard-hands/elbow-length/`，已清理食指尖淡黃去背色偏，支援 `ParamArmRightIndexCurl` |
| `Hand09`（右靠胸） | `217×444` | `(695,1443)` | `884` | `wrist_local (160.75, 173.0)` | 來自 `standard-hands/elbow-length/`，自動對中 + `166 px` 尾長 |
| `Hand10`（左托肘拳） | `241×312` | `(1254,1443)` | `874` | `wrist_local (117.5, 173.0)` | 來自 `standard-hands/elbow-length/`（原偏移 `+10 px` 已修正；與原畫 `06` 共用） |
| `Hand11`（右攤掌） | `276×351` | `(799,1443)` | `884` | `wrist_local (57.0, 173.0)` | 來自 `standard-hands/elbow-length/`，`166 px` 尾長 + `337 px` 開口袖達成 `69.6 px` 實心嵌入 |
| `Hand12`（左攤掌托手） | `157×316` | `(1307,1443)` | `874` | `wrist_local (64.75, 173.0)` | 來自 `standard-hands/elbow-length/`，自動對中 + `166 px` 尾長 |
| `MouthThinkMask` | `132×54` | `(1046,544)` | 動態 `base+1` | — | 直接從無嘴版 v11 `SharedSkinContinuous-hair-v11.png` 裁切取樣，0 色差、零光暈 |
| `MouthThink` | `73×38` | `(1075,559)` | 動態 `base+2` | — | 直接從 `sending_1.png` 萃取原畫珊瑚粉上唇與下唇小陰影 |

---

## 五、原生參數與 7 姿勢精校對照表

### 5.1 v2 新增的 21 個原生參數（皆寫入 `original.moc3` 與 `original.cdi3.json`）

- **左右對稱關節參數（`{Side}` = `Right` / `Left`，各 9 個，共 18 個）**：
  - `ParamArm{Side}ShoulderX` / `ShoulderY`（`-25..+25`, default `0`）：肩關節平移（帶動整條子鏈）
  - `ParamArm{Side}UpperAngle`（`-45..+60`, default `0`）：上臂繞肩心旋轉
  - `ParamArm{Side}UpperDepth`（`0..1`, default `0`）：上臂 1D 軸向透視縮短（直段縮短至 `0.62×`，肘心同步上移 `L_UPPER * 0.38`，袖寬不變）
  - `ParamArm{Side}ElbowAngle`（`-195..+195`, default `0`）：前臂繞肘心旋轉，同時驅動三段式 `ElbowInk` / `ElbowTip` / `ElbowFold` 條件透明度
  - `ParamArm{Side}ForearmDepth`（`0..1`, default `0`）：前臂 1D 軸向透視縮短（直段縮短至 `0.65×`，腕心同步上移 `L_FOREARM * 0.35`，袖寬不變）
  - `ParamArm{Side}CuffSlide`（`-45..+70`, default `0`）：僅延展／微縮前臂藍色直段長度（保護圓肘帽與象牙袖口不變形）
  - `ParamArm{Side}WristAngle`（`-45..+45`, default `0`）：手掌繞腕心旋轉
  - `ParamArm{Side}HandShape`（Right `0..5` 對應 `Hand01,03,05,08,09,11`；Left `0..4` 對應 `Hand02,04,07,10,12`）：在各整數值 `±0.15` 設階梯 keyform，消除手型半透明重影
- **特殊表現參數（3 個）**：
  - `ParamArmRightOpenCuff`（`0..1`, default `0`）：`0` = `ForearmSideR` + 三段手肘；`1` = `ForearmOpenFrontR/BackR` 3D 開口袖
  - `ParamArmRightIndexCurl`（`0..1`, default `0`）：`Hand08` 食指指節微彎（`-18°`）
  - `ParamMouthThink`（`0..1`, default `0`）：開啟思考閉嘴 + 無光暈膚底遮罩；已與 `ParamMouthOpenY` 建立交叉表（`0.0 → 1.0`、`0.08 → 0.5`、`0.16..1.0 → 0.0`），說話時自動平滑讓位給 v11 開口

### 5.2 全 7 標準姿勢精校參數表（來源：`define_seven_poses()` in `tools/prepare-v2-anatomy.py` → `models/v2-anatomy/pose-presets.json`）

原圖位於 [ai_voice_assistant/assets/states/layers/](../../ai_voice_assistant/assets/states/layers/)（5 狀態共 30 格，按 SHA-256 去重後為 16 張獨立原畫；見 [inventory.json](references/inventory.json) 與 [frame-hands.json](authoring/standard-hands/frame-hands.json)）。

| 姿勢鍵值 / 狀態 | 中文標籤 | 右臂 `(sx, sy, upper, uDepth, elbow, fDepth, cuff, wrist, hand, openCuff)` | 左臂 `(sx, sy, upper, uDepth, elbow, fDepth, cuff, wrist, hand)` | 臉部特調與接觸重點 |
|---|---|---|---|---|
| `idle_listen_1` (IDLE_LISTEN, 10格) | 待機交握 | `(-2, 2, 4, 0, -71, 0.42, -10, -3, Hand01, 0)` | `(2, 2, -4.5, 0, 51, 0.28, -18, 6, Hand02)` | 右掌真正包覆交握於左裸腕上方，零斷腕 |
| `collecting_1` (COLLECTING, 4格) | 靠耳收音 | `(-2, 0, 19.5, 0.78, -173, 0.02, -24, 5, Hand03, 0)` | `(4, 0, -3.5, 0, 0, 0, 56, 0, Hand04)` | 右臂軸向縮短抬肘貼耳；左直臂無縫銜接垂手 `Hand04` |
| `sending_1` (SENDING, 5格，含 `sending_5`) | 托腮等待 | `(10, -4, -1.5, 0.04, -152, 0, -24, -3, Hand05, 0)` | `(2, 4, -2, 0, 87, 0, -18, 0, Hand10)` | `ParamMouthThink=1`、`ParamMouthWidth=-0.95`；`sending_5` 加 `ParamAngleY=-3.5, ParamHeadTilt=-3.2, EyeOpen=0`；指尖輕抵下巴、右肘穩托左拳、零肩落差 |
| `hot_listen_1` (HOT_LISTEN, 3格) | 雙手靠下巴 | `(10, -4, -2.5, 0.08, -152, 0, -30, -2, Hand05, 0)` | `(-10, -4, 2.5, 0.08, 152, 0, -30, 2, Hand07)` | 對稱雙手靠下巴 |
| `speaking_1` (SPEAKING, 8格) | 舉食指 | `(2, 2, 1, 0, -177, 0.22, 0, 0, Hand08, 1)` | `(2, 4, -2, 0, 87, 0, -18, 0, Hand10)` | 右臂啟用 3D 開口袖 + 左拳托肘，`ParamMouthOpenY=1` |
| `speaking_3` (SPEAKING) | 靠胸 | `(-2, 2, 7.5, 0, -152, 0.14, -28, -5, Hand09, 0)` | `(4, 4, -3, 0, 88, 0, -20, 0, Hand10)` | 右掌順直靠胸、`wrist_deg=0` 消除左袖口下緣露膚縫 |
| `speaking_7` (SPEAKING) | 攤掌 | `(0, 2, 1.5, 0, -181, 0.16, 0, -3, Hand11, 1)` | `(6, 4, -3.5, 0, 89, 0.10, -22, 0, Hand12)` | 右臂啟用 3D 開口袖，腕尾實心嵌入 `69.6 px` 無空洞 |

---

## 六、生物力學轉場引擎與測試 API（`viewer/v2-anatomy.ts`）

`viewer/v2-anatomy.ts` 處理所有 **42 條有向姿勢轉場**、中途打斷（透過 `snapshotLiveParams()` 即時接管當下關節狀態）與音訊驅動嘴型：

1. **動態轉場時長**：依最大肘／肩角位移計算 `duration = clamp(0.48, 0.96, 0.38 + maxDelta / 245)`。
2. **由近到遠的層級重疊動態（Overlapping Action）**：
   - 移動幅度較大的主導臂先行，副手延後 `5%`（`rLag` / `lLag`）。
   - 各層節點採錯開的 `minJerk`（五次多項式 `u³(10 - 15u + 6u²)`）區間：
     - 肩部（`ShoulderX/Y`, `UpperAngle`, `UpperDepth`）：`[0.00 + lag, 0.86 + lag*0.5]`
     - 前臂（`ElbowAngle`, `ForearmDepth`, `CuffSlide`）：`[0.04 + lag, 0.94 + lag*0.5]`
     - 手腕（`WristAngle`, `IndexCurl`）：`[0.10 + lag, 1.00]`
     - 臉部與表情：`[0.06, 1.00]`
3. **有限界手腕慣性拖曳**：`drag = clamp(-5.5, 5.5, -vel * 0.032)`（其中 `vel = Δelbow * minJerkVel(rawT)`）。刻意限制在 `±5.5°` 內，保有柔和重量感同時確保手腕絕不偏出袖口外緣。
4. **語境感知離散切換（`computeSwapTimes(from, to)`）**：
   - 右臂從低處舉起至高舉姿（`elbow < -125°`）：延後至 `tHandR = 0.72`（開口袖／靠耳）或 `0.64`，`tOpenCuff = 0.72`，避免半空橫向舉食指。
   - 右臂從高舉放下：提早於 `tOpenCuff = 0.24` 關上開口袖，若非進交握則於 `tHandR = 0.28` 收手；若進交握則延後至 `0.66..0.70` 才切出 `Hand01` 避免空拳漂浮。
   - 雙高舉姿之間互切（如 `speaking_3 ↔ speaking_7`）：開開口袖 `0.60`、關開口袖 `0.36`。
   - 左臂垂手 `Hand04`：抬起時提早 `tHandL = 0.24` 收指，放下時延後 `tHandL = 0.74` 才切回直垂手。
5. **物理避讓弧、轉場眨眼與待機微動**：
   - 進出 `idle_listen_1` 交握：右肘 `-9° * sin(πt)`、右上臂 `+3.5° * sin(πt)` 輕提解開／覆上。
   - 涉及左拳托肘（`Hand10` 且 `elbow > 70°`）：右上臂 `+5.5° * sin(πt)`、`UpperDepth +0.05 * sin(πt)` 輕抬讓開。
   - 重大表情／動作切換且起迄雙眼睜開：在 `rawT ∈ (0.22, 0.54)` 自動加一次自然眨眼。
   - 到位後非測試狀態（`playing && !deterministicFreeze`）：`ParamBreath` 呼吸、頭部細微漂移、自由右臂微浮動與每 `3.2..5.4s` 隨機眨眼。
6. **自動化測試與錄影專用掛鉤 `window.v2Inspection`**（呼叫後自動設 `deterministicFreeze = true` 確保截圖／錄影 100% 決定性）：
   - `setPoseInstant(poseKey)`：瞬間切至指定姿勢並 `model.update()`
   - `setParams(map)` / `clearOverrides()`：強制覆寫／清除任意參數（如測 `ParamMouthOpenY: 0.8`）
   - `transitionTo(targetKey)`：啟動真實時間轉場
   - `setTransitionProgress(fromKey, toKey, rawT)`：精準停在 `rawT ∈ [0..1]` 任一轉場進度格
   - `snapshot()`：回傳 `{ loads, canvasInfo, params, meshes }` 供幾何剛體掃描驗證

---

## 七、工具鏈、快速迭代捷徑與完整重建／錄影／打包指令

### 7.1 「我要改什麼 → 要跑哪幾步？」決策矩陣（最省時間）

| 想修改的內容 | 編輯檔案 | 最短必跑指令 | 預計耗時 |
|---|---|---|---|
| **轉場曲線、切換時機、避讓弧、互動頁 UI** | `viewer/v2-anatomy.ts`、`v2-anatomy.html` | `npm.cmd run build` | ~1 秒 |
| **姿勢角度、實體接觸、表情／嘴寬預設** | `define_seven_poses()` in `tools/prepare-v2-anatomy.py` 及／或 `faceParams()` in `tools/package-v2-anatomy.mjs` | 若只改 `parts-spec.json` 內的 `poses`（或重跑 `prepare-v2-anatomy.py`）→ `node tools/package-v2-anatomy.mjs` → `npm.cmd run build`（**免重跑 WSL rig！**） | ~5 秒 |
| **骨架 Keyform、景深縮短率、手肘顯隱角、繪製層序**（未改 PNG） | `tools/rig-v2-anatomy.py` | WSL `rig-v2-anatomy.py`（命中 `v2-imported-base.psd2live` 快取）→ `node tools/package-v2-anatomy.mjs` → `npm.cmd run build` | ~3.5–5 分鐘 |
| **原畫貼圖、切圖、手腕對中、袖口形狀、肘摺線圖** | `authoring/v2-anatomy/raw/*`、`tools/prepare-v2-anatomy.py` | `prepare-v2-anatomy.py` → WSL `rig-v2-anatomy.py`（SHA-256 變動自動重匯 26 圖）→ `package-v2-anatomy.mjs` → `npm.cmd run build` | ~6–7 分鐘 |

> **注意**：`prepare-v2-anatomy.py` 每次執行會重寫 `parts-spec.json` 與 `parts/*.png`；直接手工改 `parts/*.png` 下次會被覆寫。另外，PSD2Live 匯出永遠會覆寫 `models/v2-anatomy/original.model3.json`，所以每次跑完 `rig-v2-anatomy.py` **務必**接續跑 `node tools/package-v2-anatomy.mjs` 與 `npm.cmd run build`（`build` 內含 `prepare:assets` 會把模型同步到 `public/generated/models/v2-anatomy/`）。

### 7.2 完整重建指令（Windows PowerShell 5.1）

```powershell
Set-Location .\prototypes\live2d_character_lab
$labPython = (Resolve-Path '..\..\ai_voice_assistant\venv\Scripts\python.exe').Path

# 1. 切出 26 件 RGBA 部件 + SharedSkinV2.png + envelopes + parts-spec.json + 前測 4 張審查圖
& $labPython -X utf8 -B tools/prepare-v2-anatomy.py

# 2. WSL2 PSD2Live 3.6.7 建構 3 層骨架、保留 v11 臉部並匯出 models/v2-anatomy/original.moc3
#    （務必加 PYTHONUNBUFFERED=1 避免 stdout 緩衝看似空白；欲強制重建快取可先刪 authoring/v2-anatomy/v2-imported-base.json）
wsl.exe -d Ubuntu-24.04 --user nobody --exec env PYTHONUNBUFFERED=1 PSD2LIVE_MCP_TIMEOUT=900 python3 -B tools/rig-v2-anatomy.py
if ($LASTEXITCODE -ne 0) { throw 'Upper body rig failed' }
node tools/pack-v2-legs.mjs
if ($LASTEXITCODE -ne 0) { throw 'Lower body registration failed' }
wsl.exe -d Ubuntu-24.04 --user nobody --exec env PYTHONUNBUFFERED=1 PSD2LIVE_MCP_TIMEOUT=900 python3 -B tools/rig-v2-legs.py
if ($LASTEXITCODE -ne 0) { throw 'Full body rig failed' }

# 3. 寫入 7 組 Gesture_* + 16 組 Reference_* motion、pose-presets.json 並更新 original.model3.json
node tools/package-v2-anatomy.mjs

# 4. 同步資產到 public/generated/ 並編譯前端
npm.cmd run build
```

### 7.3 自動化驗證、審查圖與 24 fps MP4 實拍錄影

請先在另一個視窗啟動伺服器（`npm.cmd run dev` 在 `5187`，或 `npx vite preview --host 127.0.0.1 --port 5199`），再執行：

```powershell
$env:LAB_URL = 'http://127.0.0.1:5187'

# 1. 前端單元測試（5/5）
npm.cmd test

# 2. 官方 Cubism Web SDK 5-r.5 剛體掃描、單例驗證、說話覆蓋與截圖（輸出 sdk-check.json 與 .cache/v2-native-captures/）
node tools/check-v2-anatomy.mjs

# 3. 合成 4 張官方 SDK 目視審查圖（輸出 reports/v2-anatomy/*-sdk.jpg）
& $labPython -X utf8 -B tools/review-v2-anatomy.py

# 4. 錄製 10 段代表轉場 + 7 姿勢停留（共 290 幀 @ 24 fps，使用 venv 內建 PyAV，免安裝外部 ffmpeg）
node tools/record-v2-video.mjs
& $labPython -X utf8 -B tools/encode-v2-video.py .cache\v2-video-frames reports\v2-anatomy\transitions-demo.mp4 24
```

> **AI 視覺審查技巧**：多模態工具讀 `.mp4` 時通常以 ~1 fps 抽幀，可能漏掉 0.2s 內的瞬時穿幫（例如手型切換那一格）。要抓中段細微問題，請額外從 `.cache\v2-video-frames\` 把關鍵轉場的第 `1, 3, 5, 7, 9, 10, 12, 14, 18` 格拼成 3×3 高密度拆格圖，並對 7 個姿勢的手腕／袖口／手肘／下巴切 1:1 原解析度放大圖目視確認。

### 7.4 重打包 Runtime ZIP 與更新 `package-check.json`

每次重出 `.moc3` 或 motion 後，執行以下 PowerShell + Python 片段更新可交接壓縮包與雜湊記錄：

```powershell
@'
import hashlib, json, zipfile
from pathlib import Path

lab = Path.cwd()
src = lab / 'models/v2-anatomy'
out_zip = lab / 'reports/v2-anatomy/governess-v2-cubism-runtime.zip'
proj = lab / 'authoring/v2-anatomy/governess-v2-anatomy.psd2live'

files = sorted(p for p in src.rglob('*') if p.is_file() and p.name != 'export-warnings.json')
with zipfile.ZipFile(out_zip, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
    for p in files:
        zf.write(p, p.relative_to(src).as_posix())

sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
meta = {
    'moc3_sha256': sha(src / 'original.moc3'),
    'zip_sha256': sha(out_zip),
    'project_sha256': sha(proj),
    'runtime_file_count': len(files),
}
(lab / 'reports/v2-anatomy/package-check.json').write_text(json.dumps(meta, indent=2) + '\n', encoding='utf-8')
print(json.dumps(meta, indent=2))
'@ | & $labPython -X utf8 -
```

---

## 八、已驗證結果、量化指標與版本錨點（SHA-256）

### 8.1 v2-r4 官方 Cubism Web SDK 5-r.5 實測結果（`reports/v2-anatomy/sdk-check.json`）

- 單一模型實例：`loads = 1`，`pageErrors = []`
- 手型乾淨度：全 7 姿勢皆僅顯示指定左右一對手型，`partialHands = []`
- 全角度剛體掃描（肩 `-35°..+25°`、肘 `-180°..+180°`、腕 `-30°..+30°`）：
  - `maxHandSpanDriftPx = 0.000119 px`
  - `maxTorsoDriftPx = 0`
  - `maxOppositeDriftPx = 0`
- 全景深掃描（`UpperDepth`、`ForearmDepth` `0..1`，44 組軸向 deform batch 全數啟用）：`maxSleeveWidthDriftPx = 0`
- 腕部對齊與嵌入：全 14 組姿勢臂腕心偏移 `< 2 px`（`Hand01`/`Hand02` 為 `0.0 px`），袖口實心嵌入深度皆 `>= 62 px`
- 閉眼托腮說話交接（`sending_5` + `ParamMouthOpenY = 0.8`）：`mouthThinkOpacityWhenSpeaking = 0`
- 前端建置與測試：`npm.cmd run build` 通過、`npm.cmd test` 5/5 通過
- PSD2Live 匯出警告：[models/v2-anatomy/export-warnings.json](models/v2-anatomy/export-warnings.json) 共 **105 筆**（屬 PSD2Live 既有轉檔資訊，待桌面 Cubism Viewer / Editor 實開複驗）

### 8.2 檔案與 SHA-256 錨點（2026-12-12 實盤核驗）

- **v2-r4 Anatomy Rig（目前活躍）**：
  - `models/v2-anatomy/original.moc3`（與 `public/generated/models/v2-anatomy/original.moc3` 一致）：
    `257cf9b7238043cb3a6931fc04b8273de7c371409a593a57487b3003bee892c8`
  - `reports/v2-anatomy/governess-v2-cubism-runtime.zip`（38 檔）：
    `0e6cd537a110980add34afa7a9fb72ef2b5507c94c55a4f7e7b94c87343409f8`
  - `authoring/v2-anatomy/governess-v2-anatomy.psd2live`：
    `8bee9d5bc38c1f20a86994660562fc5e8b08efccd4111b2f31f88a36604a395e`
- **v2-r1 Anatomy Rig（初版剛體對照備份，`reports/v2-anatomy/r1-baseline/`）**：
  - `original.moc3`：`0fd7ce7676ed9c5e2d479a0f1db7ea358976a777786576c54ace5bc0a305052b`
  - ZIP：`2df38caf2c0a1554628822bcc5071bd9e1edf06e6c84358deb77e843a0506075`
- **v1 Seven Poses（完整未動基準）**：
  - `models/seven-poses/original.moc3`：`5b1a12872e11d15518ac6a398111794d9cad7ecacab993f9d1cc0e4a40be34e2`
  - `reports/g2/seven-poses/governess-cubism-runtime.zip`：`9ce72e6bfd97cd38d2f29f05c7e1f956684f3aaf5551876dadcbf341d23924c2`
- **歷史臉部里程碑**：v5 閉眼、v6 視線、v7 嘴型、v8.1 眉尾、v9 頭頸側傾（快照在 `authoring/checkpoints/`，v11 為統一回歸基準，詳見 [ACCEPTANCE.md](ACCEPTANCE.md)）。

---

## 九、PSD2Live 3.6.7 與實戰避坑紀錄（請務必閱讀）

1. **已掛入 Rotation Deformer 的網格，`mesh_get_topology` 回傳父層局部座標**：將網格放進 `ShoulderRot`/`ElbowRot`/`WristRot` 後再讀 `mesh_get_topology`，`items` 的 `(x, y)` 是相對父節點的局部座標（如 `y ∈ [-69.3..485.3]` 而非畫布 `755..1309`）。若拿畫布 `PARTS[name]["y"]` 去算 `axial_shaft_offset`，會讓全部頂點位移靜默為 0！**解法**：直接取 `top_y = min(y for _, _, y in topo["items"])` 並加 `assert len(defs) > 0`。
2. **巢狀 Rotation Deformer 移動必須帶 `space: "local"`**：`rig_edit_structure` 的 `move` 對 `kind: "rotation"` 必須指定 `'space': 'local'`；用 `add_to: "parent_of_deformer"` 建立時已自動掛上父層，勿再重複 move。對 `kind: "mesh"` 則禁止傳 `space: "local"`。
3. **切勿把新 Deformer 掛在 v11 既有的 Warp Deformer 下**：先前把 `MouthThink` 掛在 v11 `SpeechMouthWidth` 下，經 `preserve-gesture-face.py` 還原後因局部座標系錯位導致網格飛出畫外。正解是掛在 Root 建兩層 `MouthThinkXY → MouthThinkTilt`，依實測 v11 `ArtMeshMouthClose` 在 `AngleX(±6)/AngleY(±4)/HeadTilt(±6)` 的位移量打點。
4. **手型 `wrist_local` 必以實測裸腕中軸自動置中 + 深度入袖**：原 `standard-hands/elbow-length/registration.json` 的註冊點曾讓 `Hand01` 偏移 `+29 px` 造成斷腕、`Hand11` 尾長過短造成 `speaking_7` 露洞。必須量測每個手型 `wy-80..wy-45` 裸腕中點為 `wx`、腕尾延展至 `166 px`（寬 `<= 82 px`）、確保全姿勢 `tuck >= 62 px`，且動態轉場手腕慣性拖曳不超過 `±5.5°`。
5. **三段式手肘幾何條件**：彎曲角 `θ` 下，僅 `φ ∈ [-180°, -180°+θ]` 屬於真正外側肘輪廓；且內肘布摺在 `140°..180°` 深彎時會轉到外緣變成多餘小勾。拆為 `ElbowInk`（`15°..42°`）、`ElbowTip`（`92°..140°`）與 `ElbowFold`（僅 `50°..105°` 顯示、`>=135°` 淡出至 0）才在 `0°..180°` 全段自然。
6. **`MouthThinkMask` 必須直接取樣無嘴版 v11 底圖**：單一純色 RGB 會有 2–5 階色差在臉頰形成淡白橢圓光暈；直接裁切 `SharedSkinContinuous-hair-v11.png` 並在 `sending_*` 設 `ParamMouthWidth = -0.95` 收緊底層笑嘴角即可 100% 隱形。
7. **小面積細節圖檔必先 `trim_and_save`**：PSD2Live 匯入透明 PNG 會自動裁去外圍透明邊界；若接著用未裁切高度呼叫 `layer_set_canvas_rect`，會把圖樣縱向拉爆（`ElbowInk` 曾因此被拉長 4.45 倍）。非 envelope 小圖一律先裁透明邊並以裁切後 bbox 算 `pivot_local`。
8. **PSD2Live MCP 細節**：`workspace_inspect` 的 `limit` 上限為 `64`；drawable 繪製順序位於 `static["draw_order"]`；`workspace_get_operation` 參數鍵名為 `id`；所有隱藏手型在每個端點都必須寫滿 `opacity = 0` keyform；`layer_import_images` 應一次批次匯入並善用 `v2-imported-base.psd2live` 快取。

---

## 十、環境、資產移交與 Git 狀態注意事項

- 同一本機工作區可直接接手所有工程。換機或 fresh clone 時，請注意 [prototypes/live2d_character_lab/.gitignore](.gitignore) 已排除以下本機資產（未進 Git）：`authoring/`、`models/`、`vendor/`、`.cache/`、`public/generated/`、`dist/` 與 `reports/**/*.mp4`。
- 換機繼續製作需複製：
  - `authoring/polish-v11/`（已核准臉部基準）
  - `authoring/v2-anatomy/`（含 `raw/`、`parts/`、`.psd2live` 工程、快取與 `r1-baseline/`）
  - `authoring/standard-hands/elbow-length/`（註冊手型基準）
  - `authoring/seven-poses/`（v1 對照基準）
  - `.cache/psd2live-linux-v3.6.7/PSD2Live-3.6.7-linux-x64.tar.gz`（WSL2 Ubuntu 24.04 使用 `vendor/mcp_proxy.py` 操作）
  - `vendor/cubism/`（官方 Cubism Web SDK / Core）與 `fixtures/audio/`（測試音檔）
- **Git 工作區現況（截至 2026-12-12）**：整個 `prototypes/live2d_character_lab/` 的 v1 與 v2 變更皆尚未 commit。日後若使用者要求 commit，務必先從 repo 根目錄執行 `powershell -ExecutionPolicy Bypass -File .\scripts\pre_git_audit.ps1` 並確認看到 `[OK]`。相關規範見 [實驗室規則](AGENTS.md)、[環境說明](README.md)、[第三方資產](THIRD_PARTY.md)。

---

## 十一、歷史規劃與當時的已知邊界（進度以文件頂部為準）

### 已知邊界（下一位 Agent 繼續精修時可優先關注）

1. **全 42 條轉場尚未逐條自動掃描**：目前 `transitions-demo.mp4` 涵蓋 10 條最具代表性與高風險的跨狀態轉場（並已逐格目視確認），但剩餘 32 條有向組合尚未做自動化防穿模／手型切換時機全覆蓋驗證（屬於 G3 核心工作）。
2. **`sending_5` 的觸發方式**：目前在 `v2-anatomy.html` 中 `sending_5`（閉眼托腮）位於 30 格來源原畫下拉選單，7 顆頂部快速姿勢鈕對應的是 7 個標準代表姿勢（含睜眼 `sending_1`）。未來進入 G3/整合時，需決定 `sending_5` 是當作 `sending_1` 上的表情覆蓋（overlay）還是獨立狀態格。
3. **極端未見角度**：若未來新增姿勢超出目前 7 組預設（特別是 `UpperDepth > 0.8` 或 `ElbowAngle` 反向正角），需目視確認肩縫線與三段式手肘在極端角下的平滑度。

### 歷史里程碑檢查表（v2-r4，現況以文件開頭及 PLAN.md 為準）

| 階段 | 狀態 | 具體待辦與驗收標準 |
|---|---|---|
| **G0、G1** | 已完成 | 原畫盤點、原生匯出與官方 Web SDK 播放驗證完成。 |
| **G2（目前）** | 候選就緒待終審 | 1. 使用者於 `http://127.0.0.1:5187/v2-anatomy.html` 與 `transitions-demo.mp4` 實機目視驗收 v2-r4，回報任何殘餘微調需求。<br>2. 以官方桌面 **Cubism Viewer (for OW)** 實開 [governess-v2-cubism-runtime.zip](reports/v2-anatomy/governess-v2-cubism-runtime.zip)，並於 **Cubism Editor** 檢視 `.cmo3` 回編與 `export-warnings.json`（105 筆）。 |
| **G3** | 引擎已建置，待全覆蓋驗證 | 1. 對全部 **42 條有向轉場** 建立自動化路徑與手型切換審核（含影片／高密度拆格抽檢）。<br>2. 補完五狀態 20 條對話切換實錄與高頻中途打斷壓力測試。<br>3. 視最終整合端需求，評估是否將部分轉場烘焙成原生 `.motion3.json`。[轉場校準參考](reports/transition-study/calibration/README.md) |
| **G4、G5、主程式整合** | 待 G3 通過後啟動 | 在同一版本驗證未見姿勢、長時間播放穩定度、效能延遲與跨機可攜性；產出五狀態對話、七姿勢往返與至少 1 分鐘連續說話實播供終審。G5 通過後再接入主程式（`ai_voice_assistant/`）的狀態事件、真實音訊播放時鐘、打斷機制與靜態／動圖回退路徑。[總規劃](PLAN.md) · [驗收條件](ACCEPTANCE.md) |
