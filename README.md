# Discord 醫學問答 → HTML 報告 → Mail hand-off（本機 MVP）

> 📱 **第一次使用請先看 [使用說明.md](使用說明.md)**：手機上在 Discord 的完整操作步驟與常見狀況。

本專案以 Python 3.11 **標準函式庫**實作，沒有第三方依賴、沒有 venv 必要性。它不提供診斷或個別病人建議；輸入前請依機構規範處理 PHI。

## 手機端 UX

使用者只在既有 Discord thread 問一次。未來 Hermes 完成回答後，可呼叫本專案一次：完整 Markdown 會保存，Discord 則取得適合手機閱讀的段落分段。Markdown 表格會以「完整表格在 HTML 附件」提示取代，HTML 報告仍有真實表格。這個 MVP 不建立第二個 bot、不會產生圖片；附件 metadata/嵌入欄位已預留給後續流程。

## 快速開始（完全離線）

```sh
python3.11 -m medmail.cli --data-dir /tmp/medical-demo ingest examples/synthetic_medical_answer.json
python3.11 -m medmail.cli --data-dir /tmp/medical-demo inspect JOB_ID
python3.11 -m medmail.cli --data-dir /tmp/medical-demo send JOB_ID
```

`ingest` 會產生 `pending/JOB_ID/answer.md`、`report.html`、`metadata.json`，並列印 Discord 分段。`send` 預設永遠是 dry-run：它不會建立 Mail adapter、呼叫 `osascript` 或寄信。需要實際 hand-off 才明確加上 `--send`：

```sh
python3.11 -m medmail.cli --data-dir data send JOB_ID --send --config local_config.json
```

`local_config.json`（已被 `.gitignore` 排除）只含非秘密設定：

```json
{"recipient":"test@example.org", "sender":"configured-mail-account@example.org"}
```

也可用 `MEDMAIL_RECIPIENT` 和 `MEDMAIL_SENDER` 環境變數。密碼、token、API key 一律不可存入本專案或設定檔。成功的定義僅是 macOS Mail 接受並送出工作，**不代表最終遞送**。Mail 自動化可能需使用者在 macOS 隱私權/Automation 設定允許終端機控制 Mail。

狀態資料夾為 `data/pending`、`data/sent`、`data/failed`、`data/logs`。檔案以同一檔案系統內的暫存檔加 `os.replace` 原子寫入。若 Mail 失敗，原 Markdown/HTML/metadata 會連同 `error.txt` 留在 `failed`。僅能用指定 ID 人工重試：

```sh
python3.11 -m medmail.cli --data-dir data retry-failed JOB_ID
```

沒有背景無限重送。

## Hermes／Discord integration（已部署）

User-local plugin 位於 `~/.hermes/plugins/medical-answer-export/`。它只處理 Discord，使用 `pre_llm_call` 注入醫學回答格式，再於 `transform_llm_output` 保存 Markdown／HTML 並把 HTML 以 `MEDIA:` 附回原 thread。任何匯出或 Mail 錯誤都採 fail-open，不取代原本回答。

使用方式：

- thread：`#醫學 你的問題`
- `#general`：`@Hermes #醫學 你的問題`
- `#醫學`、`#medical`、`/medmail`、`[medmail]` 是明確標記；只有這些標記可啟動自動寄信。
- 僅由臨床關鍵詞判定的醫學問題會套用格式、保存 artifact、附回 HTML，但**不寄信**。
- 非 Discord、非醫學問題及 Hermes／workflow／寄信設定討論不處理。

自動寄信由 gateway 環境變數 `MEDMAIL_AUTO_SEND=1` 啟用，`MEDMAIL_CONFIG` 指向本機、未納入 Git 的 `local_config.json`。這兩個非秘密設定放在 Hermes 標準 `~/.hermes/.env`，不修改標準 LaunchAgent service definition。確定性 job ID 提供 replay-safe 防重；`pending` 先原子移至 `submitting`，Mail hand-off 成功後才移至 `submitted`。`submitted` 只表示 Mail.app 已接受 hand-off，**不代表醫院端最終收件**；`submitting`、`submitted`、`failed` 或其他既有狀態都不會自動重送。寄信失敗會保留 artifact 與錯誤證據，且 Discord 回答仍正常送出。

### 正式使用行為

1. 在原 Discord thread 輸入 `#醫學 你的問題`；若在 `#general`，使用 `@Hermes #醫學 你的問題`。
2. Hermes 先注入詳細臨床回答格式，再產生正常 Discord 回答。
3. Plugin 保存完整 Markdown、產生含真正表格的安全 HTML，並把 HTML 附回同一個 thread。
4. 只有明確標記存在且本機設定完整時，才嘗試一次 Mail hand-off；同一題與同一回答不會因 hook replay 或 gateway restart 重寄。
5. 若 Mail 失敗或狀態不明，Discord 回答不受影響，artifact 會保留，但系統不會自動重試。必須先人工核對狀態，再決定是否使用指定 job ID 手動處理。

