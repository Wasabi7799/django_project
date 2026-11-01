# 前後端串接與部署

## 本機

在 django_project 使用其虛擬環境執行：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

`migrate` 會在 `.env` 指向的資料庫新增 marketplace 與 JWT blacklist 資料表；執行前確認 DATABASE_URL 是預期資料庫。本次自動測試沒有對該資料庫執行 migrate。

在 Interface_design 執行：

```powershell
$env:CL_TAIPEI_API_BASE_URL = 'http://127.0.0.1:8000/api'
.\.venv\Scripts\python.exe -m streamlit run app_opencode.py
```

前端預設連線上述本機 API。Streamlit secrets 的 API_BASE_URL 優先於環境變數。

## Render

將本次後端修改提交並部署至 Django 的 Render 服務。Build command：

```sh
pip install -r requirements.txt && python manage.py collectstatic --noinput
```

Pre-deploy command（若方案支援）設定 `python manage.py migrate --noinput`。否則在已確認 DATABASE_URL 與備份後，透過 Render Shell 執行此命令，再啟動：

```sh
gunicorn config.wsgi:application --bind 0.0.0.0:$PORT
```

環境設定：DATABASE_URL、SECRET_KEY、DEBUG=False、ALLOWED_HOSTS=django-project-d7kr.onrender.com。前端部署設定：

```toml
API_BASE_URL = "https://django-project-d7kr.onrender.com/api"
```

此檔案屬於前端 Streamlit secrets，請勿將資料庫密碼或 JWT 寫入前端程式碼。

部署後 GET `/api/categories/?main=1`、`/api/listings/`、`/api/announcements/` 應回傳 200；未登入 GET `/api/auth/me/` 應回傳 401。前端以 Python requests 呼叫 API，因此這條流程不是瀏覽器跨來源 fetch。

## 測試

```powershell
.\.venv\Scripts\python.exe -B manage.py test marketplace --settings=config.test_settings
```

測試使用記憶體 SQLite，包含前端實際連線函式到 Django 測試 client 的合約測試，不需要正式帳號或更動 PostgreSQL。測試設定只能用於測試，禁止用來部署。

## 目前限制

- 單張封面上限 5MB，後端驗證影像內容並重新編碼。Render 的本機 media 不保證跨部署保留；正式上傳需持久磁碟或物件儲存。DEBUG=False 時需額外提供 media 服務。
- 註冊、登入可用；Email 驗證與忘記密碼尚待郵件服務設定。前端不宣稱已寄驗證信。
- 本次沒有推送 GitHub、部署 Render 或對正式 PostgreSQL 套用遷移；上線需要部署上述成果。
- Streamlit 視覺載入檢查在本環境未完成；五組通過的測試屬於後端與前端連線合約測試，不等同瀏覽器端到端驗收。
