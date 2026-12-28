## 更換向量模型
Embedding 模型決定向量空間。文件和查詢要用同一模型，即使兩個模型輸出相同維度，仍須為新模型建立新 collection，並重新匯入文件。

## 批次向量化
OLLAMA_EMBEDDING_MODEL 選擇向量模型。透過 POST /api/embed 可以一次傳入多段文字，依序取得每段的向量。此設定和聊天模型各自獨立。
