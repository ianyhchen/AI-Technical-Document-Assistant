## Point 與來源
Qdrant point 儲存向量和 payload。向量用於相似度排序，payload 保存 filename、page、section、chunk_id 與原文。用 points/scroll 或 Dashboard 可以巡覽資料。

## 持久化資料
Qdrant 容器把資料寫到 Compose 的具名 volume。只重啟容器時，既有索引可從同一個 volume 讀回。部署切換到新主機時應先備份資料 volume。
