# 簡化研究任務：AI 回答統整與自動寄信

## 決定

採用 **單一 Python 3 腳本（只用標準函式庫）+ macOS Mail 的 AppleScript + `launchd` 每 5 分鐘掃描**。

理由：Python 最適合做可測試的檔案整理、文字解析、命名、重試與錯誤紀錄；macOS Mail 若已登入寄件帳號，無須額外安裝套件或在程式保存 SMTP 密碼。Apple 亦支援以 Script Editor／AppleScript 自動建立並寄送 Mail 訊息。`launchd` 的 `StartInterval` 固定掃描比檔案事件監控更能容忍檔案複製尚未完成、短暫斷線與重新登入，流程也較易除錯。

此方案是每位使用者的 **LaunchAgent**，因此 Mac mini 必須維持開機並登入該使用者；首次執行可能需在 macOS 隱私權設定允許終端機或腳本自動控制 Mail。

## 資料夾與檔名

建立一個使用者私有資料夾（例：`~/AI-Medical-Mail/`）：

```text
AI-Medical-Mail/
  inbox/       # 放入尚未處理的 .txt / .md
  processing/  # 腳本執行時暫放，防止重複處理
  outbox/      # 已產生、尚待寄出的統整檔（重試用）
  sent/        # 寄送成功的輸入檔與統整檔
  failed/      # 失敗的輸入檔、統整檔與 .error.txt
  logs/        # workflow.log
```

輸入檔名規則：`YYYY-MM-DD_topic_source.md`，例如 `2026-12-01_sepsis-antibiotics_chatgpt.md`。`topic` 僅用英數、`-`、`_`，不可含病人姓名、病歷號或其他可識別資訊。腳本也可接受 `.txt`；其他副檔名一律略過。

「同一批」定義為一次掃描時 `inbox/` 中所有符合規則且檔案修改時間至少 2 分鐘前的檔案。這個等待時間避免尚未複製完成的檔案被讀取。輸出檔名：`YYYY-MM-DD_HHMM_medical-ai-summary.txt`。

## 輸入內容約定

為維持簡單，來源 AI 回答以可讀文字儲存。建議每份檔案用以下欄位；缺欄不應造成失敗：

```text
問題：...
重點答案：...
來源：
- https://...
日期：2026-12-01
```

腳本只辨識 `問題`／`Question`、`重點答案`／`Answer`、`來源`／`Sources`、`日期`／`Date` 等標題；未辨識的內容仍完整保留在「原始回答」段落，避免錯誤刪減醫療資訊。若沒有日期，輸出 `日期：未提供（檔案日期：...）`。

## 輸出文字格式

```text
AI 醫學問題回答統整
產生時間：2026-12-01 14:05 Asia/Taipei
批次：2026-12-01_1405_medical-ai-summary
檔案數：2

============================================================
[1] 檔案：2026-12-01_sepsis-antibiotics_chatgpt.md
問題：成人敗血症的經驗性抗生素原則為何？
重點答案：...
來源連結：
- https://example.org/guideline
日期：2026-12-01

原始回答：
...

============================================================
[2] ...
```

信件主旨：`AI 醫學回答統整 — YYYY-MM-DD HH:MM`。信件正文只放產生時間、批次名稱與「統整文字檔已附上」；將 `.txt` 作為附件，避免正文太長。

## 元件與寄信方式比較

| 方案 | 初始設定 | 自動化穩定性 | 憑證處理 | 結論 |
| --- | --- | --- | --- | --- |
| **macOS Mail + AppleScript** | 最少：帳號已登入 Mail | 高；依賴登入中的使用者與 Mail 權限 | 由 Mail／macOS Keychain 管理 | **本期首選** |
| Python `smtplib` + SMTP | 需主機、連接埠、認證方式；部分醫院需 OAuth 或應用程式密碼 | 高；不依賴 GUI | 密碼或 token 必須從 Keychain 讀取 | Mail 未設定時的首選備案 |
| Himalaya CLI | 需安裝 CLI、設定檔、通常還需 IMAP/SMTP 與憑證指令 | 可用，但元件與設定較多 | 需另外配置 Keychain／密碼管理工具 | 本期不採用 |

不可把密碼、應用程式密碼或 token 寫進 Python、plist、`.env`（若會進 Git）或日誌。若改用 SMTP，實作任務應以 macOS Keychain 儲存秘密，並以 `security find-generic-password ... -w` 在執行時讀取；Keychain 項目與設定檔皆不納入 Git。

## 腳本行為規格

建議檔案：`workflow.py`，以 `/usr/bin/python3` 執行（實作時先確認實際 Python 路徑）。不要加入第三方 Python 套件。

每次執行：

1. 取得互斥鎖（例如原子建立 `run.lock`）；已有鎖就安全結束，避免重複寄信。
2. 找出 `inbox/` 中合格、穩定至少 2 分鐘的 `.txt`／`.md` 檔，沒有檔案即結束並在日誌記一行。
3. 先原子地移至 `processing/`，解析並產生統整 `.txt` 至 `outbox/`；保留輸入原文。
4. 使用 `osascript` 呼叫 Mail：建立新訊息、設定唯一收件者與主旨、附加統整檔、`send`；檢查程序結束碼與標準錯誤。
5. **僅在寄信指令成功後**，將統整檔和該批輸入檔移到 `sent/<batch-id>/`，並寫成功日誌。
6. 任一步驟失敗，將可移動的該批檔案與統整檔移到 `failed/<batch-id>/`，寫入 `error.txt`（時間、階段、簡短錯誤，不含秘密），並讓腳本以非零結束。後續重送採人工將整批移回 `inbox/`，避免自動重送造成重複信件。

