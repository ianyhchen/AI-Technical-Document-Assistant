## 服務啟動

在專案目錄執行 `docker compose up -d` 啟動服務。
接著請求 `GET /health`。收到 HTTP 200 就代表 API 已就緒，可以接受請求。

## 服務日誌

執行 `docker compose logs --tail 100 api` 查看後端最近一百行日誌。
如果要持續觀察新訊息，在命令後附加 `-f`。
