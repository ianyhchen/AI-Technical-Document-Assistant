# Current Status

## Current Phase

Phase 6 — Inference Benchmark 已完成。目前停在 Phase 6。

## Phase 6 — Inference Benchmark

### Completed

- 用 Python 與 HTTPX 串流重跑同一個模型，量測 256、1024、4096 個輸入 tokens，並行 1、2、4、8 及冷暖各三批。逐批保存實際 token 數、TTFT、TPOT、文字事件間隔、吞吐量、錯誤率與記憶體。
- Benchmark 頁面讀取 `GET /benchmark` 的已保存摘要，可切換輸入長度並比較冷暖與並行。提供 loading、empty 和 error 狀態。

### Modified Files

| 檔案 | 用途 |
| --- | --- |
| `benchmarks/inference.py`、`benchmarks/phase6-ollama-results.json`、`benchmarks/phase6-report.md` | 量測、原始資料與閱讀指南 |
| `backend/main.py`、`frontend/src/` | 基準摘要 API 和 Benchmark 頁籤 |
| `tests/test_inference.py`、`tests/test_api.py` | 串流計時、失敗樣本、整批吞吐量及報告路由 |
| `README.md`、`frontend/README.md`、`docs/LEARNING_LOG.md` | 重跑方式與學習紀錄 |

### Commands and Verification

