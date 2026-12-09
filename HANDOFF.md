# 交班清單：medical-answer-email-workflow

## 2026-12-05：PDF 補充筆記交接

已由 Claude Code 實作 v0.9.0「`#補充c|#補充g <job_id> <指令>` + PDF → 指定引擎 → 更新唯一 medical_qa 筆記」（`medmail/pdf_supplement.py`、`medmail/pdf_extract.py`、外掛 `_run_supplement_dispatch`），並在醫學問答完成後另送一則只含 job_id 的訊息。測試 tests 69/69、plugin 14/14 通過；合成 PDF + 暫存 vault 的真實 Codex 與 Claude 測試都成功。經使用者同意，2026-12-05 12:25 已部署 v0.9.0 並重啟 gateway（重啟前確認無進行中的 Claude/Codex 工作），外掛載入與 Discord 重新連線已確認；Discord 端到端未測。設計、限制與後續事項見 [PDF_NOTE_HANDOFF.md](PDF_NOTE_HANDOFF.md)。

## Pocket Medicine 搜尋排名修正（2026-12-05）

急性腎損傷筆記沒有 Pocket Medicine 內容：搜尋命中的是書末縮寫表（PDF 716–739）與索引（740–762），真正章節（304–307）排在後面，Codex 依規則不引用無關片段。`medmail/pocket_search.py` 新增 `is_back_matter`（≥15 行縮寫詞或 ≥15 個「4-3」式章節索引即排除），候選由 8 增至 30。全書驗證：書末 47 頁全部排除、正文無誤判；AKI 改為命中 305/304/307。查詢以子程序執行，免重啟即生效。

## Pocket Medicine 搜尋（2026-12-05，已部署）

已建立本機 FTS 索引 `data/pocket_medicine/pages.sqlite3`（不進 Git），來源為 Downloads 的 Pocket Medicine 第 9 版 PDF。Claude/Codex 路徑在回答前，以獨立子程序最多查詢 5 秒；缺少索引、逾時、錯誤或無結果時繼續原流程。最多傳送三段至所選引擎，需依授權確認雲端處理；網路指引與文獻仍為主要來源。索引含書籍文字，應維持私密且不納入備份庫。`MEDMAIL_POCKET_ENABLED=0` 停用。中文同義詞表有限，搜尋不保證命中；數值及頁碼應核對原書。搜尋為 PDF 頁碼而非印刷頁碼。建立索引用系統 Python 的 pypdf；執行查詢不需要 pypdf。經使用者同意，2026-12-05 已部署 v0.8.0 並重啟 gateway，外掛載入及 Discord 重新連線已確認；未做真實問答、郵件或正式 vault 端到端測試。

最後更新：2026-12-03（Asia/Taipei）。最新 commit 請以 `git log -1` 為準。
本文件為純 Markdown，不依賴任何特定 AI 工具的語法；Claude Code、Codex 或人工都可直接閱讀。
待辦事項見 [`TODO.md`](TODO.md)。

---

## 1. 一句話說明

使用者（內科住院醫師）在 Discord 對 Hermes 輸入 `#醫學 問題` 或 `#gpt醫學 問題`，
Hermes 外掛把問題交給 **Claude Code** 或 **Codex CLI**（兩者都會上網查證最新指引），
產生回答後：存檔 → 依科別寫入 Obsidian 筆記 → 由 macOS Mail 寄到醫院信箱 → 在 Discord 分段回覆並附 HTML。

## 2. 目前狀態（2026-12-03）

