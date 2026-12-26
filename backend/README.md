# Backend

FastAPI 提供 `GET /health` 和非串流 `POST /chat`。路由依賴 `provider.py` 的 `LLMProvider`，而 `ollama.py` 實作對 Ollama 的 HTTP 請求。請從專案根目錄執行 [README](../README.md#啟動後端) 的啟動與測試指令。
