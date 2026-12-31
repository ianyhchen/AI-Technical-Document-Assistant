# Learning Log

## Current Knowledge Gates

- [x] LLM inference: Prefill, Decode, KV Cache（概念檢查）
- [x] LLM Provider、FastAPI 和逾時處理（概念檢查）
- [x] Embedding and Chunking（概念與實作）
- [x] Dense Retrieval、Cosine Similarity 與 Qdrant（概念與實作）
- [x] Dense Retrieval and BM25
- [x] Hybrid Search and RRF
- [x] Cross-Encoder Reranking
- [x] Retrieval Evaluation
- [x] Agent Loop and Tool Calling（概念確認與實作）
- [ ] OCR and Structured Extraction（已實作 HTTP 日誌結構化擷取範例）
- [x] Inference Benchmarking（概念確認）
- [x] Vue API Integration（實作與 Streaming 概念）

## Completed Topics

### 2026-12-26 — Phase 0 Repository Bootstrap

- **本機環境**。用 `.python-version` 指定 Python 3.12，並從專案根目錄用 uv 確認實際選到的直譯器。
- **設定範本**。`.env.example` 放可公開的預設值，首次複製成由 Git 忽略的 `.env` 後可在本機調整。
- **服務邊界**。`docker --version` 檢查 CLI，`docker info` 會連線到 daemon。`ollama --version` 檢查 CLI，HTTP `/api/version` 則確認本機服務回應。
- **LLM 推論概念檢查**。Prefill 處理輸入並建立 KV Cache。Decode 使用先前 token 已算好的 Key 和 Value，當前 token 仍會計算新的注意力權重。學習者先回答重用與注意力有關的內容，討論後釐清重用的資料是 Key 和 Value，再回覆「繼續」。
- **實作與驗證**。本階段的關鍵檔案是 `README.md`、`.python-version`、`.env.example` 與 `.gitignore`。已檢查 README 連結、設定複製與忽略行為、Python 3.12 解析及各工具的可用性。

### 2026-12-26 — Phase 1 LLM Provider and Basic API

- **Provider 介面**。`backend/provider.py` 定義 `LLMProvider.chat(message: str) -> str`。FastAPI 透過依賴取得 Provider，讓測試能以相同介面注入假實作。
- **請求流程**。`backend/ollama.py` 的 `OllamaProvider.chat` 將文字放進 `messages`，帶著設定中的模型呼叫 `POST /api/chat`，用 `stream: false` 一次取得 `message.content`。
- **逾時的責任分工**。HTTPX 偵測逾時，Provider 轉成 `ProviderTimeout`，`backend/main.py` 的 `chat` 將它轉成 HTTP `504`。討論中釐清了用戶端、Provider 和 HTTP 路由各自在哪一步，使用者確認繼續實作。
- **重試的取捨**。讀取逾時時，Ollama 可能已經開始推論。第一版每個請求只嘗試一次，避免為同一個問題再送出一筆推論。
- **驗證方式**。`tests/test_api.py` 用假 Provider 檢查 API 契約和狀態碼，`tests/test_ollama.py` 用 HTTPX 模擬傳輸檢查 upstream JSON、逾時分類、回覆解析和送出次數。
- **實測結果**。22 項 pytest 通過。實際串接 Ollama v0.40.26 時，模型缺失回傳 `503`；下載 `qwen2.5:0.5b` 後，聊天端點回傳 `200` 與模型答案。

#### Ollama 手動操作

- **確認服務與模型**。用 `curl -fsS http://127.0.0.1:11434/api/version` 檢查 Ollama 是否回應。用 `ollama ls` 看已下載的模型、`ollama ps` 看已載入的模型，並從專案 `.env` 的 `OLLAMA_MODEL` 確認 FastAPI 會使用哪個模型。這次查到本機 Ollama v0.40.26 有回應，當時已載入的模型與專案設定同為 `qwen2.5:0.5b`。
- **觸發推論**。用 `ollama run qwen2.5:0.5b` 直接進入模型互動模式，或向 FastAPI 送出 `POST /chat`，讓 Provider 請 Ollama 載入並執行指定模型。兩條路徑可用於定位問題發生在哪一層。
- **結束測試**。在互動提示字元 `>>>` 輸入 `/bye` 或按 `Control+D` 回到終端機。想立即釋放模型記憶體時，執行 `ollama stop qwen2.5:0.5b` 再用 `ollama ps` 確認。要結束整個服務，可退出 macOS Ollama 應用程式，或在執行 `ollama serve` 的終端機按 `Control+C`。

