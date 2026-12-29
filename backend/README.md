# Backend

FastAPI 提供 `GET /health` 和非串流 `POST /chat`。路由依賴 `provider.py` 的 `LLMProvider`，而 `ollama.py` 實作對 Ollama 的 HTTP 請求。請從專案根目錄執行 [README](../README.md#啟動後端) 的啟動與測試指令。

文件路徑由 `documents.py` 擷取和切塊，`retrieval.py` 協調 Embedding 與索引，`qdrant_store.py` 寫入向量與來源資料並依 cosine 分數搜尋。操作範例見 [匯入與搜尋文件](../README.md#匯入與搜尋文件)。

`POST /agent` 透過 `OllamaAgentProvider` 送出工具定義並接收工具提案。`Agent.run()` 管理對話紀錄、步數與總期限，`Agent.execute_tool()` 依允許清單與 Pydantic 規格驗證參數。`analyze_log()` 擷取請求附帶日誌的 HTTP 狀態碼與行號。操作方式見 [測試 Agent](../README.md#測試-agent)。
