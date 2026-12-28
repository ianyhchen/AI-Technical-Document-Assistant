## 模型缺失
聊天 API 回傳 503 並顯示 model is unavailable 時，先用 `ollama ls` 確認指定模型是否已下載。比對 `.env` 的 `OLLAMA_MODEL` 與模型標籤，缺少時執行 `ollama pull`。

## 模型載入狀態
`ollama ls` 列出已下載至磁碟的模型，`ollama ps` 列出正在執行或暫留在記憶體的模型。用 `ollama run` 送一筆問題即可觸發聊天模型載入。