### 2026-12-27 — Phase 2 Document Ingestion and Dense Retrieval

- **資料流程確認**。使用者指出搜尋時要將整個問題轉成向量，再依相似度尋找片段。討論後確認檔名、頁碼和章節存於 Qdrant point 的 payload，向量用於比較，並在確認後開始實作。
- **擷取與切塊**。`extract_sections` 統一 Markdown 章節、TXT 與 PDF 頁面的文字輸出。`chunk_document` 在每節或每頁內建立 600 字元、80 字元重疊的 chunks。`test_documents.py` 驗證重疊、程式區塊內的標記、UTF-8、PDF 原始頁碼和 chunk ID。
- **Embedding**。`OllamaEmbedder.embed` 用同一個模型把每段文字轉成一個固定維度的向量。Token Embedding 是模型在 token 層級的表示。測試以模擬傳輸檢查兩種請求的模型名稱、查詢指令及無效向量處理。
- **索引與檢索**。`DocumentSearch.index_document` 先完成分批 Embedding，再交給 `QdrantStore.index` 配對向量與 payload。`DocumentSearch.search` 用問題向量找出 nearest points，再從 payload 建立引用。測試用固定向量和 Qdrant 記憶體模式驗證排序、引用、重傳和跨批次失敗處理。
- **實測檢查點**。38 項測試通過。真實 Ollama 和 Qdrant 上跑了五題 dense 基準，並用獨立 PDF 確認引用能指向第 2 頁。完整題目、預期來源和排名見 [Phase 2 進度](STATUS.md#phase-2--document-ingestion-and-dense-retrieval)。

#### 手動檢查與複習

- **Qdrant 與切塊**。用 Dashboard 或 `GET /collections` 選出 collection，再用 `POST /collections/{collection}/points/scroll` 查看 `payload`。從專案根目錄直接呼叫 `chunk_document`，可用 `chunk_id` 對照索引內的原文與來源。實測 `deployment.md` 切出「服務啟動」96 字元和「服務日誌」85 字元。用 12 字元視窗與 4 字元重疊切英文字母時，相鄰片段分別共用 `ijkl` 和 `qrst`。
- **檢索指標**。Hit Rate@1 計算第一名來自相關文件的題目比例。Recall@3 為前三個 chunk 涵蓋的不同相關文件數除以標註文件數，再取各題平均。MRR@3 取前三名中第一個相關 chunk 的排名倒數，前三名皆未命中時記為 0，再取各題平均。雙來源題的實際排序是「備份、服務啟動、服務日誌」，後兩塊同屬一份文件，Recall 只計一次。
- **Ollama 複習**。讀取逾時後重試可能重複觸發推論，並增加排隊或運算負載。若 `ollama ls` 列出模型但 `ollama ps` 為空，可用 `ollama run` 或 `POST /chat` 載入聊天模型，或用 `POST /search` 載入 Embedding 模型，再用 `ollama ps` 確認。

### 2026-12-28 — Phase 3 Hybrid Search, Reranking, and Evaluation

- **候選召回**。使用者正確指出，重排只會讀到已有的候選。若漏掉 D，先看 Dense 和 BM25 的榜單，再檢查 RRF 後是否被候選上限截掉。
- **檢索與融合**。`bm25_search` 使用詞頻、稀有程度與片段長度打分。`reciprocal_rank_fusion` 只用名次，依 chunk ID 將兩路結果相加。測試用同一組排名與不同原始分數核對。
- **重排**。`rerank_candidates` 把每個問題與候選配成一對，依 Cross-Encoder 的分數排序。測試核對模型只收到融合候選，以及分數數量錯誤會回報失敗。
- **評估**。`metrics_at_k` 依文件 ID 判定相關。Recall 去除重複文件，MRR 用第一個相關 chunk 的原始排名。在 q21，重排把已在候選中的部署文件移到第 2 名，改變了 Recall。Hit Rate 和 MRR 在這題維持 1。 [測試與基準](STATUS.md#strategy-comparison)

#### 重排與報告解讀

- **Reranker 與 Cross-Encoder**。Reranker 負責重排檢索階段找到的片段。這個專案用 Cross-Encoder 執行重排，將問題與每個候選片段成對輸入模型，各自取得相關性分數。候選深度決定模型能看到哪些片段。
- **四種策略的比較**。Dense 看向量的語意相似度，BM25 看查詢詞匹配，Hybrid 用 RRF 合併兩路名次。Hybrid + Reranking 在同一批融合候選上重排，因此可以比較重排造成的名次差異。
- **報告欄位**。`settings` 記錄模型版本、切塊、候選深度、評估 K 與資料集規模。`documents` 把檔名對應到文件 ID，`chunks` 把 chunk ID 對應到檔名、文件 ID 和章節。`queries` 保存題型、問題、標註來源與各策略排序。`rerank_candidate_recall` 記錄重排前的融合候選已涵蓋多少標註文件。
- **策略 → K → 指標**。`metrics.hybrid["3"].recall` 表示在 Hybrid 的排名裡，每題取前 3 個 chunks，以不同相關文件數計算 Recall，再對 24 題取平均。本次是 0.9792。`candidate_limit: 8` 則是每路檢索及融合後的候選上限。
- **逐題核對**。q21 需要備份和部署兩份來源。Hybrid 中「服務日誌」在第 6 名，「服務啟動」在第 7 名，因此部署文件已進候選池，`rerank_candidate_recall` 是 1.0。重排把「服務啟動」提到第 2 名，讓 Recall@3 從 1/2 升到 2/2。備份始終排第 1，Hit 和倒數排名維持 1。這次依文件 ID 計分，若要衡量章節命中，可改標註 chunk ID。 [q21 JSON 紀錄](../benchmarks/phase3-results.json)

### 2026-12-28 — Phase 4 Minimal Vue UI

- **Vue 與 FastAPI**。`frontend/src/api.js` 集中 Fetch 呼叫與 HTTP 錯誤檢查。Vite proxy 把 `/api/` 轉送到本機後端。上傳用 `FormData`，提問用 JSON。
- **文件問答**。`ChatView.vue` 先查 `/search`，再將問題和原文片段送到 `/chat`，最後顯示回答及實際提供的來源。直接呼叫 `/chat` 可以進行一般問答。需要文件依據時，先檢索才能把原文交給模型。
- **狀態檢查**。使用者確認 `200 []` 是 Empty，`503` 是 Error。兩者都保留問題，前者提示匯入文件或改寫問題，後者顯示錯誤訊息。瀏覽器驗證了狀態分支與等待時停用重送。
- **資料來源與串流概念**。Evaluation 讀取 Phase 3 JSON，依策略及 K 呈現指標。Benchmark 等待 Phase 6 的量測資料。非串流一次讀取 JSON；串流逐段解碼回覆、追加文字，並處理完成、中止與中途錯誤。
- **驗證**。45 項 pytest 與前端建置通過。實際操作上傳、檢索、回答與引用，並驗證切換 K 和 Benchmark 空狀態。 [執行與驗證紀錄](STATUS.md#phase-4--minimal-vue-ui)

#### RAG 資料流程與引用

- **Retrieval → Augmentation → Generation**。`/search` 找到片段原文和來源欄位。Vue 篩選片段、分配編號，將資料和問題一起送到 `/chat`。Ollama 產生回答文字，前端用 OpenCC 將回答轉成台灣繁體。原始文件片段可在參考來源中展開核對。
- **候選品質會影響回答**。詢問「如何確保服務上線？」時，原先送入的三段也包含備份與服務日誌，模型曾把三段一起照抄。前端現在保留第一名，其他 Dense 片段須達 cosine 0.40 才送入模型。這題因此只提供服務啟動片段。24 題小型基準的候選從 72 減到 66，文件級 Recall@3 維持 1.0000。
- **模型引用與提供的來源**。模型標註的編號會由前端檢查是否對應本次候選、去重後排到回答末尾。如果模型漏標，畫面會說明未標註，或在只提供一段時列出「本次提供給模型的來源」。即使編號有效，仍要用原文確認它是否支持模型的敘述。
- **回答呈現**。問題、模型回答與可展開的參考來源分區顯示。瀏覽器已驗證簡繁混寫轉換、引用移到末尾、技術字串的保留，以及模型照抄來源時顯示提示。 [驗證與已知限制](STATUS.md#問答呈現調整)
- **回答品質評估**。沿用 Phase 3 的 24 題，先從原文列出 39 個必答要點，再核對實測回答的切題程度、來源支持和要點覆蓋。所有必答證據都有送入模型，但顯示答案只涵蓋 17/39 個要點。例如 q12 的 RRF 說明完整，仍加入離題的 MRR 和重排；q15 看到 0.5 的原文卻答成 0。 [逐題結果](../benchmarks/phase4-answer-evaluation.md)
- **改善與複測**。在同一批片段上，改用指令模型和逐點 JSON。對照後發現強制填寫資料不足欄位會引發誤判，因此改為有證據就回答。重跑後 q15 正確回答 0.5，q21 補齊健康檢查與還原驗證。q10 的數字仍錯，提醒我們引用編號合法與句子忠實是兩項檢查。 [改善前後比較](../benchmarks/phase4-answer-improvement.md)

#### 2026-12-29 — 四組對照拆解模型與生成流程

新流程由 Vue 把問題與原始片段交給 `/document-answer`。後端將片段編號，要求模型逐一回答問題中的各部分，並為每個 JSON 要點回傳正文及支撐它的片段編號。後端驗證結構與編號範圍，Vue 將正文轉成台灣繁體並在末尾顯示去重後的引用。每個要點是否切題、有沒有被原文支持，仍需逐題核對。

以同一批 24 題、同順序的 66 個檢索片段與同一評分標準，分別跑過舊模型 `qwen2.5:0.5b` 和新模型 `qwen3:4b-instruct-2507-q4_K_M` 的新舊流程。每組每題生成一次。

| 組別 | 離題 | 無明確回答 | 答齊當題要點 | 總要點覆蓋 |
| --- | ---: | ---: | ---: | ---: |
| 舊模型＋舊流程 | 13/24 | 4/24 | 6/24 | 16/39 |
| 舊模型＋新流程 | 12/24 | 7/24 | 15/24 | 26/39 |
| 新模型＋舊流程 | 2/24 | 1/24 | 15/24 | 28/39 |
| 新模型＋新流程 | 2/24 | 0/24 | 20/24 | 35/39 |

- **換模型主要降低離題**。固定舊流程，換模型後少了 11 題離題。固定新流程，則少了 10 題。
- **新流程主要改善完整性**。固定新模型，離題維持 2/24，答齊由 15/24 增至 20/24。q22 改善後補上同一具名 volume，答齊切換 Embedding 模型後重啟容器的三個要點。
- **離題和無明確回答要分開看**。舊模型改用新流程後，離題少一題，無明確回答增加三題。q03 從離題談停機變成只重述問題。這些是同一批題目的單次實測。 [四組結果、逐題評分與重跑指令](../benchmarks/phase4-answer-flow-comparison.md)

### Phase 5 — Simple Agent 與結構化日誌擷取

- **RAG 與 Agent**。Phase 4 由程式固定先搜尋。Phase 5 讓聊天 LLM 從後端提供的工具定義提議何時搜尋。Embedding 模型在 `search_documents` 內把查詢轉成向量，Qdrant 回傳片段，聊天 LLM 再用這些片段回答。
- **Tool Calling 的責任**。模型回傳的是工具請求。後端在 `Agent.execute_tool()` 查允許清單並驗證參數。`limit: 100` 會成為一筆 `invalid_arguments`，搜尋不會執行。剩餘預算足夠時，模型可修正參數並再提出呼叫。
- **Agent Loop 與終止條件**。`Agent.run()` 把工具觀察值附回對話，再向模型取得下一步。本機測試看到 Ollama 可在同一則回覆提出多個呼叫，因此後端依序處理，每個呼叫都計入總步數。步數上限控制反覆決策，總逾時限制模型和工具的等待時間。
- **觀察與生成分工**。`analyze_log()` 用規則擷取 HTTP 狀態碼、方法、路徑和行號。實際混合任務在 3 步內同時用到兩個工具，答案引用部署文件的 `200` 就緒條件和日誌第 2、3 行的兩筆 `503`。只需要日誌時，實測在 2 步完成。模擬測試另外覆蓋未知工具、參數錯誤後修正、工具失敗、步數上限及逾時。 [驗證紀錄](STATUS.md#phase-5--simple-agent-與結構化日誌擷取)

#### 串流、來源與 Agent 執行紀錄

- **串流何時更新回答**。前端解碼完整的內容事件後，從第一段可顯示的正文開始追加到同一則回答。完成事件到達前若斷線，保留已顯示的文字並標示「回答未完成，連線已中斷」。在第一段正文前斷線則顯示錯誤。這是串流介面的設計，Phase 5 API 一次回傳完整 JSON。
- **提供的來源與模型引用各能證明什麼**。「本次提供給模型的來源」列出實際傳給模型的片段。回答末尾的引用是模型為正文給出的來源指向，Phase 4 後端確認編號對應本次片段。語意是否有根據仍要對照原文，例如原文寫 `600` 而答成 `60` 時，引用編號仍可能有效。
- **怎麼看 Agent 步數**。同一輪的第二個提案再扣 1 步，所有步驟共用整次 60 秒期限。最終回答也扣 1 步。本機混合任務的 `steps: 3` 包含兩次工具執行與一次最終回答。兩筆 `observations` 分別列出 `search_documents` 和 `analyze_log`，各自的 `status: "ok"` 和 `data` 可確認工具確實執行並回傳結果。 [curl 與 jq 試跑](../README.md#測試-agent)
- **工具失敗後模型會看到什麼**。後端把工具名稱、狀態與簡短說明寫入 `role: "tool"` 訊息。執行失敗是 `tool_error`，參數驗證未過是 `invalid_arguments`。有剩餘預算時，模型可以修正參數、換工具，或用已取得的證據回答並交代限制。到達步數或時間上限時，API 回傳停止狀態與已取得的觀察值。

### Phase 6 — Inference Benchmark

- **Attention 與 KV Cache**。每層用目前 token 的 Query 比對 Key，再按權重混合 Value。Prefill 處理輸入並建立各層的 KV Cache。Decode 每次仍會讀取舊的 K/V，並重用已算好的向量。上下文和同時保留的序列越多，Cache 的配置需求通常越大。
- **延遲與吞吐量**。TTFT 是第一段正文出現前的等待，TPOT 是首段之後分攤到每個輸出 token 的時間。ITL 關心相鄰 token 的間隔。Ollama 的串流事件可能含多個 token，實作把事件間隔另存。使用者在知識關卡確認，整組 Tokens/s 上升代表系統處理得更多，p95 TTFT 上升代表較慢的一端要等更久。
- **冷暖與記憶體**。用 `/api/ps` 驗證 cold 批次前模型未駐留、warm 前模型已駐留。多個 cold 請求可以共享一次載入。Ollama 報告的 GPU 配置量與 `vm_stat` 的整機記憶體頁面各有自己的範圍，需分開讀。
- **看懂測量範圍**。先固定 cold 或 warm、輸入長度與同一個模型，再比較並行。成功樣本的延遲要和整組錯誤率一起讀。這份基準也保留了失敗請求和等待時間。 [Phase 6 推論報告](../benchmarks/phase6-report.md)
- **用實測解讀取捨**。256-token 暖請求從並行 1 到 8，整組輸出由 41.2 升至 152.5 tokens/s，p95 TTFT 從 0.22 升至 2.25 秒。4096-token 暖請求則從並行 2 的 18.0 tokens/s 降到並行 8 的 16.1 tokens/s，且後者有 5/24 筆失敗。當輸入較長時，要一起看等待、成功數及整批吞吐量。
- **Runtime 的角色**。Ollama 跑了 Qwen3 4B 完整矩陣。vLLM-Metal 將 vLLM 的服務與排程接到 Apple Silicon 的 MLX GPU 運算，MLX LM 則能直接載入模型生成。後兩套都用 Qwen3 0.6B 實際完成短推論驗證。 [Runtime 版本與測試](../benchmarks/phase6-report.md#runtime-驗證)

## Questions to Review

- 預設的 `python3` 和 uv 從專案根目錄選出的 Python 為什麼可能不同？
- CLI 能顯示版本時，要用什麼指令確認對應服務可以接收請求？
- Decode 每一步重用什麼資料，又需要重新計算什麼？
- 如果模型已開始生成，但 HTTPX 等不到回覆，自動重試會對 Ollama 造成什麼影響？
- 為什麼 `GET /health` 是 200，而同時發出的 `POST /chat` 仍可能是 503？
- 如果 `ollama ls` 列出了模型，但 `ollama ps` 是空的，要如何觸發模型載入？
- 用另一個 Embedding 模型產生查詢向量時，為什麼需要重建文件索引？
- Chunk Size 或 Overlap 調大時，對可檢索的上下文與重複結果有什麼影響？
- q21 若在 RRF 後只保留三筆候選，重排還有機會把部署文件移進前三嗎？
- 改用串流後，前端應在什麼時候開始更新回答？中途斷線時，如何顯示已收到的部分？
- 「本次提供給模型的來源」和模型在回答中標註的引用，各能證明什麼？
- 同一輪的第二個工具提案會消耗什麼預算？如果工具以錯誤結束，下一輪的模型會看到什麼？

## Important Decisions

- Phase 0 只建立骨架。Docker daemon 和 Ollama 在本次檢查中無法連線。
- Phase 1 的模型由後端設定，範例用 `qwen2.5:0.5b`。讀取逾時可設定，API 一次回傳完整回覆。
- Phase 2 先用來源明確的小型資料建立 dense 基準。下一階段可以用較多標註題目比較 BM25、Hybrid Search 與 Reranking。