注意：AppleScript 回報「已交給 Mail」不等同醫院伺服器最終遞送；本流程的「成功」定義是 Mail 接受並送出該訊息。若需更嚴格追蹤，另行改採可查詢寄件狀態的 SMTP／郵件服務，不屬本期範圍。

## `launchd` 設計

使用使用者 LaunchAgent：`~/Library/LaunchAgents/com.user.ai-medical-mail.plist`，而不是 root LaunchDaemon。實作時 plist 使用：

- `Label`: `com.user.ai-medical-mail`
- `ProgramArguments`: Python 的絕對路徑、`workflow.py` 的絕對路徑
- `StartInterval`: `300`（5 分鐘）
- `RunAtLoad`: `true`
- `StandardOutPath`、`StandardErrorPath`: `.../logs/launchd.out.log`、`.../logs/launchd.err.log`
- 必要時明確設定 `WorkingDirectory` 與最小 `PATH`。

用 `launchctl bootstrap gui/$(id -u) <plist>` 載入，並以 `launchctl print gui/$(id -u)/com.user.ai-medical-mail` 檢查。固定掃描是本案選擇；不採用 `WatchPaths`，因其在檔案寫入、重新命名或批次複製時容易多次觸發，仍必須自行去抖與鎖定，收益有限。Apple 的文件也將 `StartInterval` 列為 `launchd` 的標準週期執行方式。

若使用者選「每天固定時間彙整寄送」，把 `StartInterval` 改為 `StartCalendarInterval`（時、分），其餘腳本不變。Mac 睡眠時的排程行為應在實機測試；排程若錯過，通常需待下次執行／喚醒後處理。

## 從零開始的實作步驟

1. 建立上述資料夾，設定僅使用者可讀寫的權限；在 `inbox/` 放 2 份無真實病人資料的測試 `.md`。
2. 實作 `workflow.py`：設定集中在檔案開頭或不納入 Git 的本機設定檔，包含根目錄、收件者與寄件帳號名稱（若 Mail 有多帳號）。
3. 實作解析、統整、原子搬移、鎖定、日誌與 `failed/` 錯誤檔；先提供 `--dry-run`，只產生輸出、絕不呼叫 Mail。
4. 實作 AppleScript 寄信函式，先用測試收件信箱人工執行一次；確認附件、主旨、寄件帳號與 Mail 已送出項目。
5. 驗證成功／失敗搬移與人工重送流程後，建立並載入 LaunchAgent。
6. 將實際收件者改為醫院信箱，監看第一個正式批次的日誌與 `sent/`。

## 測試與驗收標準

| 測試 | 預期結果 |
| --- | --- |
| `--dry-run` 處理兩份完整輸入 | `outbox/` 有一份格式正確統整檔；沒有信件、沒有搬移至 `sent/` |
| 輸入缺少來源或日期 | 統整保留原文，並標示未提供；不崩潰 |
| 放入尚在寫入的檔案 | 2 分鐘內不處理；檔案穩定後只處理一次 |
| 正常寄信（測試地址） | Mail 有一封正確主旨與附件；整批進 `sent/`；日誌成功 |
| 模擬 Mail 無法送信／收件者無效 | 整批進 `failed/`；有不含秘密的 `error.txt`；不進 `sent/` |
| 手動連續執行兩次或 launchd 重疊 | 鎖定保證同批最多送一次 |
| 每 5 分鐘排程 | 新檔在 5–7 分鐘內被處理；無新檔時安靜結束 |

正式成功標準：在指定的 Mac mini 使用者登入期間，放入符合規則的測試檔後，系統只寄出一封含完整統整附件的信至指定信箱，所有輸入和輸出進入同一 `sent/<batch-id>/`，且失敗時不會誤標成功。

## 參考

- Apple 說明 Mail 可透過 Script Editor／AppleScript 自動建立並傳送訊息：[Automate tasks in Mail on Mac](https://support.apple.com/en-by/guide/mail/mlhlp1120/mac)
- Apple `launchd` 文件的週期工作與 `StartInterval` 範例：[Creating Launch Daemons and Agents](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/CreatingLaunchdJobs.html)
- Apple 對排程與睡眠行為的說明：[Scheduling Timed Jobs](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/ScheduledJobs.html)
- Himalaya 為 CLI 郵件工具，仍須配置帳號與 SMTP/IMAP：[Himalaya project documentation](https://github.com/pimalaya/himalaya)

## 開始實作前需要使用者回答的資料

1. 收件醫院信箱（是否只有一個收件者）。
2. 用哪個寄件帳號，以及該帳號是否已在這台 Mac mini 的 macOS Mail 設定並可手動寄信。
3. 寄送方式偏好：每有新檔約 5 分鐘內寄一次，或每天固定時間彙整寄送（若後者，提供時區與時間）。
4. 要使用的工作資料夾絕對路徑（或同意使用 `~/AI-Medical-Mail/`）。
5. 是否先以另一個測試收件信箱完成驗證。
6. 若 macOS Mail 未設定：醫院 SMTP 主機、連接埠、TLS／認證方式，以及可安全存入 macOS Keychain 的帳號憑證或 OAuth 設定方式。