| 指令或檢查 | 結果 |
| --- | --- |
| 在 `127.0.0.1:11436` 啟動隔離 Ollama，執行 `.venv/bin/python -m benchmarks.inference --output benchmarks/phase6-ollama-results.json` | Ollama 0.40.26、Qwen3 4B Instruct 2507 Q4_K_M，Apple M5 32 GB。共 24 個條件、72 批、270 筆請求。255 筆成功且都達到 128 個輸出 tokens。15 筆失敗都在 4096-token 組，重送其中一筆確認觸發重複 token 保護。失敗樣本與耗時均保留。 [完整結果](../benchmarks/phase6-report.md) |
| `.venv/bin/python -m pytest -q` | 73 項通過，另有 5 則既有 PyMuPDF SWIG 匯入棄用警告。 |
| `npm --prefix frontend run build` 與 Chrome 驗證 | 建置通過，仍有 OpenCC 字典大小提示。用獨立 FastAPI 與 Vite preview 確認 3 個輸入長度的實測列，以及 loading、empty 和 error。 |
| 官方 Homebrew 套件安裝、`vllm serve`、私有環境的 `mlx_lm.generate` | vLLM-Metal 0.36.0.post1 約 6 分鐘完成安裝與短測，日誌確認 MLX 在 GPU 上運算，生成端點回傳 HTTP `200` 與 8 個 tokens。同套件的 MLX LM 也用快取模型離線生成 8 個 tokens。 [Runtime 驗證](../benchmarks/phase6-report.md#runtime-驗證) |

### Decisions, Limitations, and Next Phase

- 固定服務的 8 個並行槽與每槽 4608 個 context tokens。Ollama GPU 配置峰值為 7.61–7.69 GiB。另取樣 `vm_stat`，觀察 1986 筆整機記憶體記錄。
- 延遲用成功樣本計算，吞吐量把失敗請求占用的批次時間算進去。長輸入結果受此合成 prompt 的生成行為影響。每格 3–24 筆，p95 用於比較趨勢。
- Phase 7 是整合與文件。

## Phase 5 — Simple Agent 與結構化日誌擷取

### Completed

- `POST /agent` 透過 Ollama Tool Calling 接收模型提案。後端只派送已註冊的兩個唯讀工具，並在執行前驗證參數。模型收到觀察值後可提出下一步或給出答案。
- `search_documents` 重用現有 Dense 檢索，保留來源片段與引用。`analyze_log` 擷取請求附帶的 Uvicorn 或簡式 HTTP access log，回傳狀態碼統計、方法、路徑與原始行號。這是 Phase 5 的結構化擷取範例。
- 預設最多 4 步、整次 60 秒。驗證失敗的提案也扣步數。同一輪收到多個提案時依序驗證、執行並個別扣步數。超過期限回傳 `504`，到達步數上限回傳 `max_steps`，兩者都可取得已完成的觀察值。

### Modified Files

| 檔案 | 用途 |
| --- | --- |
| `backend/agent.py` | Agent Loop、工具允許清單、參數驗證及日誌規則擷取 |
| `backend/provider.py`、`backend/ollama.py`、`backend/main.py` | Tool Calling 介面、Ollama 傳輸與 FastAPI 路由 |
| `tests/test_agent.py`、`datasets/phase5/api-health.txt` | 工具與停止條件的測試，以及合成 HTTP 日誌 |
| `.env.example`、`README.md`、`backend/README.md` | Agent 模型設定與 API 操作範例 |

### Commands and Verification

| 指令或檢查 | 結果 |
| --- | --- |
| `.venv/bin/python -m pytest -q` | 67 項通過，另有 5 則既有的 PyMuPDF SWIG 匯入棄用警告。涵蓋工具成功、未知工具、無效參數後修正、工具執行失敗、批次提案、步數限制、模型或工具逾時，以及格式異常的模型回覆。 |
| `git diff --check`、`.venv/bin/python -m compileall -q backend tests` | 通過。 |
| 本機 `/api/version`、`/api/show`，搭配 ASGI `POST /documents` 和 `POST /agent` | Ollama 0.40.26 上確認 `qwen3:4b-instruct-2507-q4_K_M` 支援工具呼叫，模型 digest 為 `0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0`。用 `qwen3-embedding:0.6b` 將部署範例匯入 Qdrant 記憶體索引。兩個混合任務各用 3 步，回答文件要求 `200`，範例日誌第 2、3 行各有一筆 `503`。只問日誌的任務用 2 步，僅呼叫日誌工具。 [可重跑的 API 範例](../README.md#測試-agent) |
| 以 `curl` 上傳部署文件並呼叫 Agent，再用 `jq` 檢查回覆 | 連線到暫時啟動的本機 Uvicorn，用真實 Ollama 與隔離的 Qdrant 記憶體索引重跑。回傳 HTTP `200`、`completed`、`steps: 3`，第 1 步 `search_documents` 和第 2 步 `analyze_log` 均為 `ok`，各自回傳文件就緒條件與日誌第 2、3 行的兩筆 `503`。 [手動測試指令](../README.md#測試-agent) |

### Decisions, Limitations, and Next Phase

- 首輪本機測試觀察到模型會在同一則回覆提出兩個呼叫。改成依序驗證與執行，仍依總步數截停。重測確認文件與日誌兩項結果都傳回模型。
- 日誌擷取支援帶 HTTP 方法、路徑與狀態碼的 access log 格式，最多回傳 20 筆範例行，狀態碼統計涵蓋全部符合格式的行。Agent 的答案品質仍取決於工具選擇、證據和模型生成。
- Phase 6 從 TTFT、TPOT、throughput 和記憶體用量的知識關卡開始。

## Phase 4 — Minimal Vue UI

### Completed

- 建立 Vue 3 + Vite 頁籤與共用 Fetch API。Chat 接上文件上傳、Dense 檢索與本機回答，並顯示送給模型的片段與來源。
- Evaluation 透過唯讀的 `GET /evaluation` 載入 Phase 3 實測 JSON，可切換 K。Benchmark 顯示尚無推論量測的空狀態。
- Chat 提供搜尋中、生成中、上傳中、找不到來源和請求失敗的狀態。空結果和搜尋錯誤會停在檢索階段，並保留輸入問題。

### Modified Files

| 檔案 | 用途 |
| --- | --- |
| `frontend/package.json`、`frontend/package-lock.json`、`frontend/index.html`、`frontend/vite.config.js` | Vue 與 Vite 依賴、入口與 API proxy |
| `frontend/src/` | 頁籤、Chat、Evaluation、Benchmark 空狀態、API 呼叫與樣式 |
| `backend/main.py`、`tests/test_api.py` | 讀取已保存的評估報告，驗證成功和缺少檔案 |
| `README.md`、`frontend/README.md`、`docs/STATUS.md`、`docs/LEARNING_LOG.md` | 啟動步驟、驗證與學習紀錄 |

### Commands and Verification

| 指令或檢查 | 結果 |
| --- | --- |
| `npm install`、`npm ci --offline`、`npm run build` | 初次安裝需核准連線 npm registry。使用 Node 24.16.0、Vue 3.5.48、Vite 8.4.6，鎖定檔可重裝，前端建置成功。 |
| `uv run --locked --offline --extra rerank python -m pytest` | 45 項通過，另有 5 則既有的 PyMuPDF SWIG 匯入棄用警告。 |
| 暫時啟動 FastAPI 與 Vite，使用無頭 Chrome 驗證 | multipart 上傳實際建立一段 Qdrant 索引，搜尋取回來源，瀏覽器把原文傳給 Ollama 並呈現回答及引用。Evaluation 的 K=3、K=1 與已存報告一致。375px 寬度可操作頁籤、切換 K，Benchmark 顯示空狀態。 |
| 瀏覽器攔截搜尋請求以控制回應 | 運行中停用重送。 `200 []` 顯示 Empty，`503` 顯示 Error 並保留原問題，兩者均停在檢索階段。臨時前後端已停止，合成文件保留於測試 collection prefix `phase4_check_17368aee`。 |

### 問答呈現調整

- 問題、模型回答及參考來源各有自己的區塊。來源保留與文中標註對應的編號，原文可按需展開。
- 問答提示要求直接輸出正文，並在末尾提供引用編號。前端把模型回傳的引用集中顯示在回答後方，並將「痕跡」或「痕迹」標題辨識為引用段落。
- `npm run build` 通過。用隔離埠的 Vite preview 和無頭 Chrome 回歸驗證上傳、真實問答、來源展開和收合，以及舊標題的顯示替換。
- 前端在顯示前使用 `opencc-js` 1.4.2 將模型回答轉成台灣繁體。用瀏覽器驗證簡繁混寫、引用編號、API 路徑與來源原文。重新建置通過，Vite 針對約 1.10 MB 的獨立字典 chunk 顯示大小提示。字典於首次取得回答時按需載入。
- 用「如何確保服務上線？」重現模型逐段照抄。原本的 Dense 前三名包含服務啟動（0.544）、備份（0.383）及服務日誌（0.376）。前端現在保留第一名，附加片段需達 cosine 0.40 才送進模型。以 Phase 3 的 24 題重跑，傳給模型的候選總數從 72 減到 66，文件級 Recall@3 仍為 1.0000。這個門檻以目前的小型語料與 Embedding 模型核對。
- 回答正文和末尾引用由介面分開呈現。`frontend/src/answer.js` 辨識並去重有效的模型引用，保留程式碼中的括號，遇到完整照抄多段原文時提示使用者查看來源。模型只收到一段資料且未標註引用時，畫面會明確標示本次提供的來源。重測部署題時，兩次模型回覆都聚焦於啟動服務，但具體步驟仍有省略。驗證了帶引用與漏標引用兩種實際回覆。

### RAG 回答品質實測

- 沿用 Phase 3 的 24 題，先對照文件標註 39 個必答要點，再以目前的前端問答程式和本機 Ollama 生成一次。使用隔離的 Qdrant 記憶體索引。實跑指令為 `uv run --locked --offline --no-sync --env-file .env node benchmarks/evaluate_answers.mjs`。
- 每題的標註證據都出現在實際送給模型的片段中。Codex 逐題核對顯示正文後，相關性通過 9/24，來源支持度通過 13/22，完整答覆 9/24。必答要點涵蓋 17/39。結果是單次本機生成的測量。 [逐題報告及離題、漏答案例](../benchmarks/phase4-answer-evaluation.md)

### RAG 回答改善

- Vue 保留同一組 Dense 檢索及篩選流程，改用 `POST /document-answer` 和本機 `qwen3:4b-instruct-2507-q4_K_M`。模型按子問題回答，對每個要點回傳引用編號。後端驗證 JSON 結構及來源範圍，前端保留 OpenCC 與末尾引用。
- 實測刻意分開評估格式與內容。第一輪觀察到 `missing` 欄位引發錯誤的資料不足回覆，移除後重跑整批。已確認兩次提供給模型的 66 個片段完全一致。切題由 9/24 升為 22/24，來源支持由 13/22 升為 22/24，完整由 9/24 升為 20/24，要點覆蓋由 17/39 升到 35/39。q10 仍有數字錯誤，q23 仍有條件過度概括。 [逐題比較](../benchmarks/phase4-answer-improvement.md)
- 執行 `ollama pull qwen3:4b-instruct-2507-q4_K_M`、`uv run --locked --offline --no-sync --env-file .env node benchmarks/evaluate_answers.mjs benchmarks/phase4-answer-improved-run.json`、`npm run build` 與 pytest。51 項測試通過，另有 5 則既有 PyMuPDF 警告。瀏覽器驗證上傳、繁體轉換、末尾引用與 Empty、Error。模型下載約 2.5 GB。

### 模型與生成流程四組對照

- 固定 24 題、66 個檢索片段、順序與評分標準，將兩個模型各搭配新舊流程生成一次。執行 `uv run --locked --offline --no-sync python -m benchmarks.compare_answer_flows benchmarks/phase4-answer-flow-run.json`。在本機 Ollama 0.40.26 成功生成 96 筆，兩個模型的 digest 與前次一致。
- 舊模型在舊、新流程分別有 13、12 題離題，新模型在兩套流程都只有 2 題。固定新模型，新流程讓答齊的題數從 15 增至 20，總要點覆蓋從 28/39 增至 35/39。每組每題是單次生成，評分由 Codex 依相同規則逐題核對。
- 新增對照重跑程式、原始紀錄與逐題報告。前後兩個回答呈現程式已用歷史紀錄驗證 48 筆正文和引用，`.venv/bin/python -m pytest -q` 通過 51 項，另有 5 則既有 PyMuPDF 警告。 [對照報告](../benchmarks/phase4-answer-flow-comparison.md)

### Decisions, Limitations, and Next Phase

- Vue 先呼叫既有 `/search`，再將最多三個片段連同問題送到 `/document-answer`。回答使用單次完整 JSON，來源清單代表模型實際收到的片段。
- 開發和 preview 使用 Vite proxy。獨立靜態部署須配置相同的轉送路由。Evaluation 顯示已存報告；Benchmark 頁面目前提供空狀態。
- 建議下一階段為 Phase 5，先過 Agent loop 和 Tool Calling 的知識關卡。

## Phase 3 — Hybrid Search, Reranking, and Evaluation

### Completed

- `POST /search` 支援 Dense、BM25、Hybrid RRF 與 Hybrid + Cross-Encoder。原有請求預設使用 Dense。
- BM25 保留英文技術識別字，中文使用單字和相鄰雙字。RRF 以 chunk ID 合併名次。Cross-Encoder 在本機 CPU 評分，`hybrid_rerank` 使用與 Hybrid 相同的融合候選。
- 建立 24 道標註題，含 10 道關鍵字、10 道同義改寫和 4 道多來源題。報告輸出 K=1、3、5 的 Hit Rate、Recall、MRR 與每題排名。

### Modified Files

| 檔案 | 用途 |
| --- | --- |
| `backend/hybrid.py`、`backend/reranking.py` | BM25、RRF 與本機 Cross-Encoder |
| `backend/main.py`、`backend/retrieval.py`、`backend/qdrant_store.py` | API 策略選擇、候選與來源讀取 |
| `backend/evaluation.py`、`benchmarks/evaluate_retrieval.py`、`benchmarks/phase3-results.json` | 指標、可重跑的評估與實測結果 |
| `datasets/phase3/`、`tests/test_hybrid.py` | 原創技術語料、標註題與回歸測試 |
| `pyproject.toml`、`uv.lock`、`.env.example`、`README.md`、`docs/` | 選用的重排相依套件、模型設定、操作與學習紀錄 |

### Commands and Verification

- `uv sync --extra rerank` 安裝並鎖定重排相依套件。使用 Hugging Face 模型卡的模型，固定 revision `1427fd652930e4ba29e8149678df786c240d8825`，實測在本機 CPU 可以為文字對評分。
- `uv run --locked --offline --extra rerank python -m pytest` 通過 43 項測試，另有 5 則既有的 PyMuPDF SWIG 匯入棄用警告。
- 透過 FastAPI 的 ASGI 請求測試四個 `POST /search` 策略，實際連到本機 Ollama 與 Docker Qdrant。四個策略皆回傳 HTTP 200 和附引用的片段。
- `uv run --locked --offline --extra rerank python -m benchmarks.evaluate_retrieval` 使用本機 Ollama 0.40.26、`qwen3-embedding:0.6b` 和 Qdrant 記憶體模式跑 24 題、11 份文件、20 個 chunks。每路最多取 8 個候選，RRF 後最多留 8 個供重排。已從報告中的排名重新驗算指標。 [JSON 報告](../benchmarks/phase3-results.json)

### Strategy Comparison

每欄依序為 Hit Rate、Recall、MRR。相關性依文件 ID 標註，按 chunk 排名，計算 Recall 時同一文件只計一次。

| 策略 | @1 | @3 | @5 |
| --- | --- | --- | --- |
| Dense | 0.9583 / 0.8750 / 0.9583 | 1.0000 / 1.0000 / 0.9792 | 1.0000 / 1.0000 / 0.9792 |
| BM25 | 1.0000 / 0.9167 / 1.0000 | 1.0000 / 0.9792 / 1.0000 | 1.0000 / 0.9792 / 1.0000 |
| Hybrid | 1.0000 / 0.9167 / 1.0000 | 1.0000 / 0.9792 / 1.0000 | 1.0000 / 0.9792 / 1.0000 |
| Hybrid + Reranking | 1.0000 / 0.9167 / 1.0000 | 1.0000 / 1.0000 / 1.0000 | 1.0000 / 1.0000 / 1.0000 |

- q21 預期找到部署與備份兩份文件。RRF 的融合候選包含兩份，`deployment.md` 首次出現在第 6 名。重排把它移到第 2 名，讓該題 Recall@3 從 0.5 升到 1.0。Dense 在同一題也找齊兩份。
- 其餘 23 題的 Recall@3 在 Hybrid 與重排後相同，兩策略的 Hit Rate@3 和 MRR@3 都持平。BM25 與 Hybrid 本次三個 K 的指標相同。
- Phase 2 的五題基準沿用原紀錄。表中的 Dense 是在 Phase 3 的同一份 24 題語料上重跑的比較基準。

### Decisions, Limitations, and Next Phase

- BM25 每次從 Qdrant 讀取 payload 並計算語料統計，適合目前的小語料與既有索引。大語料須考慮獨立的倒排索引。重排配對最多 512 tokens，並保留融合名次作為同分順序。
- 這次 24 題的融合候選已涵蓋所有標註來源，因此漏召回的邊界由固定候選測試驗證。樣本為小型原創技術語料，採文件級標註，足以檢查流程和逐題差異。模型下載快取位於本機暫存目錄。
- Phase 4 的 Vue 介面沿用本階段的已存評估報告。

## Phase 2 — Document Ingestion and Dense Retrieval

### Completed

- `POST /documents` 支援 UTF-8 Markdown、TXT 和可擷取文字的 PDF。保留檔名、頁碼、章節、文件 ID 和 chunk ID。
- 沿用本機 Ollama 的 HTTP 用戶端批次產生 Embedding，並把向量、原文和來源欄位存到 Docker 中的 Qdrant。
- `POST /search` 對問題產生查詢向量，以 cosine similarity 找出原文片段並回傳引用。

### Modified Files

| 檔案 | 用途 |
| --- | --- |
| `backend/documents.py`、`backend/retrieval.py`、`backend/qdrant_store.py` | 文件擷取、切塊、索引流程與檢索結果 |
| `backend/main.py`、`backend/ollama.py`、`backend/provider.py` | 匯入和搜尋 API、Ollama Embedding、共用上游錯誤處理 |
| `compose.yaml`、`.env.example`、`pyproject.toml`、`uv.lock` | Qdrant 容器、本機設定與相依套件 |
| `datasets/phase2/`、`tests/test_documents.py`、`tests/test_retrieval.py` | 原創範例與離線測試 |
| `README.md`、`backend/README.md`、`docs/STATUS.md`、`docs/LEARNING_LOG.md` | 啟動、API 範例、進度與學習檢查點 |

### Commands and Verification

| 指令或檢查 | 實測結果 |
| --- | --- |
| `uv sync`、`docker compose config --quiet` | 完成安裝與鎖定相依套件，Compose 設定通過驗證。 |
| `docker info --format '{{.ServerVersion}}'`、`docker compose up -d qdrant` | 確認 OrbStack daemon 可用，並啟動 Qdrant v1.21.0。 |
| `ollama pull qwen3-embedding:0.6b` | 在本機 Ollama v0.40.26 完成下載。模型 digest 為 `ac6da0dfba84a81fdbfbaf330198c33cd77c4cdfc53e8bc50eb581914a15621d`。 |
| `uv run --offline --locked python -m pytest` | 38 項測試通過。PyMuPDF 的 SWIG 型別出現 5 則匯入棄用警告。 |
| 暫時啟動 Uvicorn，實際送出 `POST /documents`、`POST /search` 和 `POST /chat` | 成功匯入三份文字範例與人工產生的兩頁 PDF。詢問 UPS 電池檢查頻率時，第 1 名是 `equipment.pdf › p. 2`。Phase 1 的 `/chat` 仍回傳模型答案。 |
| Qdrant collection 查詢、`points/count`、`points/scroll` 與直接呼叫 `chunk_document` | 複習時預設 collection 有 4 個 points，Phase 2 驗證 collection 有 6 個 points，兩者均使用 1024 維 Cosine。範例驗證 collection 的 `deployment.md` 兩塊文字長度與本機切塊結果相符，分別為 96 和 85 字元。 |

### Dense Retrieval Baseline

先用 `datasets/phase2/` 的三份文件建立索引，共四個 chunk。設定為 600 字元、80 字元重疊、Ollama `qwen3-embedding:0.6b` 和 Qdrant cosine。使用獨立的 collection prefix，讓範例索引和日常資料分開。依 README 的 API 範例逐份上傳，再用下表問題送出 `limit: 3` 即可重跑。PDF 引用驗證在這組查詢之後執行。

| 來源 | 預期 document ID |
| --- | --- |
| `deployment.md` | `6914fb7674b3c71b599149f1b89b7465c420e08171ec7f3a5349bf0e7d23e36e` |
| `backups.txt` | `1d64f4e14c3e9c639d3754b94c8eb41b679ef9bae736195215ade8d238162e6c` |
| `network.md` | `ef5a10cadc58ae2736051a206fc93b53a3ea9ca64f431b05c88f318d6876451d` |

| 範例問題 | 預期來源 | 實際前三個 chunk |
| --- | --- | --- |
| 如何確認服務已經準備好？ | `deployment.md` | 服務啟動 → 備份 → 服務日誌 |
| 怎麼看後端最後幾行日誌？ | `deployment.md` | 服務日誌 → 備份 → 服務啟動 |
| 資料庫快照應保留多久？ | `backups.txt` | 備份 → 服務日誌 → 服務啟動 |
| 人在辦公室外面時，怎麼登入內部工具？ | `network.md` | VPN 連線 → 服務日誌 → 備份 |
| 如何確認 API 與資料庫備份都可正常使用？ | `deployment.md`、`backups.txt` | 備份 → 服務啟動 → 服務日誌 |

實測 **Hit Rate@1 = 1.000、Recall@3 = 1.000、MRR@3 = 1.000**。相關性依 document ID 判定。Recall 的分子計算前 3 個 chunk 中的不同相關文件，MRR 使用第一個相關 chunk 的排名。這是本專案第一份檢索基準，只有五題與三份文件，適合確認整合流程。後續可用較多標註題目比較 dense、hybrid 和 reranking。

### Decisions, Limitations, and Next Phase

- 依 Markdown 章節或 PDF 頁面切分，再按字元數滑動切塊。重疊以局部上下文為主，標題支援 ATX 格式，掃描 PDF 之後需要 OCR。
- 採用同一個 Embedding 模型處理文件和問題，Qwen 查詢使用模型建議的查詢指令。每個模型名稱使用自己的 Qdrant collection。上傳同名同內容的文件會更新相同 points，內容修改後會建立另一份版本。
- 每份上傳以 10 MiB、500 個 chunk 為限。先完成整份文件的 Embedding 再寫入索引，便於安全重送同一份文件。Qdrant 容器與 Ollama Embedding 模型保留在本機，臨時驗證用的 FastAPI 已停止。
- 建議下一階段為 Phase 3。先過 BM25、Hybrid Search、RRF、Reranking 與檢索評估等知識關卡。

## Phase 1 — LLM Provider and Basic API

### Completed

- 建立可從 FastAPI 注入的 `LLMProvider` 介面，並使用 HTTPX 直接呼叫 Ollama 的 `POST /api/chat`。
- 提供 `GET /health` 和非串流 `POST /chat`。輸入錯誤回傳 `422`，上游服務或模型無法使用回傳 `503`，逾時回傳 `504`，上游回覆無法使用回傳 `502`。
- 補上可重現的 Python 相依套件、設定範本、啟動指令、API 範例及測試。

### Modified Files

| 檔案 | 用途 |
| --- | --- |
| `backend/__init__.py`、`backend/main.py` | 後端套件、HTTPX 用戶端的啟動與關閉、路由和錯誤回應 |
| `backend/provider.py`、`backend/ollama.py` | Provider 契約、Ollama 請求和上游錯誤轉換 |
| `pyproject.toml`、`uv.lock` | Python 版本、套件宣告及鎖定版本 |
| `tests/test_api.py`、`tests/test_ollama.py` | API 契約、Ollama 請求與失敗情境 |
| `.env.example`、`README.md`、`backend/README.md` | 模型、逾時設定、啟動指令與 API 範例 |
| `docs/STATUS.md`、`docs/LEARNING_LOG.md` | 驗證、決策與學習檢查點 |

### Commands and Verification

| 指令或檢查 | 實測結果 |
| --- | --- |
| `uv sync` | 沙箱內的首次嘗試因無法解析 PyPI 而失敗。核准後，使用暫存的 uv 快取完成套件下載與環境安裝。 |
| `uv lock --offline`、`uv lock --check --offline` | 鎖定檔已更新，並確認與套件宣告一致。 |
| `uv run --offline --locked python -m pytest` | Python 3.12.14，22 項測試通過。測試覆蓋成功、無效輸入、逾時、斷線、模型缺失、上游異常及格式錯誤。 |
| `ollama serve`、`ollama pull qwen2.5:0.5b`、`uv run --offline --locked --env-file <暫存設定> uvicorn backend.main:app --host 127.0.0.1 --port <測試埠>` | 以官方 Ollama v0.40.26 的暫存 CLI 實測。健康檢查為 `200`。下載模型前，聊天正確回傳 `503`。安裝模型後，同一個聊天請求回傳 `200` 及 `{"answer":"2 plus 2 equals 4."}`。 |

端到端驗證使用 Ollama 模型 `qwen2.5:0.5b`，本次下載的模型 digest 為 `a8b0c51577010a279d933d14c2a8ab4b268079d44c5c8830c0a93900f1827c67`。

### Local Ollama Follow-up

- 在日常 macOS 環境查詢 Ollama 的 `GET /api/version` 和 `GET /api/ps`，確認 v0.40.26 正在回應，且當時載入的模型為 `qwen2.5:0.5b`，與專案 `OLLAMA_MODEL` 設定一致。
- [學習紀錄](LEARNING_LOG.md#ollama-手動操作) 已補上查看服務與模型、手動觸發推論、退出互動模式及卸載模型的步驟。

### Decisions, Limitations, and Next Phase

- `/health` 代表 FastAPI 程序可回應。Ollama 與模型的可用性透過實際聊天請求確認。
- 聊天接受單筆文字，並一次回傳完整答案。連線逾時為 3 秒，讀取逾時預設為 120 秒。每筆請求嘗試一次，避免讀取逾時後重複送出生成請求。
- 本階段驗收已完成。驗證使用暫存的 Ollama 和模型，驗證結束後已停止測試程序。Ollama 首次執行時建立了 `~/.ollama`。日常使用請依 README 啟動本機 Ollama 並下載所選模型。
- 建議下一階段為 Phase 2 — Document Ingestion and Dense Retrieval。先討論文件切塊與 Embeddings，再開始實作。Phase 0 記錄的 Docker daemon 連線問題，需在接入 Qdrant 前重新確認。

## Phase 0 — Repository Bootstrap

### Completed

- 檢查初始 Repository、開發計畫與學習紀錄。
- 補齊目錄骨架、前後端佔位說明、本機設定範本及環境檢查指令。
- 驗收結果符合 Phase 0 計畫。目錄分工清楚，基本指令已記錄，應用程式功能留待後續階段。

### Modified Files

| 檔案 | 用途 |
| --- | --- |
| `README.md` | 專案結構、工具與服務檢查、本機設定方式 |
| `.python-version` | 指定 Python 3.12 |
| `.env.example`、`.gitignore` | 本機服務位址的範本、環境與建置產物的忽略規則 |
| `backend/README.md`、`frontend/README.md` | 前後端佔位與階段範圍 |
| `tests/.gitkeep`、`datasets/.gitkeep`、`benchmarks/.gitkeep` | 保留空目錄結構 |
| `docs/STATUS.md`、`docs/LEARNING_LOG.md` | 進度、驗證結果與學習檢查點 |

### Commands and Verification

| 指令或檢查 | 實測結果 |
| --- | --- |
| `git status --short --branch --untracked-files=all`、`rg --files --hidden --no-ignore -g '!.git'`、`ls -la`、`cat` | 檢查初始骨架與文件，確認 Git 尚無 commit。 |
| `python3 --version`、`python3.12 --version` | 預設為 3.14.7，專案指定的 3.12.14 可用。 |
| `uv --version`、`uv --no-cache python find` | uv 0.12.5，從專案根目錄解析到本機 Python 3.12。初次查找使用的預設快取在沙箱中不可寫，改用 `--no-cache` 完成檢查。 |
| `node --version`、`npm --version` | Node.js 24.16.0、npm 11.13.0。 |
| `docker --version`、`docker compose version` | Docker CLI 29.4.0、Compose 5.1.2。 |
| `docker info --format '{{.ServerVersion}}'` | 目前 Docker context 的 OrbStack socket 不存在，無法連到 daemon。 |
| `ollama --version`、常見安裝路徑檢查、`curl --fail --silent --show-error --max-time 3 http://localhost:11434/api/version` | 目前的 PATH 和檢查過的路徑都找不到 Ollama。本機 HTTP 連線失敗。 |
| `git check-ignore` | 確認 `.env`、`.env.local`、虛擬環境與前端建置產物被忽略，`.env.example` 可納入版本控制。 |
| `python3.12` 一次性骨架檢查 | 驗證 README 相對連結、目錄佔位檔與設定預設值，並在暫存目錄驗證 README 的指令可建立 `.env`、重跑會保留現有值。 |

Phase 0 沒有應用程式程式碼，驗證以文件、設定與目錄檢查為主。本階段沒有執行 pytest。

### Blockers at Phase 0

- Phase 0 的驗收已完成。
- Phase 1 需要可用的 Ollama 服務與模型才能驗證真實 API 呼叫。
- Docker daemon 尚無法連線，等接入 Qdrant 時再驗證。

### Decisions

- Use MacBook as the only development device
- Use Ollama as the primary local LLM runtime
- Use Qdrant through Docker
- Use Vue 3 + Vite for the minimal UI
- Treat vLLM-Metal / MLX LM as an optional inference experiment
- 以 Python 3.12 minor 版本固定專案環境，允許使用已安裝的 3.12 修補版本。
- 以 README 標示前後端用途，其他空目錄用 `.gitkeep` 保留。選擇本機 loopback 位址作為 Ollama 和 Qdrant 的設定預設值。

## Last Updated

2027-01-01
