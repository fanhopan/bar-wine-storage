# 酒吧公關存酒紀錄系統 - Render 部署版

## 部署到 Render 步驟

1. 將整個資料夾上傳到 GitHub（建立新 repository）
2. 喺 Render 開 New Web Service
3. 連你的 GitHub repository
4. 設定：
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn app:app --bind 0.0.0.0:$PORT`
   - **Environment**:
     - `SECRET_KEY` = 隨便打一串長字（例如 my-secret-key-2026）
     - `FLASK_DEBUG` = false

## 注意

- Render 免費版的 SQLite 資料會喺重啟後消失（建議之後升級用 PostgreSQL 或 Persistent Disk）
- 第一次登入用 admin / admin123
- 部署完成後會有固定網址，例如 `https://your-app-name.onrender.com`

## 本地測試

仍然可以用：
```
python app.py
```
