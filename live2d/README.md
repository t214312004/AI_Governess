# 從 GitHub 安裝 Sophia Live2D · Windows v3-r3

Sophia 是 JiaHong 為愛管家創作的原創角色。隨附的六個角色檔供本專案使用。Live2D SDK 元件依其各自條款處理。Git 不隨附 Core、Framework、預先編譯的 session.js 或驗收錄影。

完成安裝後，愛管家的正式對話視窗會載入角色。尚未安裝時，仍可使用原動圖。以下 PowerShell 指令均從包含 `start.bat` 的專案根目錄執行。

## 1. 準備乾淨的 Windows 環境

從 GitHub 取得包含本頁的完整版本，保留 `live2d/character/` 和 `prototypes/live2d_character_lab/viewer/`。使用 Windows x64、Microsoft Edge 與 WebGL2。請依 [主程式安裝說明](../README.md)準備 Python 環境。若已有愛管家的 venv，可跳過下列兩行。本次驗證使用 Python 3.14.4。

```powershell
python -m venv .\ai_voice_assistant\venv
.\ai_voice_assistant\venv\Scripts\python.exe -m pip install -r .\ai_voice_assistant\requirements.txt
```

安裝或驗證角色不需要登入雲端、填 API 金鑰、開啟麥克風或複製其他人的設定。請保留自己的 `config.local.json` 在本機，勿提交、上傳或放入角色目錄。

## 2. 第一次準備 npm 建置依賴

請使用 Node.js **24.14.0** 和 npm **11.21.2**，先核對版本。空白快取需在允許連接 npm registry 的環境執行一次下列 `ci`，以相同 Windows 使用者及相同 npm 快取完成後續安裝。這會重建 live2d 目錄下的 node_modules。Vite **8.3.8** 與依賴版本、完整性值見 [package-lock.json](package-lock.json)。

```powershell
node --version
npm.cmd --version
npm.cmd ci --prefix .\live2d --ignore-scripts --no-audit --no-fund
```

若 npm 套件已備妥，可跳過下載。離線電腦可在相同 PowerShell 視窗設定 `$env:npm_config_cache` 指向已備妥的 Windows x64 npm 快取。安裝器會在獨立暫存目錄執行離線 ci，缺件時會停止並提示。

## 3. 自行取得官方 SDK

請到 [Live2D 官方下載頁](https://www.live2d.com/en/sdk/download/web/)閱讀條款，決定是否接受後自行取得 **Cubism SDK for Web 5-r.5**。保留官方 ZIP 或解壓出含 Core 與 Framework 的目錄，存放在 Git 工作區以外。安裝器不下載 SDK，也不代為同意條款。其他版本的雜湊不符，請勿自行略過檢查。

## 4. 安裝並驗證

先關閉愛管家。將下列路徑換成自己的 SDK ZIP 位置。程式會自動讀取隨專案附上的 Sophia 素材。

```powershell
.\live2d\install.cmd --sdk "D:\SDK\CubismSdkForWeb-5-r.5.zip"
if ($LASTEXITCODE -ne 0) { throw "安裝未完成，請檢查上方訊息" }
.\live2d\install.cmd --verify
if ($LASTEXITCODE -ne 0) { throw "驗證未通過" }
```

若使用解壓目錄，將第一行換成 `.\live2d\install.cmd --sdk "D:\SDK\CubismSdkForWeb-5-r.5"`。預期驗證訊息為「已安裝 v3-r3，24 個檔案、manifest 與背景均相符」。

## 5. 啟動愛管家

```powershell
.\start.bat
```

在設定視窗保留「啟用 Live2D 角色」，預設為 true。進入對話時會先顯示動圖，模型畫出首格後自動接手。若先檢查角色，可選文字輸入並關閉語音輸出。實際 AI 對話所需設定另依主程式說明辦理。

## 隨附素材與版本

下列六檔隨此版本提供，缺件請從同一版本還原 `live2d/character/`。

```text
live2d/character/
  original.moc3
  original.4096/
    sleeve-light-00.png
    texture_01.png
    texture_02.png
  pose-presets.json
  clasp-ink-flow.json
```

[stage4.lock.json](stage4.lock.json) 固定 SDK ZIP、80 個 SDK 輸入、角色 6 檔、8 個 viewer 原始檔、建置依賴、背景及 24 個執行檔案與 manifest 的 SHA-256。ZIP 必須符合原封存檔雜湊，目錄模式只讀清單內的檔案。建置工具將專案文字換行統一為 LF，在乾淨暫存目錄建置，驗證後才把結果移入 `ai_voice_assistant/assets/live2d`。`session.js` 的 SHA-256 應為 `e13d81215a7aeeaecf59a465ff6774af8c07f022e3949509ef820c6ca76a3088`。清單用於檢查版本一致，請從信任的提交取得。

## 缺件或回退

| 情況 | 處理 |
|---|---|
| 缺少專案檔案、SDK 或 npm 快取 | 安裝器會說明缺件，未完成時不建立有效安裝。可繼續用動圖。 |
| SDK 或貼圖 SHA-256 不同 | 取得對應版本，勿改鎖檔略過。SDK 目錄必須保持官方原始檔案位元組。 |
| 已安裝 | 重跑只驗證既有結果。若損壞或需要重裝，結束程式，將整個 assets/live2d 搬到 checkout 外備份後重裝。不要把備份留在 Git 工作區。 |
| Edge、WebGL2 或渲染失敗 | 繼續顯示動圖。已成功運行後故障會回退，並在同一場對話嘗試恢復一次。 |
| 主動停用 | 在設定的「啟用 Live2D 角色」關閉，或設 ui.live2d_enabled 為 false，重新進入對話。 |

安裝器不變更使用者設定。要還原舊版，關閉程式，先將現有目錄另存至 checkout 外，再將與當時程式相容且已驗證的備份放回原處。素材來源、權限與一般使用者版本的交付條件見 [RELEASE.md](RELEASE.md)。
