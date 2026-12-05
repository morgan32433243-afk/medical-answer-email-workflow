# AGENTS.md — 給 AI 開發代理（Codex、Claude Code 等）的進入點

開始任何工作前，依序閱讀：

1. [`HANDOFF.md`](HANDOFF.md)：專案現況、架構、路徑、部署方式、使用者已做的決定、已知問題。
2. [`TODO.md`](TODO.md)：待辦清單與規格（最高優先：P1「`#筆記` 指令」）。
3. [`README.md`](README.md)：使用者層面的功能說明。
4. [`使用說明.md`](使用說明.md)：給使用者的簡易操作說明；功能或指令改變時要同步更新，並同步 vault 內的複本 `Medicine/醫學問答系統使用說明.md`（使用者同意的例外寫入；無 frontmatter，所以 `#筆記`／`#補充` 不會碰；保留第一行「此為複本」說明）。注意：iCloud Obsidian `Documents/` 的每個子資料夾（Medicine、Clinical Drafts…）都是獨立 vault，放在 `Documents/` 最上層的檔案不屬於任何 vault，手機與 Mac 都看不到。

## 必守規則

- 一律以**台灣繁體中文**與使用者溝通；程式碼、路徑、指令維持原文。
- **不可提交或印出秘密**：`~/.hermes/.env`、`~/.hermes-email/.env`、`~/.codex/`、`local_config.json` 含帳號或 API key。
- **不可處理病人識別資訊**（姓名、病歷號、床號、身分證號）；測試只用合成資料。
- 測試一律使用暫存目錄與暫存 vault（設定 `MEDMAIL_DATA_DIR`、`MEDMAIL_OBSIDIAN_VAULT`），**不可寫入真實 Obsidian vault 或寄出真實信件**。
- 執行測試請用 `~/.hermes/hermes-agent/venv/bin/python`（需要 PyYAML）。
- 修改外掛後，`claude_plugin_staged.py`、`hermes_plugin/__init__.py`、部署位置 `~/.hermes/plugins/medical-answer-export/__init__.py` 必須一致；部署與重啟 gateway 會讓 Discord 斷線數秒，需使用者同意。
- **不可修改 `~/ward_pipeline_runtime/`**（只能唯讀借用科別表）。
- 修改既有專案結構、Hermes 設定或其他專案前，先評估影響並取得使用者同意。
- 不可放寬 AI 引擎權限（例如替 Claude／Codex 開放 shell）而不經使用者同意；詳見 `HANDOFF.md` 第 6 節。
- 完成工作後更新 `HANDOFF.md`、`TODO.md`（含日期與 commit），再 commit 並 push。
