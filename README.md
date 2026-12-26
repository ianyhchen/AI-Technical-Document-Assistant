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

## 執行測試

```sh
uv run --locked python -m pytest
```

pytest 使用假 Provider 與模擬的 Ollama HTTP 傳輸，可在本機 Ollama 未啟動時執行。