部署後查核已確認 `medical-answer-export` v0.2.0 由 Hermes PluginManager 正常載入，`pre_llm_call` 與 `transform_llm_output` 均已註冊；gateway restart 後 Discord 已重新連線。Plugin 測試 13/13、workflow 測試 10/10 通過，驗證過程使用 FakeAdapter／dry-run，未呼叫 `osascript`、未寄測試信。

`hermes_adapter.py` 仍保留作為可獨立測試的 JSON ingress wrapper。JSON 必須含 `question`、`answer_markdown`、`model`，可含 `created_at`、`conversation`（platform/conversation_id/thread_id/message_id/channel_id）和 `attachments`。

## 指令與 AI 路徑（v0.4.0）

| Discord 指令 | 回答引擎 | 上網方式 | 限制 |
|---|---|---|---|
| `#c 問題`（或 `#醫學 問題`） | Claude Code（`claude -p --model opus`，可用 `MEDMAIL_CLAUDE_MODEL` 覆寫） | Anthropic 原生 WebSearch／WebFetch | 只開放這兩個工具；`--safe-mode`、`--strict-mcp-config`、不保存 session |
| `#g 問題`（或 `#gpt醫學 問題`） | Codex CLI（`codex exec`，預設 `gpt-6.2-sol`＋`model_reasoning_effort="medium"`，可用 `MEDMAIL_CODEX_MODEL`／`MEDMAIL_CODEX_REASONING` 覆寫） | OpenAI 原生 `web_search="live"` | `--ignore-user-config`、read-only sandbox、`--ephemeral`；停用 shell、unified_exec、apps、plugins、browser、computer use、multi-agent、hooks |
短標記可直接接中文、數字或大寫英文縮寫，例如 `#c低血鈉`、`#gAKI`；若接小寫英文，請保留空格，例如 `#c pneumonia`，以免與一般標籤混淆。

短標籤 `#c`／`#g`（v0.6.0）只在訊息開頭有效、不分大小寫，也接受中文鍵盤的全形 `＃`；效果與舊標籤完全相同（含寄信）。舊標籤也接受全形 `＃`。

未加標記、但被關鍵字判定為醫學的問題（不含 `/` 開頭的指令）也由 Codex 回答並寫 Obsidian 筆記，但**不寄信**（v0.5.0）。

兩條路徑都由 `pre_gateway_dispatch` 在 Hermes LLM 之前攔截（需通過 gateway 授權），背景產生回答後：存 `data/hermes/`（job 前綴 `claude-`／`codex-`）→ 寫 Obsidian 筆記 → 寄信（`MEDMAIL_AUTO_SEND=1` 時）→ Discord 分段回覆＋HTML。回答規格要求先查證最新指引，完整回答加入內科專科考試重點，最後附「## 參考指引與資料來源」（名稱、年份、網址、查證日期），查不到需註明「未能查證最新版本」。同一則 Discord 訊息以 `claude_claims/` 防重複處理。

## Obsidian 學習筆記（v0.3.0）

每個被存檔的醫學問答（`#醫學` 的 Claude 路徑、`#gpt醫學`、Hermes 依關鍵字自動判定的醫學問題）都會另外寫一則筆記到 Obsidian vault：

```
Medicine/<編號>-<科別>/<問題摘要>.md
```

- 科別以 `ward_pipeline_runtime/taxonomy/clinical_specialty_map.yml` 的 12 科關鍵字判定（**唯讀**，不 import ward_pipeline 程式）；問題文字權重高於回答。分數不足或平手時放入 `Medicine/Unmapped_Clinical_Domain/`。
- 固定規則：問題含電解質相關詞時一律歸腎臟科（`classification_rule: "electrolyte→nephrology"`），優先於關鍵字比對。酸鹼不平衡（酸中毒、鹼中毒、anion gap 等）同樣歸腎臟科（`acid-base→nephrology`），ABG／VBG／血液氣體判讀亦同。問題提到抗生素或常見抗生素藥名時一律歸感染科（`antibiotic→infectious_disease`）。規則依序比對，先符合者優先，但糖尿病酮酸中毒（DKA）除外。
- **vault 資料夾為準**：科別只寫入 vault 中已存在的編號資料夾（如 `1-Cardiology`、`6-Infectious_Disease`），比對名稱為科別表 `obsidian_folder` 的最後一段。沒有編號資料夾的科別（目前 Critical_Care、General_Internal_Medicine、Obstetrics_Gynecology）放入 Unmapped，但 frontmatter 仍記錄判定科別。要啟用新科別，只要在 Obsidian 建立 `N-<名稱>` 資料夾。
- 檔名與 `note_type: "medical_qa"` 與 ward SOAP 草稿（`ward_soap_draft`）區隔，不會撞名。frontmatter 含 `question`、`date`、`model`、`route`（claude/hermes）、`mail_trigger`（explicit/auto-detected）、`specialty`、`tags`。
- 日期以 Asia/Taipei 計；同一 job 重播會找到既有筆記，不重複建立；同名不同 job 會加 job ID 後綴。
- vault 路徑：`MEDMAIL_OBSIDIAN_VAULT`，未設定時用 Hermes `.env` 的 `OBSIDIAN_VAULT_PATH`；設為 `off` 可停用。科別表可用 `MEDMAIL_TAXONOMY_FILE` 覆寫。
- Fail-open：寫入失敗只記 `plugin.log` 的 `obsidian_failed`，不影響 Discord 回覆與寄信。