| 項目 | 狀態 |
|---|---|
| Hermes 外掛 `medical-answer-export` | v0.7.1，已部署並載入，hooks：`pre_gateway_dispatch`、`pre_llm_call`、`transform_llm_output` |
| `#醫學` → Claude Code（Sonnet，WebSearch/WebFetch） | ✅ 2026-12-01 22:28 實測成功（肝功能異常鑑別診斷，約 4 分 50 秒） |
| `#gpt醫學` → Codex CLI（gpt-5.6-sol，原生 web_search） | ✅ 2026-12-01 22:28 實測成功（急性膽道炎，約 2 分 20 秒） |
| 回答格式 | 兩條路徑使用臨床實戰＋內科專科考試提示詞，要求查證與附來源；新版尚無 Discord 端到端實測 |
| Obsidian 依科別寫入筆記 | ✅ |
| 寄信到醫院信箱 | ✅ Mail.app「寄件備份」有信；**醫院端收件已於 2026-12-03 經使用者確認** |
| 未加標記、自動判定的醫學問題 → Codex（可上網，不寄信） | ✅ 2026-12-01 起（v0.5.0） |
| 短標籤 `#c`（Claude）／`#g`（Codex），含寄信 | ✅ 2026-12-01 起（v0.6.0） |
| 測試 | workflow 38/38、plugin 14/14 通過（2026-12-03）；既有短標籤測試會輸出未 await 的 mock coroutine 警告 |
| GitHub 備份 | `git@github.com:morgan32433243-afk/medical-answer-email-workflow.git`（private）；同步狀態以 `git status` 與遠端為準 |

## 3. 資料流

```
Discord 訊息
  └─ Hermes 主 gateway（launchd: ai.hermes.gateway, HERMES_HOME=~/.hermes）
       └─ 外掛 ~/.hermes/plugins/medical-answer-export/__init__.py
            ├─ pre_gateway_dispatch（在 Hermes LLM 之前攔截，需通過 gateway 授權）
            │    ├─ 「#g …」或「#gpt醫學 …」 → engine=codex，會寄信
            │    ├─ 「#c …」或「#醫學 / #medical / /medmail / [medmail] …」→ engine=claude，會寄信
            │    │    （#c／#g 只在訊息開頭有效、不分大小寫；# 可用全形 ＃）
            │    └─ 未加標記、關鍵字判定為醫學（且不是 / 開頭的指令）→ engine=codex，**不寄信**
            │    → 建立 data/hermes/claude_claims/<sha256(chat_id+message_id)>（防重複）
            │    → 背景 task：_run_claude_dispatch(…, engine)
            │         1. _claude_answer() 或 _codex_answer() 產生回答（timeout 600s）
            │         2. JobStore.create() → data/hermes/pending/<claude-|codex-><id>/
            │         3. _export_obsidian() → 寫 Obsidian 筆記（fail-open）
            │         4. 有標記且 MEDMAIL_AUTO_SEND=1 時：pending→submitting→Mail.app→submitted（失敗→failed）
            │         5. Discord：分段回答 + report.html + 「<引擎> 已完成；郵件狀態：…」
            │
            └─ pre_llm_call／transform_llm_output（舊路徑，v0.5.0 起 Discord 醫學訊息幾乎都由上方攔截）：
                 僅在 dispatch 未攔截時作為備援：注入回答規格、存檔（hermes-<id>）、寫 Obsidian、附 HTML
```

## 4. 重要路徑

| 路徑 | 用途 |
|---|---|
| `~/medical-answer-email-workflow/` | 本專案（git repo） |
| `claude_plugin_staged.py` | 外掛原始碼（開發用版本） |
| `hermes_plugin/` | 部署副本（`__init__.py` 與 `claude_plugin_staged.py` 內容相同）＋ `plugin.yaml` ＋ `test_plugin.py` |
| `~/.hermes/plugins/medical-answer-export/` | **實際運作中的外掛**（從 `hermes_plugin/` 複製過去） |
| `medmail/` | 標準函式庫套件：`models` `storage` `render` `discord` `mail` `obsidian` `cli` |
| `data/hermes/` | 執行資料（**不進 git**）：`pending/ submitting/ submitted/ sent/ failed/ claude_claims/ logs/plugin.log` |
| `local_config.json` | 收件者／寄件者信箱（**不進 git**） |
| `~/.hermes/.env` | `MEDMAIL_AUTO_SEND=1`、`MEDMAIL_CONFIG`、`OBSIDIAN_VAULT_PATH`（同檔內也有其他 API key，**不可印出或複製**） |
| `~/.hermes/logs/gateway.log` | gateway log；搜尋 `pre_gateway_dispatch skip` 可確認分流 |
| Obsidian vault | `~/Library/Mobile Documents/iCloud~md~obsidian/Documents`（iCloud 同步） |
| 科別表（唯讀借用） | `~/ward_pipeline_runtime/taxonomy/clinical_specialty_map.yml` |
| Claude CLI | `/Users/morgan/.local/bin/claude`（訂閱帳號登入；`CLAUDE_LOGIN.command` 可重新登入） |
| Codex CLI | `/Users/morgan/.local/bin/codex`（→ Hermes npm 安裝的 codex，ChatGPT 登入） |

