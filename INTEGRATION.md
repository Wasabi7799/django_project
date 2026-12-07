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

### 刊登或草稿回傳 400：初始化參考選項

Category/District 資料表結構存在不代表裡面已有選項。若前端可選分類但後端拒絕，執行：

```sh
python manage.py seed_catalog
python manage.py seed_catalog --apply
```

第一個命令只預覽缺少筆數；第二個在交易中新增缺少的主分類、子分類與地區，不覆寫既有
名稱或 ID，也不建立貼文／帳號。可重複執行，完成後 missing_after 各項應為 0。
若 Render 與本機 DATABASE_URL 不同，請在 Render Shell 對該環境執行。
前端 app.py 現會翻譯分類、地區、標題、描述、圖片等欄位錯誤，不再只顯示通用 HTTP 400。

### 其他資料表與管理介面刪除帳號修正

唯讀比對目前 DATABASE_URL 指向的 PostgreSQL 後，確認貼文資料表已採 Category/District
外鍵，舊程式模型卻使用 category/sub/district 文字欄位，並漏掉 image_url、使用錯誤價格型別。
模型、序列化與篩選現已恢復為既有外鍵結構；API 對外仍使用相同的分類 slug、地區文字和整數價格。

部署本次全部後端檔案後執行：

```sh
python manage.py migrate marketplace
python manage.py audit_schema
```

0003_adopt_existing_relations 僅驗證必要欄位與外鍵並同步 Django 遷移狀態，沒有資料轉換或建表操作。
若檢查不符會停止，不可使用 --fake 繞過。這是針對現有 normalized PostgreSQL 的接管遷移，
不適用於從空資料庫依 0001 建立的舊文字版結構；該情況需另行規劃並核准轉換／新建方案。

目前測試指令（直接在獨立 SQLite 建立最終模型，不執行正式資料庫接管）：

```sh
python manage.py test marketplace.tests marketplace.test_schema config.test_logging --settings=config.schema_test_settings
```

包含管理介面使用者刪除確認頁及 POST 刪除、所有業務關聯的 cascade/set-null 檢查。
正式 PostgreSQL 僅唯讀檢查，沒有刪除正式使用者或套用 0003。三張 auth 權限中介表的 bigint
主鍵比 Django 模型較寬，保留原型別；此項列於 compatible_type_differences，不進行縮窄。

### 註冊 created_at 相容修正

若日誌顯示 `marketplace_userprofile.created_at` 的 `NotNullViolation`，部署包含
`UserProfile.created_at` 模型欄位和 `0002_userprofile_created_at.py` 的版本後執行：

```sh
python manage.py migrate marketplace
python manage.py showmigrations marketplace
```

應看到 `[X] 0002_userprofile_created_at`。該遷移先檢查欄位是否存在；存在時保留資料，
不存在時才新增並補值。不需刪表、清空帳號、修改已套用的 0001 或使用 `--fake`。
反向遷移刻意保留資料庫欄位，避免刪除歷史時間。此次修正僅在隔離 SQLite 上驗證，
尚未代為對正式 PostgreSQL 執行遷移或註冊測試。

- 單張封面上限 5MB，後端驗證影像內容並重新編碼。Render 預設檔案系統是暫存的；要保留上傳圖片，請在 Render 為付費 Web Service 掛載持久磁碟（例如 `/var/data`），並設定環境變數 `MEDIA_ROOT=/var/data/media`。Free Web Service 不支援持久磁碟。程式已依 `MEDIA_ROOT` 寫入檔案，且 `DEBUG=False` 時會提供 media 路由。已從暫存磁碟遺失的圖片無法由資料庫路徑還原，需重新上傳或從備份復原。
- 註冊、登入可用；Email 驗證與忘記密碼尚待郵件服務設定。前端不宣稱已寄驗證信。
- 本次沒有推送 GitHub、部署 Render 或對正式 PostgreSQL 套用遷移；上線需要部署上述成果。
- Streamlit 視覺載入檢查在本環境未完成；五組通過的測試屬於後端與前端連線合約測試，不等同瀏覽器端到端驗收。
