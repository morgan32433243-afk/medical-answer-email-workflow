# PDF 補充既有醫學筆記：開發交接

更新日期：2026-12-05（Asia/Taipei）。**v0.9.0 已實作、已測試，2026-12-05 12:25 已部署（外掛 0.9.0 載入、Discord 已重新連線）；Discord 端到端未測。** 實作狀態見文末「實作紀錄」；以下原始規劃保留供對照。

## 使用者目標

以手機在 Discord／Hermes 傳送 PDF、目標筆記的 job_id 和指令；Hermes 負責接收、驗證和分派，明確指定由 Claude Code 或 Codex 處理 PDF、整合醫學重點，再安全更新同一篇 Obsidian 筆記。使用者表示提供的文件允許送交 AI 服務；實際文件的適用條款仍應依授權使用。文件片段可能傳送至所選的模型服務，不可宣稱全程離線。

既有醫學問答的網路指引與文獻仍為主要來源；Pocket Medicine 是非阻斷性的補充。不得影響目前 #c/#g、#筆記、寄信、Obsidian 與防重送流程。使用者先前要求 Pocket Medicine 搜尋失敗不可中斷流程；其 PDF 授權是否允許傳第三方 AI 尚未獨立確認，現有功能目前啟用，不能聲稱已確認授權。

## 已討論的互動與行為

- 建議入口 `#補充c <job_id> <指令>` 指定 Claude Code，`#補充g <job_id> <指令>` 指定 Codex；PDF 與指令在同一則訊息。標籤屬方案，尚未實作。第一版一個 PDF、一篇筆記。
- 原醫學問答完成後，在 Discord 顯示可複製的 job_id；程式依 job_id 限定 Medicine 中唯一 `note_type: medical_qa` 筆記。缺少、重複或格式異常時停止，不能猜測或更新其他筆記。
- 指定引擎必須由程式直接呼叫 Claude Code 或 Codex CLI，不能退回 Hermes 一般模型或自動切換引擎。保留現有工具和權限限制，優先本機擷取 PDF 文字再提供模型；禁止未經同意放寬 shell/檔案權限。
- 驗證附件、大小、類型、完整性、加密、頁數及可讀文字。掃描圖像、解析失敗、頁數過多或其他無法完整處理情況要明確報告，未完整處理不可聲稱完整閱讀。長文件分段，追蹤每頁處理成功與否；整合必須包含正確 PDF 頁碼，不猜印刷頁碼。
- 保留原文中重要內容、現有網路指引和來源；補充 PDF 重點和書名、版本、章節等可確認的來源。若來源衝突，說明差異和日期，不以教科書直接取代最新指引。
- 只在隔離工作副本編輯指定筆記；先備份，寫回前檢查 job_id、筆記格式及並發變更。失敗時不寫正式筆記、不寄信；保留結果與草稿的方式須避免洩漏附件及私人內容。建立不可重複執行的持久狀態，避免同一訊息重複提交。
- 回報目標筆記、實際選定引擎及模型（無法驗證時標示未知）、PDF 實際處理頁數、成功或失敗、變更及備份。原規劃預設不寄信，明確指定「並寄信」才寄；任何涉及郵件必須維持既有狀態與禁止盲目重寄的保障。是否第一版先不提供寄信，可依使用者需求與實作驗證確認。

## 目前系統事實

- `claude_plugin_staged.py` 的 `_on_claude_dispatch` 從 event 取 text 來選路徑，並以訊息建立 claim；現有 #c/#g 分別選 Claude 或 Codex，兩者不是同時執行。現有醫學問答路徑未接收 PDF。
- `medmail/note_editor.py` 的 `#筆記` 使用 Claude，複製所有合格 medical_qa 至隔離工作目錄讓 Claude 按自然語言挑選，可修改多筆；並非程式層級唯一 job_id 選擇。備份 Medicine、檢查並發、保留 job_id、支援最近一次變更復原。此既有功能的 Discord 端到端實測尚未確認。
- 現有 Pocket Medicine 索引 `data/pocket_medicine/pages.sqlite3` 不在 Git。`_pocket_context` 最多查詢 5 秒，傳最多三段至指定引擎；程式和模擬測試完成，v0.8.0 已部署並確認 Discord 連線，但尚未驗證真實問答端到端。不可在公開儲存庫提交書籍、索引或用戶筆記。
- 原 repo `medical-answer-email-workflow` 是私人備份。另有獨立公開版 `medical-answer-email-workflow-public`，無私人歷史；不得將個人文件、測試輸出、PDF 或索引推送公開版。