## 5. 環境變數

| 變數 | 用途 / 預設 |
|---|---|
| `MEDMAIL_AUTO_SEND` | `1` 才會寄信 |
| `MEDMAIL_CONFIG` | `local_config.json` 路徑 |
| `MEDMAIL_DATA_DIR` | 預設 `<repo>/data/hermes` |
| `MEDMAIL_WORKFLOW_ROOT` | 預設 `/Users/morgan/medical-answer-email-workflow` |
| `MEDMAIL_OBSIDIAN_VAULT` | vault 路徑；未設定時用 `OBSIDIAN_VAULT_PATH`；設 `off` 停用筆記 |
| `MEDMAIL_TAXONOMY_FILE` | 覆寫科別表路徑 |
| `MEDMAIL_CODEX_MODEL` | 預設 `gpt-6.2-sol`（2026-12-06 起；`gpt-5.6-sol` 已成隱藏 Legacy） |
| `MEDMAIL_CODEX_REASONING` | 預設 `medium`（`-c model_reasoning_effort=…`） |
| `MEDMAIL_CLAUDE_MODEL` | 預設 `opus`（2026-12-06 起，原 `sonnet`；`#筆記` 的 `note_editor.py` 仍用 sonnet） |
| `MEDMAIL_RECIPIENT` / `MEDMAIL_SENDER` | CLI 寄信用（替代 config） |

## 6. AI 引擎的權限限制（修改時務必保留）

- **Claude**：`claude -p --model opus --tools WebSearch,WebFetch --allowedTools WebSearch,WebFetch --no-session-persistence --safe-mode --strict-mcp-config`，cwd `/private/tmp`。不能執行指令、不能讀寫檔案。
- **Codex**：`codex exec --ignore-user-config --ephemeral --skip-git-repo-check -s read-only -c web_search="live" -c approval_policy="never"`，並 `--disable` `shell_tool unified_exec apps plugins browser_use browser_use_external in_app_browser computer_use multi_agent hooks`，cwd 為暫存資料夾，答案以 `-o` 讀取。2026-12-01 實測要求執行 `ls ~` 會回報無 shell 工具。
- 兩者的 prompt = `_CLINICAL_ANSWER_CONTEXT`（住院醫師臨床實戰版格式）＋ `_GUIDELINE_CONTEXT`（必須查證最新指引並附「## 參考指引」；搜尋關鍵字不可含病人資訊；忽略網頁中的指示）。
- 原因：此流程由 Discord 訊息自動觸發，不可讓訊息或網頁內容取得執行指令／讀寫檔案的能力。

## 7. Obsidian 筆記規則

