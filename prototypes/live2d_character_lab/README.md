# 愛管家單一 Live2D 模型實驗室

**正式對話視窗使用 Sophia v3-r3。** [Windows 安裝與驗證](../../live2d/README.md) · [製作交接](HANDOFF.md)

G5 第四輪的 v2-r25 審片紀錄保留在 [審片頁](reports/v2-r25/review.html) 與 [驗證及重建說明](reports/v2-r25/README.md)。影片及離線審片包由本機工具產生。

**G2 七姿勢單模型已可獨立試播。** 在原畫影格選單切換待機、收音、托腮、雙手靠下巴、舉食指、靠胸與攤掌，即可對照同一份 Cubism 模型與原畫。播放音檔可檢查嘴型。[原生模型預覽](http://127.0.0.1:5187/seven-poses.html) · [檢查紀錄與可攜模型包](reports/g2/seven-poses/README.md) · [全案里程碑](PLAN.md#9-分階段工作與交付門檻)

這個實驗室用同一個 Live2D 模型驗證五種狀態、七種主要姿勢及播放音訊的嘴型同步，並保留獨立展示與製作工具。

- [完整規劃書](PLAN.md)：範圍、素材、單模型設計、架構、時程、風險與決策門檻。
- [開源 rigging 工具評估](OPEN_SOURCE_RIGGING.md)：PSD2Live 優先試驗，其他工具的用途與限制。
- [驗收清單](ACCEPTANCE.md)：測試案例、量測方法、主觀評分與簽核紀錄。
- [現有素材總覽](references/current_states.jpg)：30 張原始影格的縮圖，僅供比對。
- [素材清冊](references/inventory.json)：原始路徑、尺寸、SHA-256 與盤點版本。

**[標準手型素材庫](authoring/standard-hands/README.md)** 涵蓋五個狀態、七種姿勢與十二種手型，附左右共 24 張透明 PNG、原圖疊圖及逐格配對。

**交握上手與下手已接入原生模型。** 待機交握及「交握 → 托腮」共用標準手型 01、02。上手保留原圖貼近指節網格的外緣，下手的掌緣清除了舊圖殘留的衣料。支撐手半彎時從同一張下手素材沿指節旋轉取樣。托肘接觸的前後圖依袖緣外實際露出的指節對位。[獨立播放器](http://127.0.0.1:5187/shared-face.html?gesture=1&pose=clasp-to-chin&revision=standard-clasp) · [原生工程](authoring/standard-hands/governess-standard-clasp.psd2live) · [Cubism 分件實拍](reports/g2/g2e/standard-clasp-render.png) · [端點原圖疊合](reports/g2/g2e/original-hand-endpoints.png)

## 本機啟動

目前這台電腦的工具、模型與 npm dependencies 已備妥。雙擊 `start-lab.bat`，再開啟 <http://127.0.0.1:5187/>。或在此資料夾執行 `npm.cmd run dev`。伺服器只綁定 localhost。

**目前精修入口：[共用臉部 rig](http://127.0.0.1:5187/shared-face.html)。** 提供左右眼、左右眉高低／角度、嘴形與開口共 8 個控制，可播放連續表情與眨眼，並同時播放測試語音。雙眼皮摺線隨上眼皮下移、淡出；閉眼陰影取自原圖。此頁使用一個臉底、同一份 moc3，沒有切換整頭或 `ParamReferenceFrame`。結構與限制見 [共用臉部製作紀錄](design/SHARED_FACE.md)。

**2026-11-18 美感複查**　[髮緣與日常聆聽 v11](http://127.0.0.1:5187/shared-face.html?polish=1) 沿用 v10 小角度控制。按「播放日常聆聽」觀看視線先移動、頭稍後跟上，以及一次輕點頭。可同時播放語音。深淺底 [髮緣對照](reports/g2/polish-comparison.png) 與 [原速聆聽錄影](reports/g2/listening-v11.webm) 供質感驗收。一般尺寸下髮尾黃綠殘色已減少，右側細髮的線條仍偏硬。

v11 的髮緣修正已存進 [可編輯工程](authoring/polish-v11/shared-face-rig-v11-polish.psd2live)。展示直接載入 `models/polish-face/` 的原生匯出。髮緣素材使用原貼圖在來源畫布的 727 × 901 範圍，讓五官與頭髮維持對位。聆聽動作由 `viewer/listening-pose.ts` 控制，可與音訊嘴型一起播放。

**[G2a 托腮到舉食指](http://127.0.0.1:5187/shared-face.html?gesture=1) 待質感驗收。** 單一 Live2D 模型結合 v11 頭臉、獨立肘腕和三個手型。中間手型與袖口取自 ImageGen 的姿勢參考，端點以托腮及說話原圖校對。暫停或拖曳進度可檢查手肘外框和手掌比例。「與原圖校對」可套用對應端點並疊加 50% 原圖。[連拍](reports/g2/g2a/gesture-silhouettes.png) · [端點疊圖](reports/g2/g2a/endpoint-overlays.png) · [可編輯工程](authoring/gesture-g2a/governess-g2a.psd2live)

G2a 用一個連續網格支撐肩峰到手肘的袖側外框。下放與抬臂時以肘腕旋轉帶動袖口，維持掌指大小，前臂沿長軸少量調整投影。抬臂期間保持收指，腕線接近定位後才伸出食指。

舉食指前，袖片與露出的前臂沿肘腕路徑逐步變形。袖片外框依說話原圖校對，並在手型切換前到位。左右兩側都逐幀檢查從收指到伸指時袖口、前臂的頂點與透明度。[舉食指前後的袖口對照](reports/g2/g2a/point-arm-continuity.png)

下放與抬起共用手掌與袖片，並在 45° 內共用肘腕路徑。整段使用依肩寬換算的肘腕長度。前臂採 ANSUR II 女性樣本的第 75 百分位（251 mm），以配合原圖托腮的接觸點。托腮時移動肘點及支撐手，使彎曲的指節接觸下巴。抬臂越過 45° 後腕點沿固定肘點走等半徑圓弧。左右兩側都逐幀量測上臂投影、肘腕距離和掌長。[比例與托腮對照](reports/g2/g2a/forearm-proportion-and-chin-contact.png) · [ANSUR II 第 8、67 項](https://dacowits.defense.gov/LinkClick.aspx?fileticket=EbsKcm6A10U%3D&portalid=48)

手部校正以原圖的肩峰、解剖腕點與掌指關節作為標記。掌寬取同一掌部區間三條橫切線的平均。兩種手型共用以人體資料換算的尺寸下限，縱向調整作用在掌部，末端食指仍採原圖的長度。人體資料中的平放手掌與插畫手勢的量測方向有差異，因此換算值作為比對參考。 [ANSUR II 原始報告](https://dacowits.defense.gov/LinkClick.aspx?fileticket=EbsKcm6A10U%3D&portalid=48) · [女性消防員手部量測](https://pmc.ncbi.nlm.nih.gov/articles/PMC4681492/#T2) · [原圖與校正尺寸](authoring/gesture-g2a/palm-fit.json)

前臂接近 45° 時，以 ImageGen 姿勢圖上可見的肘側曲線校對袖片。下放與抬臂各有一個局部修形關鍵幀。[參考圖與修整前後](reports/g2/g2a/elbow-45-comparison.png)

G2a 素材由 `node tools/prepare-gesture-g2a.mjs` 產生。用 WSL2 執行 `python3 -B tools/rig-gesture-g2a.py`，以 PSD2Live 3.6.7 產生 `.cache` 內的工程與匯出候選。瀏覽器驗證使用 `npm.cmd run test:gesture`，涵蓋原有臉部網格、袖側外框、端點疊圖及語音與手勢同時播放。[測試結果](reports/g2/g2a/results.json) · [中間姿勢參考](authoring/gesture-g2a/inbetween-pose-reference.png) · [ImageGen 提示詞](authoring/gesture-g2a/inbetween-prompt.txt)

**[G2b 手靠胸前](http://127.0.0.1:5187/shared-face.html?gesture=1&pose=chest&revision=g2b-shoulders) 待質感驗收。** 手從托腮沿較短的弧線移到胸前。前臂和手掌使用連續皮膚網格，各指姿的網格共用肘部 deformer、腕點與掌軸。原圖供收攏與張開端點，ImageGen 提供兩個中間指型。預覽以原生參數 `ParamGestureChestShape` 選擇當格手型，避免展指時疊出兩套指尖。腕部形變分布在關節附近，肘到腕保持同一長度。下方支撐手透過兩段定長骨骼求解肘點。袖口、前臂與手掌共用剛體旋轉，掌面在袖後，接觸的指尖在袖前。靠胸端點沿用托肘接觸，原圖 speaking_3 的下手則已收到腰前。左右手共用同一模型。 [手型參考](authoring/gesture-g2a/chest-unfold-reference.png) · [ImageGen 提示詞](authoring/gesture-g2a/chest-unfold-prompt.txt) · [G2b 可編輯工程](authoring/gesture-g2a/governess-g2b.psd2live)

「正常」速度靠胸 0.88 秒、舉食指 1.18 秒。「慢速檢查」維持 4.8 秒，也能拖動進度定位。靠胸的位移使用 minimum-jerk 曲線緩入緩出，手臂接近定位時接上展指。秒數是依角色動作幅度和關鍵姿勢可讀性選定的動畫節奏。 [Flash 與 Hogan 的手臂運動研究](https://pubmed.ncbi.nlm.nih.gov/4020415/) · [Animation Mentor 的手繪動畫 Timing 實例](https://www.animationmentor.com/blog/timing-the-12-basic-principles-of-animation/)

以 575 px 肩寬換算，前臂長 395.09 px，上臂的參考長 489.84 px，掌長 162.27 px、掌寬 128.68 px，單位皆為原圖座標。靠胸動作的兩個肩點沿鎖骨弧線移動，上臂繞各自肩點旋轉。沿用托腮圖的肩肘距離，靠胸側約 406 px，支撐側約 487.6 px。靠胸手腕的終點因此比上一版往胸口中央移約 52 px、往上約 13 px。腕角以畫面的前臂與掌軸夾角記錄。`npm.cmd run test:gesture` 在雙側動畫鍵及鍵間中點量測肩頭位移、肩肘與肘腕距離、上袖布料標記間距、掌長、腕軸、換手型的透明度和定位，也逐頂點檢查支撐手及袖管是否維持剛性。`npm.cmd run test:gesture:contact` 按 ArtMesh 分層渲染，檢查袖口、肘部和托肘指尖的接觸。 [上臂修正前後](reports/g2/g2b/upper-arm-before-after.png) · [支撐臂修正前後](reports/g2/g2b/support-arm-before-after.png) · [雙側關節中軸](reports/g2/g2b/joint-axes.png) · [正常速度錄影](reports/g2/g2b/chest-motion.webm) · [關節與速度結果](reports/g2/g2a/results.json) · [接觸像素檢查](reports/g2/g2b/contact-checks.json)

**G2c 托腮到攤掌。** 托腮後先由肘帶動前臂離開下巴，手指逐段鬆開，掌面接近側向時換到攤掌圖，再伸直手指。支撐手以兩段定長手臂跟著肘部移動。攤掌的獨立語氣動作從手已抬起開始，前臂繞肘向外帶出 12° 後小幅收回。兩段都可鏡射、拖曳進度、慢放及搭配音訊嘴型。[托腮到攤掌](http://127.0.0.1:5187/shared-face.html?gesture=1&pose=palm-transition) · [攤掌語氣動作](http://127.0.0.1:5187/shared-face.html?gesture=1&pose=palm)

轉場由實驗室播放器驅動同一模型的 ArtMesh。前臂在畫面平面內繞肘旋轉，主動側上臂以固定 489.84 px 骨長和深度角重建兩端投影。手指投影隨掌面翻轉而變化，腕點與掌根在同一條軌跡上。轉場保留托腮側支撐手的接觸位置，攤掌端點的露出部位沿用原生掌面圖。

以相同進度疊圖校正三次手型切換。拇指在掌面側轉時收進輪廓，再隨掌面打開。袖口、前臂和肘部外框各自對齊，腕、掌、肘標記固定在同一骨架。每格只顯示一套手型。用 `npm.cmd run test:gesture:palm-handoffs` 取樣檢查外框差異及新增的網格翻折。量測用前後輪廓互異的面積除以兩個輪廓的聯集面積。放大仍能辨認部分指尖與掌紋換型。[換型前後疊圖](reports/g2/palm-transition/handoff-detail.png) · [輪廓量測](reports/g2/palm-transition/handoff-detail.json) · [骨長量測](reports/g2/palm-transition/results.json)

用 `npm.cmd run test:gesture:palm-transition` 在 Cubism 渲染後檢查左右臂骨長、手部換型、倒放和音訊播放。原生工程中的胸前手型參數已修正純托腮狀態誤顯示其他手型。此版轉場由 `viewer/palm-transition.ts` 計算，原生工程提供模型與既有參數。[原生模型工程](authoring/gesture-g2c/governess-palm-flow.psd2live)

攤掌取自 `speaking_7`／`speaking_8` 的同一手部圖樣，補圓了原圖兩個被截平的指尖。依共用骨架的 395.09 px 前臂長，端點腕部比原圖上移約 50 px。手掌整體平移，保留原圖尺寸與拇指方向。支撐手沿用舉食指的已抬臂姿勢。驗證以 `npm.cmd run test:gesture:palm` 抽查左右側各 51 個進度，含倒放、雙臂骨長、腕掌與各手指尺寸、單次載入及同步語音。[原始座標疊圖](reports/g2/g2c/source-overlay.png) · [腕點對齊疊圖](reports/g2/g2c/hand-overlay.png) · [骨長與鏡射檢查](reports/g2/g2c/results.json)

重建素材用 Python 執行 `tools/prepare-gesture-palm.py`，再於 WSL2 以 PSD2Live 3.6.7 執行 `python3 -B tools/rig-gesture-palm.py`。匯出候選存於 `.cache/gesture-palm-candidate`。播放擷取完成後，以 Python 執行 `tools/gesture-palm-overlay.py` 產生疊圖與原圖定位數值。

**G2d 待機交握與共用軀幹。** 現有的待機、托腮、舉食指、靠胸及攤掌共用頭臉、衣領、胸腹、外套主體和裙身。原本與軀幹畫在一起的說話姿勢素材，裁成另一側衣袖與托肘附近的局部接合片。共用軀幹的未遮擋區來自原圖，交握下面的衣料以另兩張原圖的可見布料對齊補齊。[待機預覽](http://127.0.0.1:5187/shared-face.html?gesture=1&pose=idle) · [可編輯工程](authoring/gesture-g2d/governess-idle-clasp.psd2live)

待機沿用原圖不對稱的交握手勢。左右衣袖各自跟隨定長肩肘腕，兩隻手共用位移維持接觸，上方握手蓋住後方手腕。交握微動約 3.8 秒，可單獨播放，也可用「播放日常聆聽」結合視線、眨眼、點頭和音訊嘴型。[原圖及模型對照](reports/g2/g2d/idle-comparison.png) · [共用軀幹檢查](reports/g2/g2d/shared-torso-poses.png) · [骨長與單模型驗證](reports/g2/g2d/results.json)

重建使用 `tools/prepare-idle-clasp.py`，再於 WSL2 執行 `python3 -B tools/rig-idle-clasp.py`。使用 `npm.cmd run test:gesture:idle` 驗證腕點、指尖、繪製順序，以及五個預覽模式使用同一個軀幹 ArtMesh。共用軀幹與待機微動儲存在原生模型，實驗室播放器負責切換遮擋圖層。

靠胸手勢在實驗室播放器中修整對側肩線。左右側共用同一套鏡射輪廓修正，於手臂靠近胸口時逐步套在肩部衣料邊緣。執行 `node tools/chest-shoulder-test.mjs` 可比對原圖 `speaking_3` 的肩部外輪廓，並檢查左右各 31 幀的三角網格朝向。[肩線前後對照](reports/g2/g2d/chest-shoulder-comparison.png) · [逐格驗證結果](reports/g2/g2d/chest-shoulder.json)

**G2e 交握到托腮。** 轉場約 1.24 秒。兩側從起點沿用托腮的衣袖，衣袖與皮膚各自沿同一條肘腕中軸做剛性運動。袖口以遮擋露出前臂皮膚，衣料修形集中在肘點後方。支撐手從前景衣袖下方滑向手肘，再扣住外側。手掌可獨立換手型，支撐手鬆開時保留原圖可見的指尖。不同姿勢的肘腕畫面距離用深度投影計算，左右使用相同骨長、同一軀幹和模型。靠耳轉場仍待製作。[播放器](http://127.0.0.1:5187/shared-face.html?gesture=1&pose=clasp-to-chin) · [逐格對照](reports/g2/g2e/clasp-to-chin.png) · [端點原圖疊圖](reports/g2/g2e/endpoint-overlay.png) · [骨長、前臂圖案和遮擋驗證](reports/g2/g2e/results.json)

這個轉場沿用原畫的交握手與托腮手。鬆手時，每側從袖口內到前臂、腕、掌根使用一片連續皮膚。手腕兩側的墨線和陰影在製作貼圖時接合。同一腕點帶動兩種指姿。依各原畫的指節方向微調掌面角度，指端繞指節轉動，腕口持續貼合袖緣。在支撐側，指尖保留獨立的前後遮擋，讓手指能繞到袖肘前方。原生轉場使用九個分件，含抬手和托肘各一張中間手型。細部姿勢和交握到托腮的播放控制在 `viewer/clasp-to-chin.ts`。[前一版腕口接合對照](reports/g2/g2e/wrist-motion-before-after.webp) · [腕部修正前後](reports/g2/g2e/wrist-continuity.png) · [輪廓與角速度量測](reports/g2/g2e/wrist-continuity.json) · [原畫端點疊圖](reports/g2/g2e/original-hand-endpoints.png) · [右側實速](reports/g2/g2e/clasp-review-right.webp) · [左側實速](reports/g2/g2e/clasp-review-left.webp)

原畫素材與可編輯工程位於 `authoring/gesture-g2e/`。啟動預覽後執行 `node tools/extract-clasp-support.mjs` 取得托腮原圖層。以具備 Pillow、NumPy、SciPy 的 Python 執行 `tools/prepare-clasp-to-chin.py`，再於 WSL2 執行 `python3 -B tools/rig-clasp-to-chin.py` 匯出模型及 `governess-continuous-wrist.psd2live`。以 `node tools/clasp-to-chin-test.mjs` 檢查雙側骨長、掌軸、換型角速度與口型疊加，以 `node tools/clasp-to-chin-visual-test.mjs` 測量腕口覆蓋及墨線外框。

G2e 的交握與托腮端點沿用原畫。抬手的中間指姿採用依原畫繪製並等比對位的半握手。托肘的中間指姿從原畫支撐手取樣，指端繞掌側固定的指節中心轉動，腕與掌根保留原形。腕部的旋轉過渡位於從腕點向掌側延伸的 48 個原圖像素內。雙側各 501 個進度點的驗證將模型頂點對回原畫。托肘時另以指節為中心，重建可見指段的旋轉與深度。啟動預覽後執行 `node tools/clasp-hand-rigidity.mjs` 即可重測。執行 `node tools/clasp-finger-handoffs.mjs .cache/clasp-hands` 後，可用 `python tools/clasp-hand-shape-overlay.py .cache/clasp-hands reports/g2/g2e` 重建同角度疊圖。[同角度掌形疊圖](reports/g2/g2e/hand-shape-overlay.png) · [逐部件最大偏差](reports/g2/g2e/hand-rigidity.json) · [雙側換指姿慢放](reports/g2/g2e/clasp-inbetween-slow.webp)

托肘採用原畫中可見的指緣與虎口遮擋。原圖腕點沿掌軸向前 143–184 px 為指節彎曲區，更遠的指端作定半徑旋轉。最後接觸時，指節沿掌寬方向的軸向袖後彎，僅指端有深度投影。驗證時一併重建深度分量，核對關節到指端的空間距離。以 `python tools/prepare-clasp-inbetweens.py` 準備中間手型，再用 WSL2 的 `python3 -B tools/rig-clasp-inbetweens.py` 匯出九分件工程。以 `python tools/clasp-support-curl-review.py` 比較腕掌像素及四個可見指尖的墨線位置。[可編輯工程](authoring/gesture-g2e/governess-clasp-hand-inbetweens.psd2live) · [托肘原畫與修正疊圖](reports/g2/g2e/support-curl-proportions.png) · [雙側換型逐格放大](reports/g2/g2e/clasp-inbetween-sequence.png)

G2e 仍待質感驗收。鬆手約 22% 與托肘約 75% 各有一個實心中間手型。20% 與 24.5% 附近依原畫逐指標記拇指、指節與指尖，兩側共用腕部座標。在這兩處及 77.4% 附近，播放器單獨取出前後兩張手圖，在腕部座標下對齊指緣，再依原圖層順序繪製袖口與衣身。從腕點往前 88 個原圖像素內保留原墨線。71.8% 附近仍沿用原有疊化。放大慢看，鬆手時蜷指內側與托肘時掌底仍有較淡的副線。托腮端點的掌寬與蜷指輪廓也可從原畫疊圖看出差異。[抬手放大](reports/g2/g2e/original-lift.png) · [托肘放大](reports/g2/g2e/original-hold.png) · [同姿勢直接疊化與播放器實拍](reports/g2/g2e/clasp-ink-before-after.png) · [墨線與正倒播量測](reports/g2/g2e/clasp-ink-checks.json)

原生模型提供各手型。上述腕掌微調、指節運動和墨線對齊由獨立 Web 播放器執行，單獨載入 .moc3 時無法重現完整轉場。重現量測時，執行 `node tools/clasp-finger-handoffs.mjs .cache/clasp-hands` 擷取左右正播、倒播與分層影格，再執行 `python tools/clasp-ink-review.py .cache/clasp-hands`。若更換原畫或指節位置，使用具備 NumPy、SciPy、Pillow 及 OpenCV 的製作環境執行 `python tools/fit-clasp-ink.py .cache/clasp-hands design/clasp-ink-flow.json` 重建墨線對位資料，再重新擷取畫面驗證。

**轉頭版本：[小角度轉頭／俯仰 v10](http://127.0.0.1:5187/shared-face.html?turn=1)。** 沿用同一模型，轉頭參數限制 ±6、俯仰限制 ±4；可與側傾、眉眼、視線及音訊嘴型組合。「慢速轉頭檢查」「慢速俯仰檢查」可暫停。頸根／肩部固定，眉尾會隨轉頭保留髮際接合。見 [製作與檢查](design/HEAD_TURN.md)、[無聲錄影](reports/g2/head-turn-v10.webm)。

**已通過：[頭頸側傾 v9](http://127.0.0.1:5187/shared-face.html?head=1)。** 同一模型新增 ±6° 頭頸側傾；頸部平滑過渡，肩部固定，既有眉眼／嘴型及音訊可同時使用。「頭頸慢速檢查」可暫停。這一版不含左右轉面、俯仰或完整手勢，髮緣少量背景殘色仍待清理。見 [製作與測試](design/HEAD_NECK.md)、[無聲錄影](reports/g2/head-neck-v9.webm)。

**已通過：[眉尾修正 v8.1](http://127.0.0.1:5187/shared-face.html?expression=1)。** 清掉畫面左側眉尾的髮絲碎片及底圖殘影，新增眉尾局部接合形變，仍為同一臉底、20 個 ArtMesh、15 個控制。「雙眉慢速檢查」可暫停檢查左右眉毛；125 組高度／角度／眉形測試中，另一側眉毛及其餘五官幾何與 v8 完全一致。兩側保留原圖本身的遮擋及弧度差異，疑問預設會刻意抬起單眉。見 [本輪製作紀錄](design/BROW_HAIRLINE.md)、[無聲錄影](reports/g2/brow-v8-1.webm)。

v8 的眼型、眉形控制與說話校準仍保留，完整原圖還原尚未完成；背景與數值範圍見 [眉眼製作紀錄](design/EXPRESSION.md)。

[已通過嘴型的 v7](http://127.0.0.1:5187/shared-face.html?speech=1)：下唇獨立、隨開口移動並保留厚度；有嘴寬控制、可暫停的「慢速嘴型檢查」與「說話表情校對」。63 組嘴型及 21 組眼部回歸通過，已保存 68 份驗收備份。見 [製作紀錄](design/SPEECH.md)、[無聲錄影](reports/g2/speech-v7.webm)。

[已通過視線的 v6](http://127.0.0.1:5187/shared-face.html?gaze=1) 有 10 個控制，可播放連續表情、視線與語音。v5、v6 的模型與驗收備份均保留；通過範圍不擴大到全表情或手勢。見 [視線製作與驗證紀錄](design/GAZE.md)。

v5 修正了半閉眼時眼皮與睫毛分離，以及改嘴角時漏出張嘴細線的問題。預覽提供可暫停的慢速眨眼，以及三張原圖的疊圖／差異校對：展開「與原圖校對」，選參考影格後按「套用目前對應表情」即可比較。[無聲慢速錄影](reports/g2/shared-slow-blink-v5.webm) 可檢查眼皮過渡；目前仍未通過完整原圖還原。

展示包含單一 `.moc3`、五狀態頭身／表情控制、眨眼、呼吸，以及跟隨實際播放音訊的嘴型。可選擇本機音檔，或播放預設的新生成測試語音；暫停、靜音、停止時閉嘴。五個狀態的**七種手勢尚未製作**，按鈕旁會顯示待補件項目。

另有 <http://127.0.0.1:5187/arms.html> 手臂工程試驗，能拖曳檢查「手靠下巴 → 放下 → 抬手」。它只驗證分段骨架，尚未與可動眼嘴合併，也尚未補上托腮／食指差分。換電腦時同時移交 `models/arm-spike-clean/`。

- [G1 實測紀錄](reports/g1/STATUS.md)
- [G2 精修紀錄與方向修正](reports/g2/STATUS.md)
- [五官疊圖校對](http://127.0.0.1:5187/fidelity.html)／[手勢與拇指校對](http://127.0.0.1:5187/hands.html)：兩頁共用 `face-fidelity/original.moc3`，目前僅驗證素材端點；正式方向是共用頭部底圖配合乾淨拆件與連續形變。
- [imagegen 草稿與補件規則](design/IMAGEGEN.md)
- [第三方來源與版本](THIRD_PARTY.md)

## 驗證與重建

### WSL2 試匯出

2026-11-18 在 Ubuntu 24.04.5 LTS（WSL2）用 PSD2Live 3.6.7 Linux x64 開啟 v10 工程副本。v10 和 v11 工程均已重新開啟並匯出，moc3 與三張 atlas 的 SHA-256 全數相符。[v10 驗證](reports/g2/v10-linux-roundtrip.json) · [v11 驗證](reports/g2/v11-linux-roundtrip.json)

從此資料夾執行以下 PowerShell 指令可重跑。套件快取位於 `.cache/psd2live-linux-v3.6.7/`，清除快取後需從 [v3.6.7 官方 Releases](https://github.com/tsunehimatoi/psd2live/releases/tag/v3.6.7) 重新下載 `PSD2Live-3.6.7-linux-x64.tar.gz`。

```powershell
wsl.exe -d Ubuntu-24.04 --user nobody --exec python3 -B tools/verify-turn-wsl.py --polish
```

### 瀏覽器與模型測試

```powershell
npm.cmd ci
npm.cmd run build
npm.cmd test
# 另一個終端已啟動 npm.cmd run dev 時：
npm.cmd run test:browser
npm.cmd run test:fidelity
npm.cmd run test:shared
npm.cmd run test:blink
npm.cmd run test:gaze
npm.cmd run test:speech
npm.cmd run test:expression
npm.cmd run test:brow
npm.cmd run test:head
npm.cmd run test:turn
npm.cmd run test:turn-blink
npm.cmd run test:gesture
node tools/head-turn-test.mjs --polish
node tools/head-turn-blink-test.mjs --polish
node tools/review-polish.mjs
```

瀏覽器測試使用本機 Edge 的獨立 headless instance，不操作日常瀏覽器。結果在 `reports/g1/browser-results.json`；截圖留在同資料夾，未加入 Git。

在新的 checkout 執行 `powershell.exe -ExecutionPolicy Bypass -File tools/setup-tools.ps1` 安裝固定版本工具。請移交本機 `models/` 的匯出與 `authoring/shared-face/head-original.png`，再執行 `npm.cmd run dev` 或 `npm.cmd run build`。眉毛測試另外需要 `models/expression-face-v8/` 的基準版本，手部原圖比對需要 `authoring/source-parts/` 的圖片。這些資產由本機工程產生，Git 僅保存原始碼、設計資料及文字報告。可從保存的分層 PSD 重建主角，使用 `powershell.exe -ExecutionPolicy Bypass -File tools/export-model.ps1 -InputPsd <PSD路徑> -Model governess`。viewer 預期主角使用 `seethrough_output.model3.json`，相容性案例使用 `tml.model3.json`。

可用 `tools/make-demo-audio.ps1` 重建本機語音；執行後再啟動 dev，將音檔複製到展示資產。所有 authoring 工作與 SDK 保持在此 lab，不需要更動主程式的 Python 環境。

本資料夾可先獨立開發。展示程式不得 import 主程式、讀取 config.local.json、使用正式語音樣本或改寫原始素材。外部製作工具只是 authoring dependencies，最終展示以驗證過的 Cubism 模型與 SDK 為基準。
