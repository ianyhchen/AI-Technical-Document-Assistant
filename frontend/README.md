# Frontend

Vue 3 + Vite 前端，已在 Node.js 24.16.0 驗證。

先依[後端啟動方式](../README.md#啟動後端)啟動 FastAPI，並讓 [Ollama 與 Qdrant](../README.md#匯入與搜尋文件) 可用。文件問答的預設模型可用 `ollama pull qwen3:4b-instruct-2507-q4_K_M` 下載，也可以用 `OLLAMA_DOCUMENT_MODEL` 指定本機模型。若 FastAPI 已在執行，重新啟動即可載入 `POST /document-answer`。

在 `frontend/` 執行：

```sh
npm ci
npm run dev
```

開啟 [本機前端](http://localhost:5173)。Vite 預設把 `/api/` 轉送到 `http://127.0.0.1:8000`，也可在啟動 Vite 時用 `FASTAPI_URL` 指向其他後端位址。

- **Chat**。上傳 Markdown、TXT 或含文字的 PDF。提問時先用 `/search` 取得最多三個片段，再將篩選後的原文送給 `/document-answer`。介面以繁體顯示答案，並將有效來源編號列在末尾。
- **Evaluation**。讀取保存的 Phase 3 報告，切換 K 以查看四種策略的 Hit Rate、Recall、MRR。
- **Benchmark**。讀取已保存的 Phase 6 Ollama 基準。切換輸入長度可對照冷暖請求的延遲、吞吐量、錯誤率和 GPU 配置。 [結果及閱讀方式](../benchmarks/phase6-report.md)

建置並在本機預覽：

```sh
npm run build
npm run preview
```

建置檔在 `dist/`。Vite preview 提供相同的 API 轉送。若另外部署靜態檔，該服務也須將 `/api/` 轉送至 FastAPI。