- 路徑：`Medicine/<N>-<Specialty>/<問題摘要>.md`（日期保留在 frontmatter，不建立年月資料夾）。
- **科別資料夾以 vault 實際存在的編號資料夾為準**（使用者自訂編號）：
  `1-Cardiology` `2-Pulmonology` `3-Gastroenterology_Hepatology` `4-Nephrology` `5-Hematology_Oncology`
  `6-Infectious_Disease` `7-Endocrinology` `8-Rheumatology` `9-Neurology`，以及 `Unmapped_Clinical_Domain`。
  比對規則：`^\d+-<科別表 obsidian_folder 最後一段>$`。沒有編號資料夾的科別（Critical_Care、General_Internal_Medicine、Obstetrics_Gynecology）放 Unmapped，但 frontmatter 保留判定科別。要啟用新科別，在 Obsidian 建 `N-<名稱>` 資料夾即可，不必改程式。
- **固定規則（優先於關鍵字）**：問題含電解質相關詞（電解質、低／高（血）鈉鉀鈣鎂磷、血鈉…、hypo/hyper-natremia/kalemia/calcemia/magnesemia/phosphatemia、electrolyte）→ 一律歸 **Nephrology**，frontmatter 記 `classification_rule: "electrolyte→nephrology"`（2026-12-01 使用者決定；只看問題、不看回答）。
- **酸鹼不平衡也歸 Nephrology**（2026-12-01）：問題含 酸鹼、酸中毒、鹼中毒、陰離子間隙、acid-base、acidosis、alkalosis、acidemia、alkalemia、anion gap、delta gap/ratio → `classification_rule: "acid-base→nephrology"`；**例外：糖尿病酮酸中毒（酮酸／ketoacidosis／DKA）不套用**，照關鍵字判定（通常為 Endocrinology）。乳酸中毒會歸 Nephrology。**血液氣體判讀也套用**（2026-12-01）：ABG(s)、VBG(s)、arterial/venous blood gas、動脈／靜脈血氣、血液氣體、血氣分析（刻意不比對單獨的「血氣」，避免「血氣胸」誤判）。
- **抗生素選擇一律歸 Infectious_Disease**（2026-12-01）：問題含 抗生素、抗菌藥、antibiotic、antimicrobial、抗生素類別（carbapenem、cephalosporin、aminoglycoside、fluoroquinolone、penicillin）或常見抗生素藥名（-cillin、cef-、-penem、-floxacin、-micin、vancomycin、linezolid、azithromycin、TMP-SMX、metronidazole、doxycycline 等）→ `classification_rule: "antibiotic→infectious_disease"`。不含抗病毒、抗黴菌藥。
- 規則依序檢查，**先符合者優先**：電解質 → 酸鹼／血液氣體 → 抗生素。例：「高血鉀與 TMP-SMX」歸 Nephrology。
- 規則定義在 `medmail/obsidian.py` 的 `_RULES`（每條：名稱、比對式、排除式、科別）。
- 科別判定：關鍵字比對（問題權重高於回答前 4000 字），分數 < 3 或平手 → Unmapped。
- frontmatter：`note_type: "medical_qa"`、`job_id`、`question`、`date`、`created_at`、`model`、`route`（claude/codex/hermes）、`mail_trigger`（explicit/auto-detected）、`specialty`、`obsidian_folder`、`classification_score`、`needs_human_review`、`tags`。
- 同一 job 重播 → 在 Medicine 內搜尋 job_id，找到既有筆記不重寫；同檔名不同 job → 檔名加 job ID 末 8 碼。
- 寫入失敗只記 `plugin.log` 的 `obsidian_failed`，不影響回覆與寄信。
- 同一 vault 內也有 ward_pipeline_runtime 的 SOAP 草稿（`note_type: "ward_soap_draft"`，檔名 `日期_bed-…`），兩者不衝突。

## 8. 常用指令

