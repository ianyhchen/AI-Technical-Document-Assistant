# AI Technical Document Assistant

在 macOS 上開發與執行的技術文件問答專案。開發計畫涵蓋本機 LLM、文件檢索、引用、檢索評估與推論基準測試。下一步和實測結果見 [STATUS.md](docs/STATUS.md)。

## 專案結構

| 位置 | 用途 |
| --- | --- |
| [backend/](backend/) | FastAPI 後端與 Ollama 整合 |
| [frontend/](frontend/) | Vue 3 + Vite 前端 |
| [tests/](tests/) | pytest 測試 |
| [datasets/](datasets/) | 授權使用的樣本文件與評估資料 |
| [benchmarks/](benchmarks/) | 推論基準測試 |
| [prompts/](prompts/) | Prompt 範本 |
| [docs/](docs/) | [開發計畫](docs/PLAN.md)、[實作進度](docs/STATUS.md)與[學習紀錄](docs/LEARNING_LOG.md) |

## 檢查本機工具

在 Repository 根目錄執行。uv 會讀取 `.python-version`，使用目前已安裝的 Python 3.12。

```sh
uv --version
uv --no-cache python find
node --version
npm --version
docker --version
docker compose version
ollama --version
```

需要確認服務能接收請求時，再檢查 Docker daemon 和 Ollama HTTP API。

```sh
docker info --format '{{.ServerVersion}}'
curl --fail --silent --show-error --max-time 3 http://localhost:11434/api/version
```

## 準備本機設定

本機尚無 `.env` 時，從範本複製。

```sh
if [ ! -e .env ]; then
  cp .env.example .env
fi
```

`.env.example` 提供 Ollama 位址、模型、讀取逾時及預留的 Qdrant 位址。`.env` 供使用者調整，並由 Git 忽略。

## 啟動後端