補寫既有問答（以 Hermes runtime 執行，因需 PyYAML）：

```sh
~/.hermes/hermes-agent/venv/bin/python -m medmail.cli --data-dir data/hermes obsidian-backfill \
  --vault "$HOME/Library/Mobile Documents/iCloud~md~obsidian/Documents" --skip-job <job_id>
```

`hermes_plugin/` 是部署到 `~/.hermes/plugins/medical-answer-export/` 的副本；修改後請複製部署並 `hermes gateway restart`。

## 已知差異

- Discord 沒有可靠的原生表格：表格改為附件提示；完整表格在 HTML。
- code fence 絕不會被切開；若一個 fenced block 本身超過上限，planner 明確拒絕，需增加上限或縮短 block。
- Discord 對話與任何 API/App 對話不會自動同步；此流程只保存交給它的 payload。
- 若上游 Hermes/模型使用付費 API，費用仍由上游 API 用量產生；本機 MVP 不呼叫模型或圖片 API。

## 測試

```sh
~/.hermes/hermes-agent/venv/bin/python -m unittest discover -s tests -v
~/.hermes/hermes-agent/venv/bin/python -m unittest discover -s hermes_plugin -p 'test_plugin.py' -v
```

### Discord 筆記編輯

`#筆記 <指令>` 使用 Claude 在隔離副本編輯 `medical_qa` 筆記，完成後列出檔案變更；`#筆記復原` 還原上一次變更，再執行一次可撤銷復原。操作不寄信。每次編輯前備份 Medicine，預設保留最近 20 份；若目標在編輯後另有變動，復原會停止。SOAP 草稿和其他類型筆記不提供給 Claude 編輯。
### PDF 補充既有筆記（v0.9.0）

醫學問答完成後，Discord 會另外送出一則只含 `job_id` 的訊息，方便手機複製。要用 PDF 補充那篇筆記時，在**同一則訊息**附上一個 PDF 並輸入：

```
#補充c <job_id> <指令>   ← 指定 Claude Code
#補充g <job_id> <指令>   ← 指定 Codex CLI
```

- 程式依 `job_id` 找出 `Medicine/` 中唯一的 `note_type: medical_qa` 筆記；找不到、重複或格式異常就停止。引擎不會自行選檔，失敗也不會改用其他引擎或 Hermes。
- PDF 由系統 Python 的 pypdf 在獨立子程序逐頁擷取文字（上限 25 MB、80 頁、24 萬字、90 秒）。加密、損毀、掃描影像（無文字頁超過 30%）會拒絕，尚無 OCR。部分頁面沒有文字時，回報會列出未讀取的頁碼。
- 文字超過 6 萬字時分段：每段先整理重點並標頁碼，最後再整合；任一段失敗即整體停止。
- 引擎只收到該篇筆記正文與 PDF 文字，沒有檔案工具；Claude／Codex 權限與 `#c`／`#g` 相同（仍可上網查證）。PDF 片段會傳送到所選的模型服務。
- 寫回前檢查：輸出格式、正文未明顯變短、原有網址全部保留、有 PDF 頁碼且頁碼確實存在、frontmatter 不變（僅新增 `last_pdf_supplement_*`）、處理期間筆記未被修改。寫回前完整備份 Medicine，可用 `#筆記復原` 撤銷。
- 不寄信。驗證失敗時正式筆記不變；草稿存在 `data/hermes/pdf_supplements/`（權限 600，不進 Git）。同一則訊息不會重複執行。
- 回報包含目標筆記、指定引擎與要求的模型（實際執行模型無法驗證）、PDF 頁數與讀取頁碼、變更行數及摘要。

### 用 Pocket Medicine 補充既有筆記（v0.10.0）

`#補充 <job_id> pocket [指令]`（不附 PDF）會搜尋本機 Pocket Medicine 索引的相關章節（最多 8 頁），**直接更新同一篇筆記**，不建立新筆記。驗證、備份、`#筆記復原`、不寄信等規則與 PDF 補充相同。問答完成訊息會顯示這次 Pocket Medicine 提供了哪些頁或為何沒有結果。

# Pocket Medicine 補充搜尋

醫學問題的 Claude 與 Codex 路徑可使用本機 Pocket Medicine 第 9 版索引，網路指引與文獻維持主要來源。搜尋錯誤、逾時或未命中不影響既有流程。搜尋結果以 PDF 頁碼標示，須核對原書，中文字詞支援有限；搜尋片段可能傳送至所選模型服務。可設定 `MEDMAIL_POCKET_ENABLED=0` 停用。索引存於本機 `data/pocket_medicine/`，不加入 Git。