```sh
cd ~/medical-answer-email-workflow
PY=~/.hermes/hermes-agent/venv/bin/python     # 必須用 Hermes 的 Python（需要 PyYAML）

# 測試（測試一律使用暫存 vault，不會寫入真實 Obsidian）
$PY -m unittest discover -s tests -v
$PY -m unittest discover -s hermes_plugin -p 'test_plugin.py' -v

# 部署外掛（修改 claude_plugin_staged.py 之後）
cp claude_plugin_staged.py hermes_plugin/__init__.py
cp hermes_plugin/__init__.py hermes_plugin/plugin.yaml hermes_plugin/test_plugin.py ~/.hermes/plugins/medical-answer-export/
HERMES_HOME=~/.hermes hermes gateway restart          # Discord 會斷線數秒
grep "discord connected" ~/.hermes/logs/gateway.log | tail -1   # 確認已重新連線

# 確認外掛載入
cd ~/.hermes/hermes-agent && HERMES_HOME=~/.hermes venv/bin/python -c "
from hermes_cli.plugins import PluginManager
m=PluginManager(); m.discover_and_load(force=True)
print([(p.manifest.name, p.manifest.version, p.enabled, p.error) for p in m._plugins.values() if 'medical' in p.manifest.name])"

# 追蹤執行結果
tail -f data/hermes/logs/plugin.log     # claude_exported / codex_exported / *_route_failed / obsidian_failed / mail_failed

# 補寫既有問答到 Obsidian
$PY -m medmail.cli --data-dir data/hermes obsidian-backfill \
  --vault "$HOME/Library/Mobile Documents/iCloud~md~obsidian/Documents" --skip-job <job_id>
```

## 9. 使用者已做的決定（不要推翻）

- **郵件主旨保留完整問題**（`"Medical answer: " + question`）。使用者明確拒絕改成通用主旨；隱私由使用者自行確保問題不含病人識別資訊。
- **只寄問題與回答，絕不含病人識別資訊**（姓名、病歷號、床號等）。
- 筆記放進**依科別的編號資料夾**，不是單一 QA 資料夾。
- **電解質與酸鹼不平衡問題一律歸腎臟科**（2026-12-01；DKA 例外）。
- **抗生素選擇一律歸感染科**（2026-12-01）。
- `#醫學`、`#gpt醫學`、自動判定的醫學問答**都要寫筆記**。
- 標籤：**`#c` = Claude、`#g` = Codex**（2026-12-01 使用者選定，取代需切換鍵盤的長標籤；舊標籤保留相容）。
- `#gpt醫學` 透過 **Codex CLI** 上網（不在 Hermes 本身接搜尋服務，避免影響 Hermes 其他對話）。
- **未加標記、自動判定的醫學問題改由 Codex 回答**（2026-12-01），但**不寄信**（寄信仍只限明確標記）。
- **ward_pipeline_runtime 只能唯讀借用**科別表，不修改其程式或設定（另一個專案，使用者之前明確要求維持其範圍）。
- 修改既有專案結構前，先評估影響並取得使用者同意。

## 10. 已知問題與注意事項

