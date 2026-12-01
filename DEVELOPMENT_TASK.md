# Codex 開發任務：Discord 醫學問答 → 圖文報告 → 自動寄信

## Goal
在 `/Users/morgan/medical-answer-email-workflow` 實作一個可執行、可測試的本機 MVP，讓既有 Hermes/Discord 對話流程可以把「問題 + 完整 AI 回答」交給本專案，產生適合手機閱讀的 Discord 內容與保留表格的 HTML 報告，並可透過 macOS Mail 寄送與歸檔。

## Scope（本輪必做）
1. 使用 Python 3.11 標準函式庫優先；若確有第三方依賴，使用 `uv` 建立專案 venv，並說明必要性。
2. 建立清楚的核心資料模型：question、answer_markdown、model、created_at、conversation/thread metadata、可選附件資訊。
3. 實作 Markdown 到安全 HTML 報告的最小轉換：標題、段落、粗體、清單、連結、程式碼區塊、Markdown 表格。所有未信任內容必須 HTML escape；不可允許任意 HTML/script 注入。
4. 實作 Discord 呈現規劃器：將長回答依段落安全拆成每段不超過可設定上限的訊息；不要在 fenced code block 中間切斷。表格可在 Discord 以簡要文字提示，完整表格保留於 HTML 附件。
5. 實作檔案輸出與狀態：`data/pending/`、`data/sent/`、`data/failed/`、`data/logs/`；原子寫入；每項工作有不可碰撞 ID；保存原始 Markdown、HTML、metadata JSON；失敗不可遺失內容。
6. 實作寄信 adapter：
   - 預設 `--dry-run`，絕不寄信。
   - macOS Mail + AppleScript adapter 只能在明確 `--send` 時執行。
   - 收件者與寄件帳號不得硬編碼；從不納入版本控制的本機 config 或環境變數讀取。
   - AppleScript 參數必須安全傳遞，不可用字串拼接造成注入。
   - `send` 成功只定義為 Mail 接受工作，文件中清楚說明不代表最終送達。
7. 提供 CLI，至少支援：
   - 從 JSON 檔 ingest 一筆問題/回答；
   - dry-run 產生 artifacts 並列出 Discord 分段；
   - 明確 send；
   - inspect job；
   - retry failed（必須顯式指定 job，不可無限自動重送）。
8. 建立 Hermes 整合設計與最小 adapter：優先使用專案內、可單獨測試的 adapter/tool wrapper，不要直接修改目前 `~/.hermes` 或重啟 gateway。先檢查本機 Hermes plugin/tool 介面；若能不侵入地提供 project-local tool/plugin 範本就建立，否則提供精確部署步驟。目標是未來 Hermes 在完成醫學回答後呼叫一次，把完整回答保存、產生附件並寄信。不得建立第二個 Discord bot，也不得要求使用者複製回答。
9. 撰寫 README：手機端實際 UX、設定、dry-run、測試寄信、部署 Hermes integration、停用/回復、已知差異（Discord 表格、長訊息、API/App 對話不同步、API 費用）。
10. 建立自動測試（可用 `unittest`）：HTML escaping、表格、長訊息拆分、code fence、不重複 job、失敗保存、dry-run 不呼叫 Mail、send adapter 參數安全。

## Preferred UX
- 使用者在既有 Discord thread 只送出一次醫學問題，之後可離開。
- Hermes 回覆仍留在該 thread。
- 後端保存完整 Markdown；Discord 顯示分段版；HTML 附件保留漂亮表格；寄出的信附完整 HTML（可同時附 Markdown）。
- 圖片：本輪需保留附件 metadata 與可嵌入/附加的架構，但不必串接圖片生成 API。不可假裝有生成圖片能力。

## Out of scope
- 不修改 `/Users/morgan/ward_pipeline_runtime`、ward LaunchAgents 或 ward workflow。
- 不建立或設定新的 Discord bot。
- 不自動修改 `~/.hermes/config.yaml`、`~/.hermes/.env`、skills、plugins 或重啟 gateway。
- 不實際寄信，不執行正式收件者測試。
- 不安裝系統級套件，不要求 sudo。
- 不做病歷系統整合、診斷決策、自動醫療建議或病人身分合併。
- 不列印、複製或寫出任何 API key、token、密碼。

## Success criteria
1. 在乾淨暫存資料目錄執行一個 synthetic、無 PHI 的中文醫學問答範例，成功產生 `.md`、`.html`、`.json`。
2. HTML 中的 Markdown 表格成為真正 `<table>`，且惡意 `<script>` 被 escape。
3. Discord 分段全部低於設定上限，code fence 保持平衡。
4. 全部自動測試通過。
5. dry-run 證據證明沒有呼叫 Mail/osascript，也沒有寄信。
6. 專案內有 `CODEX_IMPLEMENTATION_REPORT.md`，列出實際建立檔案、實際執行命令與輸出摘要、測試結果、尚未部署項目和下一個最小步驟。

## Stop conditions
- 如果需要 Discord token、API key、郵件密碼、真實病人資料或互動登入，立即停止該外部步驟；完成可離線開發與測試，並在報告列出 blocker。
- 若 Hermes integration 介面不明確，不得猜測或修改 active profile；改為交付已測試的 project-local adapter 與部署提案。
- 若同一錯誤嘗試兩種修正仍未解決，停止循環，在報告保留錯誤與最小重現。

## Process
先檢視既有 `SIMPLE_PLAN.md`，做小步驟實作；每個重要功能都以測試驗證。完成前執行完整測試與 synthetic dry-run，檢查 diff/檔案列表，避免範圍擴張。不得只交付規劃或 stub。
