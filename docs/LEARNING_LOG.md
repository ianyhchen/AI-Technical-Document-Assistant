# Learning Log

## Current Knowledge Gates

- [x] LLM inference: Prefill, Decode, KV Cache（概念檢查）
- [x] LLM Provider、FastAPI 和逾時處理（概念檢查）
- [ ] Embedding and Chunking
- [ ] Dense Retrieval and BM25
- [ ] Hybrid Search and RRF
- [ ] Cross-Encoder Reranking
- [ ] Retrieval Evaluation
- [ ] Agent Loop and Tool Calling
- [ ] OCR and Structured Extraction
- [ ] Inference Benchmarking
- [ ] Vue API Integration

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

## Questions to Review

- 預設的 `python3` 和 uv 從專案根目錄選出的 Python 為什麼可能不同？
- CLI 能顯示版本時，要用什麼指令確認對應服務可以接收請求？
- Decode 每一步重用什麼資料，又需要重新計算什麼？
- 如果模型已開始生成，但 HTTPX 等不到回覆，自動重試會對 Ollama 造成什麼影響？
- 為什麼 `GET /health` 是 200，而同時發出的 `POST /chat` 仍可能是 503？
- 如果 `ollama ls` 列出了模型，但 `ollama ps` 是空的，要如何觸發模型載入？

## Important Decisions

- Phase 0 只建立骨架。Docker daemon 和 Ollama 在本次檢查中無法連線。
- Phase 1 的模型由後端設定，範例用 `qwen2.5:0.5b`。讀取逾時可設定，API 一次回傳完整回覆。
- 建議下一階段為 Phase 2，先過文件切塊與 Embeddings 的知識關卡，再接入文件處理和密集檢索。