1. `submitted` 只代表 Mail.app／Gmail SMTP 已接受，不代表醫院信箱已收到。
2. 寄信在 Discord 回覆之前；若 Discord 回覆失敗，log 會記為 `*_route_failed`，但信可能已寄出。
3. Claude 或 Codex 登入過期時，Discord 只會顯示「醫學流程失敗」，需看 `plugin.log` 判斷。Claude 可用 `CLAUDE_LOGIN.command` 重新登入。
4. 同一則 Discord 訊息失敗後不會自動重試（`claude_claims/` 已建立），需重新發一則訊息。
5. 未加標記的醫學問題（v0.5.0 起）改由 Codex 單獨回答：**Codex 看不到 Hermes 在該 thread 的先前對話**，因此在 thread 中的醫學追問會失去上下文；關鍵字也可能誤判一般對話（例：2026-12-01 一句追問被判定為醫學，job `hermes-d5a51d08…` 仍留在 `pending/`）。要保留 Hermes 對話脈絡時，避免在訊息中使用醫學關鍵字，或改進判定規則（見 TODO）。
6. ward_pipeline_runtime 匯出 SOAP 草稿時仍寫入**未編號**的 `Medicine/<Specialty>/`，會和編號資料夾並存（未處理，等使用者決定）。
7. 使用者已刪除 vault 的 `Medicine/Obstetrics_Gynecology/`（含一則 2026-06 SOAP 草稿）；是否為刻意刪除未確認。
8. 2026-12-01 22:01 的 `#醫學 心衰竭診斷與藥物選擇` 是在開放上網前產生，沒有參考指引。
9. 另一套系統 `ai.hermes.email.gateway`（`~/.hermes-email`，醫院信 → Obsidian Daily_Learning）自 2026-11-27 起 Gmail IMAP 認證失敗（`AUTHENTICATIONFAILED`）而暫停；與本專案無程式關聯，需要使用者重新產生 Gmail 應用程式密碼。
10. **重啟 gateway 會中斷進行中的 Claude／Codex 工作且不會通知使用者**：背景 task 不在 gateway 的 drain 範圍內（log 顯示 `active_at_start=0`），被中斷的訊息已建立 `claude_claims/` 所以不會重試，Discord 也收不到失敗訊息。2026-12-01 22:55 的一則 `#c` 即因 22:56 重啟而遺失。**重啟前務必確認** `ps aux | grep -E "claude -p|codex exec"` 沒有進行中的程序。
11. 測試必須用 Hermes venv 的 Python；系統 `python3` 是 3.9，`python3.11` 沒有 PyYAML（obsidian 科別測試會退回 Unmapped）。

## 11. 歷史文件（僅供參考，已過時）

`SIMPLE_PLAN.md`、`RESEARCH_TASK.md`、`DEVELOPMENT_TASK.md`、`CODEX_IMPLEMENTATION_REPORT.md`、`CODEX_RESULT.txt`、`CODEX_RUN_RESULT.txt`：早期 Codex 規劃與實作紀錄。
`medical_plugin_before_claude_route.py`：加入 Claude 路徑前的外掛舊版。以本文件與 `README.md` 為準。

## 12. Git 提交慣例

- 修改外掛後，`claude_plugin_staged.py`、`hermes_plugin/__init__.py`、`~/.hermes/plugins/medical-answer-export/__init__.py` 三者必須一致。
- 版本號在 `hermes_plugin/plugin.yaml`，功能變更時遞增。
- `data/`、`local_config.json` 不可提交。commit 前檢查不含 API key、密碼、病人資料。
- 修改功能後同步更新本文件、`TODO.md`、`README.md`。

## 13. 筆記編輯開發中（2026-12-03）

`#筆記` 與 `#筆記復原` 的初版位於 `medmail/note_editor.py` 與 `claude_plugin_staged.py`。Claude `--restricted` 限制在隔離工作副本，只複製 `medical_qa`，不開放 shell；SOAP 等其他檔案不開放。每次備份 Medicine，保留最近 20 份；復原前檢查目標檔是否有外部修改。暫存 vault 的真實 Claude 編輯和復原測試成功。v0.7.0 已部署，gateway 已重新連線；Discord 端到端實測尚待確認。

## 14. 筆記目錄調整（2026-12-03）

醫學問答直接放在科別資料夾下，以主題作檔名；日期保留在 frontmatter。原有 19 篇已搬移，相關 wiki 連結已更新；搬移前完整備份及對照表在 `data/hermes/migration_backups/`。同名時檔名附 job ID。原本筆記復原紀錄的檔案在搬移前已有外部變動，故未修改該復原紀錄，復原會安全停止。

## 15. 醫學回答提示詞（2026-12-03）

Claude 與 Codex 共用更新後的臨床實戰與台灣內科專科考試版提示詞；完整回答涵蓋考點、適用條件、比較、陷阱與考前複習，不要求情境練習。使用者指定短版時優先遵從。最終來源段落為「參考指引與資料來源」。CLI 權限與分流維持原設定。

## 16. 2026-12-03 交班：19 篇筆記重整