啟動 [Ollama for macOS](https://docs.ollama.com/macos)，再下載範例模型。若選用已安裝的其他模型，請將 `.env` 的 `OLLAMA_MODEL` 改成對應的名稱。

```sh
ollama pull qwen2.5:0.5b
uv sync --locked
uv run --locked --env-file .env uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

在另一個終端測試 API。

```sh
curl --fail-with-body http://127.0.0.1:8000/health
curl --fail-with-body http://127.0.0.1:8000/chat \
  -H 'Content-Type: application/json' \
  -d '{"message":"In one sentence, what does a KV cache store?"}'
```

`GET /health` 回傳 `{"status":"ok"}`，表示 FastAPI 正在執行。`POST /chat` 等 Ollama 完成生成後回傳 `{"answer":"..."}`。輸入不合法回傳 `422`，服務或模型無法使用回傳 `503`，上游等待逾時回傳 `504`，上游回覆無法使用回傳 `502`。連線逾時為 3 秒，讀取逾時預設為 120 秒，每筆聊天請求送出一次。

## 匯入與搜尋文件

保持 Ollama 執行，在專案根目錄下載 Embedding 模型並啟動 Qdrant。Phase 1 建立的 `.env` 可以繼續使用，後端會對新增欄位採用 `.env.example` 的預設值。

```sh
ollama pull qwen3-embedding:0.6b
docker compose up -d qdrant
curl -fsS http://127.0.0.1:6333/
```

用上面的 Uvicorn 指令啟動後端，再開另一個終端機上傳 [Phase 2 範例](datasets/phase2) 並搜尋。

```sh
curl --fail-with-body http://127.0.0.1:8000/documents \
  -F 'file=@datasets/phase2/deployment.md'

curl --fail-with-body http://127.0.0.1:8000/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"如何確認服務已經準備好？","limit":3}'
```

- `POST /documents` 回傳文件 ID、檔名與 chunk 數量。支援 UTF-8 Markdown、TXT 及可擷取文字的 PDF，每次一份檔案，最多 10 MiB 或 500 個 chunk。相同檔名與內容重傳會更新相同的 points，內容變更視為另一份文件版本。
- `POST /search` 依 cosine 分數回傳原文、chunk ID、文件 ID、檔名、頁碼、章節和可顯示的引用。Markdown 保留 ATX 標題，PDF 保留頁碼。
- 上游錯誤沿用 `502`、`503` 和 `504`。不支援的檔案格式回傳 `415`，空白或無法擷取的檔案回傳 `422`，超過大小或 chunk 上限回傳 `413`。

索引以 `QDRANT_COLLECTION_PREFIX` 和 Embedding 模型名稱識別。更換 Embedding 模型後，請用該模型重新匯入文件。若同名模型的內容版本改變，可以改用新的 collection prefix 後重建索引。Qdrant 的資料保存在 Compose 的具名 volume。

## Hybrid Search 與重排

`POST /search` 的 `strategy` 可選 `dense`（預設）、`bm25`、`hybrid` 或 `hybrid_rerank`。既有文件的 Qdrant payload 已有原文，BM25 直接讀取這些 chunks。混合策略用 `candidate_limit` 控制每路與融合後的候選深度，預設 20，至少會取到輸出的 `limit`。

```sh
uv sync --locked --extra rerank
uv run --locked --extra rerank --env-file .env uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Cross-Encoder 在首次使用重排時載入到本機 CPU。預設模型由程式固定 revision，也可透過 `RERANKER_MODEL` 和 `RERANKER_REVISION` 選擇模型。API 欄位 `score` 使用所選策略的分數尺度。

```sh
curl --fail-with-body http://127.0.0.1:8000/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"如何確認服務已經準備好？","strategy":"hybrid_rerank","candidate_limit":8,"limit":3}'
```

Ollama 有 `qwen3-embedding:0.6b` 後，可以重跑 24 題評估。評估使用 Qdrant 記憶體模式和真實模型，報告包含候選排名、模型版本與三項指標。 [評估題目](datasets/phase3/queries.json) · [實測報告](benchmarks/phase3-results.json)

```sh
uv run --locked --extra rerank python -m benchmarks.evaluate_retrieval --output /tmp/phase3-results.json
```

## 啟動 Vue 前端

在 Ollama 下載文件問答的預設模型，再啟動 FastAPI 與 Qdrant。`OLLAMA_DOCUMENT_MODEL` 可設定文件問答的模型，`OLLAMA_MODEL` 仍用於一般 `/chat`。

```sh
ollama pull qwen3:4b-instruct-2507-q4_K_M
```

在另一個終端機，從專案根目錄執行：

```sh
cd frontend
npm ci
npm run dev
```

開啟 [本機前端](http://localhost:5173)。Chat 可匯入文件並顯示帶來源的回答，Evaluation 讀取 `GET /evaluation` 的 Phase 3 紀錄，Benchmark 透過 `GET /benchmark` 顯示 Phase 6 結果。建置與預覽方式見 [前端 README](frontend/README.md)。

## 測試 Agent

在專案根目錄執行。先啟動 Ollama、FastAPI 和 Qdrant，再開一個終端機匯入部署範例及送出任務。Agent 預設使用 `qwen3:4b-instruct-2507-q4_K_M`，可用 `OLLAMA_AGENT_MODEL` 指定其他支援 Tool Calling 的模型。 [啟動後端](#啟動後端) · [啟動 Qdrant 與下載 Embedding 模型](#匯入與搜尋文件)

```sh
ollama pull qwen3:4b-instruct-2507-q4_K_M
curl --fail-with-body http://127.0.0.1:8000/documents \
  -F 'file=@datasets/phase2/deployment.md'

python3 -c 'import json; from pathlib import Path; print(json.dumps({
    "task": "根據部署文件，GET /health 回傳什麼才算就緒？附加日誌有達到嗎？請列出實際的狀態碼和筆數。",
    "log_text": Path("datasets/phase5/api-health.txt").read_text()
}))' | curl --fail-with-body http://127.0.0.1:8000/agent \
  -H 'Content-Type: application/json' --data-binary @- \
  -o /tmp/phase5-agent-response.json -w 'HTTP %{http_code}\n'

jq '{status, steps, answer, observations: [.observations[] | {step, tool, status}]}' \
  /tmp/phase5-agent-response.json
```

- 兩工具都成功時，`observations` 會分別有 `search_documents` 與 `analyze_log`，兩筆 `status` 都是 `ok`。執行 `jq '.observations[] | {step, tool, status, message, data}' /tmp/phase5-agent-response.json` 可檢查文件原文和日誌行號。實測文件的就緒條件為 `200`，日誌第 2、3 行各回 `503`。 [合成日誌](datasets/phase5/api-health.txt)
- `answer` 是最終回答，`observations` 是工具結果或錯誤。每次 Agent 執行共 60 秒、最多 4 步。第一個工具提案共用該次模型呼叫的一步，同一輪的後續提案各扣一步並依序執行，最終回答也計一步。
- 本例的 `steps: 3` 對應搜尋文件、分析日誌與最終回答。最後一步的文字出現在 `answer`，前兩步的工具資料則出現在 `observations`。
- `completed` 表示模型已回覆。`max_steps` 以 HTTP `200` 回傳已取得的觀察值，`timeout` 以 HTTP `504` 回傳。這兩種停止情況的 `answer` 都是 `null`。未知工具、無效參數、日誌缺失與工具執行失敗會留下觀察值，模型可在剩餘預算內調整。

## 重跑推論基準

使用專用的本機 Ollama 連接埠。先確認基準模型已下載，再在第一個終端啟動隔離服務。

```sh
ollama pull qwen3:4b-instruct-2507-q4_K_M
OLLAMA_HOST=127.0.0.1:11436 OLLAMA_NUM_PARALLEL=8 OLLAMA_MAX_LOADED_MODELS=1 \
  OLLAMA_FLASH_ATTENTION=true OLLAMA_KV_CACHE_TYPE=f16 ollama serve
```

在第二個終端從專案根目錄執行。測試會卸載及重新載入隔離服務中的指定模型。

```sh
uv run --locked python -m benchmarks.inference --output /tmp/phase6-ollama-rerun.json
```

快速驗證可加上 `--input-lengths 256 --concurrencies 1 4 --repetitions 1`。完整基準每個條件測三批，逐批保存原始計數和記憶體樣本。前端讀取專案中已保存的基準報告。 [結果及閱讀方式](benchmarks/phase6-report.md)

## 執行測試

```sh
uv run --locked python -m pytest
```

pytest 使用假 Provider、模擬的 Ollama HTTP 傳輸和 Qdrant 記憶體模式，可在本機服務未啟動時執行。
