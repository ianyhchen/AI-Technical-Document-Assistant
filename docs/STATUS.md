# Current Status

## Current Phase

Phase 1 — LLM Provider and Basic API 已完成。Phase 2 尚未開始。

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

2026-12-26