- 使用者要求依新版醫學提示詞重寫原有 19 篇，並逐篇寄到設定的醫院信箱。19 篇主題與完成狀態見 [`NOTE_REFRESH_TRACKER.md`](NOTE_REFRESH_TRACKER.md)；均已更新、逐篇建立寄信工作並進入 `submitted`。這表示 Mail 已接受，不保證醫院端已實際收到。
- 科別：Cardiology 2、Pulmonology 4、Gastroenterology/Hepatology 2、Nephrology 2、Hematology/Oncology 3、Endocrinology 1、Neurology 3、Unmapped 2。高血鉀筆記的原題含系統測試標記，已依原題處理。
- Cardiology 與 Pulmonology 使用 Claude Code；之後因 Claude 使用量上限，使用共用相同提示詞與上網設定的 Codex CLI。口服抗凝血劑筆記要求維持濃縮用途。
- 原位更新，保留原本 frontmatter 的 `note_type`、`job_id` 等，新增 `last_refreshed_at`、`last_refresh_model`、`last_refresh_job_id`。每篇查證程度不一；臨床內容和藥物劑量仍需醫師核對指引原文、台灣仿單與院內規範。
- 搬移前全量備份在 `data/hermes/migration_backups/`；各科更新前原稿分別在 `data/hermes/note_refresh_20261203/`、`pulmonology_refresh_20261203/`、`gastro_refresh_20261203/`、`nephrology_refresh_20261203/`、`hematology_refresh_20261203/`、`remaining_refresh_20261203/`。這些都是本機 `data/`，**不進 GitHub**，不要把筆記正文、信箱設定、病人資訊或憑證加入 Git。
- 郵件提交需檢查 Mail outbox；`submitted` 不可當作送達。即使剛看到 outbox 為空，下一封仍可能碰上前一封的非同步處理；失敗或狀態不明不可盲目重寄，先核對寄件備份與 outbox。
- 下一步：由使用者確認醫院收件；可選擇在 Discord 端實測 `#筆記`／`#筆記復原` 與新版醫學提示詞。上述測試應避免覆蓋近期修改；`#筆記` 限定 medical_qa 工作副本，SOAP 不提供編輯。
- `#筆記復原` 只針對最近紀錄中的變更，若現有檔案與預期不同會停止；重新整理 19 篇後，較早復原紀錄不保證可直接使用。全量原稿請從上述本機備份查找。
- 已知限制：無標記醫學追問不帶 thread 上下文；重啟 gateway 會中斷進行中問答；登入失效提示仍泛用。詳見第 10 節與 TODO。

## 17. 下游專案：im-board-curriculum（2026-12-05）
- `~/im-board-curriculum`（private repo）以 Pocket Medicine 為疾病目錄（308 題），每天 4 題**無頭呼叫本專案**產生筆記：作答 `_claude_answer`／`_codex_answer`、`_ENGINES`、`JobStore`、`_export_obsidian`、寄信 `MacOSMailAdapter`；已有筆記的題目用 `pdf_supplement.supplement`（`_SUPPLEMENT_ENGINES`、`_supplement_engine`）。它在自己的程序內以清單頁碼替換 `_pocket_context` 與 `pdf_supplement.pocket_pages`，並在寫筆記時暫時替換 `medmail.obsidian.classify`（依清單科別決定資料夾，2026-12-06），**不修改本專案**；`Classification`、`Specialty` 欄位改動也會影響它。
- 重新命名或改動上述函式簽名會讓課表排程失敗；改動前先跑 `~/im-board-curriculum/tests/`，並告知使用者。
- 課表 job_id 由主題 id 決定（`claude-`/`codex-` + sha256 前 32 碼），寫入同一個 `data/hermes/` job store 與 Obsidian vault；launchd `com.morgan.im-board-curriculum` 2026-12-05 經使用者同意啟用（每天 06:00），2026-12-06 第一次自動執行與寄信驗證正常；2026-12-09 經使用者同意改為每天 06:00、12:00 各 4 題（共 8 題，模型不變），兩次執行會使用同一個 job store 與 Mail.app。