## 建議實作順序

1. 唯讀確認 Hermes Discord event 的附件 metadata、下載生命週期和授權路徑，不要假設音訊附件與 PDF 相同。確認相同訊息的文字及附件綁定，避免跨訊息或跨使用者誤認。
2. 在專案開發可測試的 PDF 驗證與逐頁擷取；只在可讀且完整時提交生成，限制頁數、檔案大小、執行時間及輸出大小。掃描 PDF 的 OCR 可列為後續功能。
3. 新增唯一目標解析與只含單筆筆記的隔離工作區、備份及並發檢查；不變更既有 #筆記 的作用範圍。
4. 加入兩引擎受控分派、分段匯總、來源與頁碼、去重、清楚的處理結果；測試失敗絕不 fallback 至 Hermes。
5. 用合成 PDF、模擬引擎、暫存資料夾及暫存 vault 測試：無附件、錯誤檔案、加密、不可擷取、逾時、頁面失敗、重複 job_id、錯誤 job_id、並發修改、覆寫保護、重播、引擎失敗與成功兩條路徑；不得寄真實郵件或寫正式 vault。
6. 完成後更新交接與測試；依 AGENTS.md 使用者同意後，確認沒有正在進行的 Claude/Codex 工作再部署、重啟 gateway，驗證外掛與 Discord 連線。真實端到端測試另明確標示是否實際寄信。

## 特別提醒

- 計畫中稱「模型名稱」不等於可驗證提供者服務內部精確執行模型；只報告實際可觀察、可證明的資訊。
- 使用者先前希望網站以 Obsidian 為基礎、手機可讀，並為三年後台灣內科專科考試建立系統化分類；網站仍在構想，這次優先 PDF 到既有筆記流程。
- 不要把使用者的同意擴大為公開 PDF、全文、病人資料或修改其他專案的授權。

## 實作紀錄（2026-12-05，Claude Code）

### Hermes 附件調查（唯讀）
- Discord adapter（`~/.hermes/hermes-agent/plugins/platforms/discord/adapter.py`）在建立 event 前就把 PDF 下載到 `~/.hermes/cache/documents/doc_<uuid12>_<檔名>`，`event.media_urls` 是本機路徑、`event.media_types` 為 `application/pdf`；`pre_gateway_dispatch` 在此之後才觸發。
- 上限：`~/.hermes/config.yaml` 的 `max_attachment_bytes: 33554432`；超過時附件被略過，外掛會回報「沒有收到 PDF」。快取 24 小時後清除，因此外掛立即讀取，不另外複製 PDF。
- DOCUMENT 類型訊息不會被 Discord 文字合併（只合併純文字），所以同一則訊息的文字與 PDF 綁定；PDF 與指令分成兩則訊息時會被拒絕。

### 架構
- 入口：`claude_plugin_staged.py` 的 `_SUPPLEMENT_RE`（`^[#＃]補充([cg])`，不分大小寫）優先於 `#筆記`、`#c`／`#g`；沿用授權檢查與 `claude_claims/` 防重送，背景執行 `_run_supplement_dispatch`。
- 引擎：`_claude_run`／`_codex_run` 是從 `_claude_answer`／`_codex_answer` 抽出的共用執行函式，argv 與 HANDOFF 第 6 節完全相同（未放寬任何權限）。`#補充c` 只用 Claude、`#補充g` 只用 Codex，失敗直接回報，不切換引擎、不交給 Hermes。
- 引擎**不取得任何檔案工具**：程式只把該篇筆記正文（不含 frontmatter）和 PDF 文字放進 prompt，要求在 `<<<NOTE_BODY>>>…<<<END_NOTE_BODY>>>` 與 `<<<SUMMARY>>>…` 中輸出完整新正文；寫回由程式負責。這比原規劃的「隔離工作副本」更嚴格（引擎看不到其他筆記）。
- PDF 擷取：`medmail/pdf_extract.py` 由 `/usr/bin/python3 -I` 執行（Hermes venv 沒有 pypdf；pypdf 6.14 在使用者 site-packages，腳本只額外加入該路徑），逐頁回傳狀態，90 秒逾時。可用 `MEDMAIL_PDF_PYTHON` 覆寫 Python 路徑；`MEDMAIL_ATTACHMENT_DIR` 覆寫附件目錄（預設呼叫 Hermes 的 `get_document_cache_dir()`）。
- 驗證（`medmail/pdf_supplement.py`）：
  - 附件：非符號連結、位於附件快取內、非空、≤ 25 MB、檔頭含 `%PDF-`；只接受恰好一個附件。
  - PDF：拒絕加密（空白使用者密碼可開者除外並標示）、損毀、> 80 頁、> 24 萬字、任一頁解析錯誤、無文字頁 > 30% 或完全無文字（尚無 OCR）。少量無文字頁會在回報與 prompt 中列出並禁止宣稱已讀。
  - 目標：job_id 格式 `^[A-Za-z0-9][A-Za-z0-9_-]{2,80}$`；Medicine 中恰好一篇 `note_type: medical_qa` 且 `job_id` 相符；有符號連結、找不到、重複、frontmatter 異常都停止，且在呼叫引擎之前。
  - 輸出：標記唯一、正文不含 frontmatter／標記、長度 ≥ 原文 85%、原有所有 URL 保留、至少一個「PDF 第 N 頁」，新增的頁碼必須是實際讀到文字的頁；frontmatter 除新增 `last_pdf_supplement_at/engine/pages` 外完全相同。
