# Sophia r25.04 · Windows 交付審查

**狀態為本機候選，未批准公開。** 開發者從 Git 安裝和一般使用者直接取得可執行版本分開審查。以下是簽收工作項目，沒有代替權利人同意，沒有對外散布許可結論。

## 資料分層

| 層 | 內容與來源 | 處理 |
|---|---|---|
| 愛管家整合 | Python 控制器、回退、Edge 嵌入、狀態與音量，以及專案自製的 viewer、安裝腳本和鎖檔 | 僅納入經審查的程式差異。核對第三方引用與適用標示。 |
| Sophia | JiaHong 為愛管家創作的原創角色。六檔來源為 prototypes/live2d_character_lab/models/v2-anatomy 內的 original.moc3、三張貼圖、pose-presets.json 和 design/clasp-ink-flow.json。 | 六檔已納入 live2d/character，供本專案使用。詳見 [安裝說明](README.md)與[雜湊](stage4.lock.json)。 |
| Live2D | 使用者提供的官方 Cubism SDK for Web 5-r.5。Core、Framework 原始碼、shaders、含 Framework 程式的 session.js 與隨附 notices 分開標識 | 預設只在本機建置。官方 SDK、Core 和編譯後的組合產物不納入 Git 或專案 MIT。不得因安裝器可以建置而推定可再散布。 |
| Windows 產品 | 經批准的主程式、執行環境、角色、允許隨附的 runtime、授權文件及檔案清單 | 核准後才產出。若未取得某層的分發許可，保持使用者自行提供該層或提供動圖模式。 |
| 僅限製作和驗收 | authoring、PSD、CMO、樣例、SDK ZIP、vendor、node_modules、快取、影片、測試音訊及本機審核檔 | 全部排除。私人設定、憑證、工作記憶、語音樣本、紀錄及模型快取一律排除。 |

工具與第三方元件來源見 [第三方紀錄](../prototypes/live2d_character_lab/THIRD_PARTY.md)。雜湊用於識別版本。

## 簽收清單

- [x] JiaHong 已確認 Sophia 為其原創，六個角色檔納入本機 Git 候選，供本專案使用。
- [ ] 發布時核對候選清單及說明，確認發布範圍與第三方組件的檢查紀錄。
- [ ] 依正式發布時的官方條款確認實際發行者、產品類型、規模、所需申請、費用與標示。逐一核對 SDK 根目錄 LICENSE、NOTICE、Core/LICENSE.md、Core/RedistributableFiles.txt、Framework/LICENSE.md，以及組合 bundle、shaders 和 notices 的發行條件。將核准紀錄與版本歸檔。
- [ ] 以乾淨且受審查的提交重建。核對 Node、npm、Vite、SDK ZIP、角色、背景、Python 依賴、Edge 前提、完整第三方清單和所有執行檔的雜湊。對照原有 stage4.lock.json，不得只靠隨包 manifest 自我驗證。
- [ ] Windows 發行包從空目錄按白名單放入核准的組件。若允許預建，普通使用者不需安裝 Node、Vite 或取得完整 SDK。安裝與移除均保留私人設定。另備更新回退、簽章、SHA-256、版本紀錄及授權說明。
- [ ] 在乾淨 Windows 帳戶、無開發快取下驗證啟動、缺檔回退、損壞拒裝、安裝重跑、五狀態與嘴型、手部轉場、白板、全螢幕、重載與卸載。另經授權完成實際語音、插話和喇叭實測。未測項逐項保留。
- [ ] 由發行負責人檢查 staged 清單及差異，執行 scripts/pre_git_audit.ps1 並取得 [OK]。對正式發行檔案另做隱私、憑證、測試與第三方檔案盤點。保存審查人、日期、提交及產物摘要，明確批准後才發布。

| 簽收責任 | 簽收人 | 日期 | 證據／版本 |
|---|---|---|---|
| Sophia 角色來源 | JiaHong | 2026-12-21 | 原創角色，六檔供本專案使用 |
| Live2D 及其他第三方 | 待確認 | — | — |
| Windows 工程及測試 | 待確認 | — | — |
| 發布決定 | 待確認 | — | — |
