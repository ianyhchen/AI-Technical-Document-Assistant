## Docker 模式
docker --version 只確認 CLI 已安裝。docker info 會連到 Docker daemon。若看到 Cannot connect to the Docker daemon，先打開 OrbStack 並核對 docker context。

## 本機埠佔用
若 Uvicorn 啟動時顯示 address already in use，用 lsof 查詢埠號 8000 的監聽程序。保留已在服務的程序並用 --port 8001 啟動第二個後端。