- 長文件：總字數 ≤ 6 萬一次整合；否則按整頁切成 ≤ 4 萬字的段，逐段整理重點（標頁碼），再整合。任一段失敗即整體停止並回報頁碼範圍。
- 寫回：在 `note_editor._LOCK` 內確認筆記與讀取時完全相同（否則 `concurrent` 停止）→ 完整備份 Medicine（與 `#筆記` 共用 `note_backups/`，保留 20 份）→ 原子寫入 → 寫 `note_last_change.json`，所以 **`#筆記復原` 可撤銷 PDF 補充**。
- 持久狀態：`data/hermes/pdf_supplements/<sha256>.json`（只有狀態、job_id、引擎、頁數，不含內容）；同一訊息重播被拒。驗證或並發失敗時，草稿存成同目錄的 `.draft.md`（權限 600，不在 vault、不進 Git）。
- 寄信：第一版**不寄信**（回報中明示）。若之後要支援「並寄信」，需沿用 JobStore 的 pending→submitting→submitted/failed 與禁止盲目重寄。
- 原醫學問答完成後，Discord 多送兩則訊息：說明＋單獨一則 job_id（手機長按即可複製）。

### 測試
- `tests/test_pdf_supplement.py`（27 項）：手寫合成 PDF（無病人資料）、實際 pypdf 擷取、加密／損毀／掃描樣／頁數過多／逾時、附件位置與符號連結、唯一目標、SOAP 不可作為目標、輸出驗證、並發修改＋草稿、重播、引擎失敗不 fallback、分段與分段失敗、無變更、與 `#筆記復原` 整合、dispatch 路由／授權／防重送、無附件與多附件、job_id 顯示。
- 全部：`tests` 69/69、`hermes_plugin/test_plugin.py` 14/14（2026-12-05）。
- 真實引擎（暫存 vault、合成 3 頁 PDF、不寄信）：Codex 14 秒完成，格式、頁碼、來源保留正確。觀察到模型會在 PDF 引用段落補一句 PDF 未寫的常識（內容正確），頁碼檢查無法偵測這種情形，醫師仍需核對。Claude 路徑（2026-12-05 同一份合成 PDF）46 秒、1 次呼叫完成：格式、頁碼、原有網址都正確，並主動上網比對，把 PDF 與 UKKA 2026 指引的 calcium gluconate 劑量差異並列，也註明指引數值僅來自搜尋摘要、需核對原文。

### 尚待完成／決定
1. ✅ 已於 2026-12-05 12:25 部署。部署方式：`cp hermes_plugin/__init__.py hermes_plugin/plugin.yaml hermes_plugin/test_plugin.py ~/.hermes/plugins/medical-answer-export/`，重啟前先確認沒有 `claude -p`／`codex exec` 在執行，重啟後確認外掛 v0.9.0 載入與 Discord 重新連線。
2. Discord 手機端實測（兩條引擎都已在暫存 vault 真實測試通過）：先發 `#c`／`#g` 取得 job_id，再傳 PDF + `#補充c`／`#補充g`。
3. 是否加入「並寄信」、掃描 PDF 的 OCR、一次多個 PDF。
4. 已知限制：引擎仍可上網，網頁內容的提示注入理論上可能影響補充內容（無檔案或 shell 權限）；文字版面複雜（表格、雙欄）的 PDF，pypdf 擷取順序可能錯亂。

### 2026-12-05 調整：補充時預設不上網（使用者決定）
- 筆記中的指引已在 `#c`／`#g` 建立時查證，補充時預設**不上網**，只拿 PDF 與原筆記內容比對；不一致處並列兩者來源與年份，不以教科書取代原筆記指引。
- 原筆記未涵蓋的 PDF 重點直接補進適當段落並標頁碼，**不加**「未經指引查證」之類的註記（使用者明確要求）。
- 上網權限保留不關：使用者在指令中明確要求查證時才搜尋。
- 實測（筆記含 UKKA 2023 calcium gluconate 30 mL／10 分鐘，PDF 寫 10 mL／2–3 分鐘）：Codex 14 秒、Claude 7 秒，兩者都未上網、都並列劑量差異並保留原指引與網址、補充內容未加註記。

### 2026-12-05 v0.9.1：簡化指令（12:46 已部署，Discord 已重新連線）
- 事件：使用者輸入 `#補充 codex-…`（少了 c/g）並附上 Harrison 22e 第 321 章 PDF，因外掛只認 `#補充c|g` 而交給 Hermes 一般模型；Hermes 依使用者追問自行改寫 `4-Nephrology/急性腎損傷.md`（12:43:43，新增「八、Harrison 22e 第 321 章補充重點」，未刪內容、frontmatter 與網址完整，但無逐點頁碼，也沒有 `#筆記復原` 紀錄）。修改前版本已手動備份到 `data/hermes/manual_backups/20261205-aki-before-hermes/`。
- 修改：`#補充 <job_id> [指令]` 不需指定引擎，依 job_id 前綴決定（`codex-` → Codex，其他 → Claude）；`#補充c|g` 仍可強制指定。任何 `#補充` 開頭（含格式錯誤、無 job_id）都由外掛攔截並回覆用法，不再交給 Hermes。回答完成後最後一則訊息改為可直接複製的 `#補充 <job_id>`。
- 測試：tests 72/72、plugin 14/14。

### 2026-12-05 v0.10.0：`#補充 <job_id> pocket` 與 Pocket 搜尋防呆（13:03 已部署）
- 用法：`#補充 <job_id> pocket [指令]`（不附 PDF）。依筆記 frontmatter 的 `question` 加指令搜尋本機 Pocket Medicine 索引，取章節頁（≤ 8 頁）交給依 job_id 決定的引擎，**原地更新同一篇筆記**；共用 PDF 補充的所有驗證、備份、`#筆記復原`、防重送，不寄信。附了附件會拒絕。frontmatter 新增 `last_pdf_supplement_source`。
- 搜尋改進（`medmail/pocket_search.py`）：
  - `chapter_pages`：優先找全大寫章節標題（如 `ACUTE KIDNEY INJURY`），取標題頁起 5 頁；沒有標題才退回 bm25 排名並補齊小間隙。一般問答的 `search()` 也改用此法（3 段片段）。
  - 排除縮寫表與索引頁（`is_back_matter`）。
  - 同義詞由 20 個擴充為 143 個，每個英文詞都以私有索引驗證有命中；多個中文詞重疊時只取最長、最具體者（糖尿病酮酸中毒不再混入糖尿病、酸中毒）。`pocket`、`medicine` 不作為搜尋詞。
- 防止再次悄悄失敗：
  - 每次問答在 `plugin.log` 記 `pocket_lookup result=hit pages=…|no_terms|no_hits|timeout|error|no_index|disabled`（不含內容）。
  - 問答完成訊息顯示「Pocket Medicine：提供 PDF 第 x 頁片段／沒有可搜尋的詞／沒有找到相關頁面／搜尋逾時」。
  - `tests/test_pocket_golden.py`：以私有索引檢查 12 個常見主題落在正確章節起始頁、143 個同義詞都有命中、書末頁不會被回傳（索引不存在時略過）。之後換版本或重建索引必須跑這組測試。
- 真實 Codex 測試（急性腎損傷筆記的暫存副本）：192 秒，用 PDF 第 304–308 頁補充，正文 13357→17771 字、原網址全保留、vault 仍 1 篇；並列 Pocket 與原指引的差異，未上網。正式筆記尚未用此功能補充。
- 測試：tests 83/83（含 golden 3 項，實際在私有索引上執行）、plugin 14/14。
