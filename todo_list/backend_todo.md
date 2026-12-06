# 後端工作清單與資料庫評估（Backend TODO）

> 產出日期：2026-12-04  
> 依據文件：`Reporter/Readme/README.md`、`Reporter/Readme/architecture.md`、`Reporter/Readme/maintenance_checklist.md`  
> 依據程式：`django_project/` 實際程式碼、`Interface_design/app.py` 實際 API 呼叫  
> 限制：本次沒有連線正式 Neon DB、沒有讀取 `.env` 內容，也沒有對正式資料庫執行 migrate。正式 DB 狀態仍需以唯讀 `audit_schema` 確認。

---

## 0. 一句話結論

**目前的資料庫結構不需要打掉重做。**  
`Category / District / Listing / Favorite / Message / Notification / Report / BrowsingHistory` 的正規化方向是正確的，應保留。

真正要做的是：

1. **先修遷移鏈與測試**：目前全新 DB 無法通過 `0003`，文件上的測試指令也會失敗。
2. **把 catalog API 改成以 DB 為唯一來源**：現在 `/api/categories/`、`/api/districts/` 仍直接讀靜態 `CATALOG`。
3. **新增 `Feedback` 與 `UIEvent` 兩張表**：`Feedback` 已於 2026-12-04 補上；Week11 行為追蹤仍缺 `UIEvent` 事件表。
4. **補齊 API 契約、權限、媒體儲存與部署設定**。
5. **多圖、聊天室、Email 驗證屬於選配**，不要跟核心資料庫重構綁在一起。

---

## 1. 本次實際檢查結果

### 1.1 已通過

```powershell
.\.venv\Scripts\python.exe manage.py check --settings=config.test_settings
# System check identified no issues (0 silenced).

.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run --settings=config.test_settings
# No changes detected
```

這代表目前 **model 與 migration state 沒有落差**，但「state 對」不代表「全新 DB 跑得起來」。

### 1.2 目前會失敗的地方

#### A. 文件上的測試指令會在 `0003` 失敗

```powershell
.\.venv\Scripts\python.exe -B manage.py test marketplace --settings=config.test_settings
```

實際結果：

```text
Found 11 test(s).
RuntimeError: Schema adoption stopped: missing table marketplace_category
```

原因：

- `0001_initial.py` 建立的是舊版文字欄位 `category` / `sub` / `district`。
- `0003_adopt_existing_relations.py` 只用 `SeparateDatabaseAndState` 的 **state operations** 宣告正規化後模型，**database operations 只做驗證，不建表**。
- 因此對「已經有正規化 PostgreSQL schema」的正式 DB 可以接管；對「全新空 DB」會在驗證階段找不到 `marketplace_category` 而停止。

#### B. 合約測試引用了不存在的檔案

```powershell
.\.venv\Scripts\python.exe -B manage.py test marketplace.tests marketplace.test_schema config.test_logging --settings=config.schema_test_settings
```

實際結果：8 個測試，1 個 error：

```text
FileNotFoundError: Interface_design/app_opencode.py
```

目前實際前端入口是 `Interface_design/app.py`，但 `marketplace/tests.py` 仍讀 `app_opencode.py`。Reporter 文件也還寫 `app_opencode.py`，屬於文件與程式脫節。

### 1.3 目前後端模型與 API 現況

已存在的模型：

- `UserProfile`
- `Category`（主分類／子分類自我關聯）
- `District`
- `Listing`
- `Favorite`
- `Message`（扁平訊息，不是 conversation/thread）
- `Notification`
- `Report`
- `BrowsingHistory`（同一使用者＋同一貼文只保留最後一次瀏覽）
- `Announcement`（title、content、created_at）

已存在的 API：

- 認證：register、login、refresh、me、logout
- 使用者：settings
- 貼文：list/detail/create/update/delete、my-listings、favorite、mark_sold、report
- 個人資料：favorites、messages、notifications、history
- 參考資料：categories、districts、announcements

目前缺少或需要修正的重點：

- **`Feedback` model 與 `/api/feedback/` 已補上**（2026-12-04）；匿名可送出，一般使用者只能讀自己的，staff 可讀全部。
- **沒有 `UIEvent` model、`/api/events/`、analytics API**，Week11 行為追蹤尚未落地。
- `CatalogView` 的分類／地區仍讀 `serializers.CATALOG`，不是 DB。
- 公告只回傳最新 3 筆，且沒有完整管理／分頁。
- 多圖上傳尚未支援；前端雖然接受多檔，但只送第一張 `cover_image`。
- Email 驗證、忘記密碼尚未實作。
- Render 本機 media 不是持久儲存。

---

## 2. 資料庫結構需要重構嗎？

### 2.1 結論：核心 schema 不需要重構，應保留

目前 `Listing` 使用 `category_id`、`subcategory_id`、`district_id` 外鍵，是正確的方向。  
相較於舊版把分類／地區存成文字欄位，現在的結構更適合：

- 分類篩選與排序
- 地區篩選
- 資料一致性
- 後續做統計與 Dashboard

因此不建議：

- 把 `Category` / `District` 外鍵改回文字欄位。
- 把 `price` 改成 float；台灣市場用整數 TWD 很合理。
- 把 `BrowsingHistory` 當成完整行為事件表使用。
- 為了一個聊天室功能，現在就把所有訊息資料打掉重做。

### 2.2 真正需要修的是「遷移鏈」，不是資料模型

目前最大的資料庫風險是：**全新環境無法從 0001 直接 migrate 到最終 schema。**

建議處理順序：

1. 先備份正式 DB。
2. 對正式 DB 做唯讀盤點：
   ```powershell
   .\.venv\Scripts\python.exe manage.py showmigrations marketplace
   .\.venv\Scripts\python.exe manage.py audit_schema
   ```
3. 確認正式 DB 已經是正規化 schema，且 `0002`、`0003` 已套用。
4. **不要用 `--fake` 繞過 `0003`**，也不要在未備份前直接對正式 DB 跑遷移。
5. 測試先統一使用 `config.schema_test_settings`，讓 CI 不再被 `0003` 卡住；但另外要補一個「空 DB migration test」，否則 migration 永遠沒被驗證。
6. 之後二選一：
   - **方案 A（建議先做）**：保留正式 DB 的 `0001`～`0003`，新增一個明確的 fresh-install bootstrap 流程，或把 `0003` 改成可重複執行的 idempotent 版本；用空 SQLite／空 PostgreSQL 驗證。
   - **方案 B（較乾淨但較大手術）**：備份後重建乾淨的 migration baseline，正式 DB 以 `--fake-initial` 對齊。這需要更多測試與停機規劃，不建議在期末前直接做。

> 重點：**資料表結構可以沿用；遷移檔需要整理。** 這是技術債，不是 schema 重構。

### 2.3 建議新增的資料表

#### P0：Feedback（已於 2026-12-04 實作）

前端 `Interface_design/app.py` 會呼叫：

- `POST /api/feedback/`（已實作，允許匿名）
- `GET /api/feedback/`（已實作，本人／staff）

實際新增的 model：

```python
class Feedback(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=60)
    student_id = models.CharField(max_length=20)
    group_number = models.PositiveSmallIntegerField()
    feedback_type = models.CharField(max_length=16)  # suggestion / bug / experience / other
    rating = models.PositiveSmallIntegerField()       # 1-10
    content = models.TextField(max_length=1000)
    status = models.CharField(max_length=16, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
```

API 注意事項：

- `POST` 已允許登入者或匿名送出，並套用 throttle。
- `GET` 已收斂權限：一般使用者只能看自己的回饋，staff 可看全部；不回傳所有人的姓名／學號。
- 回傳欄位符合前端目前讀取的：`content`、`name`、`student_id`、`group_number`、`rating`、`status`。
- **前端目前仍把回饋表單放在「個人中心」內，必須登入才看得到。** 後端已可匿名送出；若其他組沒有帳號，下一步需把表單搬到公開頁面或新增公開路由。

#### P1：UIEvent（Week11 行為追蹤）

`BrowsingHistory` 只能記錄「最後一次看過哪篇貼文」，不能做事件序列、停留時間、頁面點擊分析。建議新增獨立事件表，不要改 `BrowsingHistory`：

```python
class UIEvent(models.Model):
    event_id = models.UUIDField(unique=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    session_id = models.CharField(max_length=64, db_index=True)
    seq = models.PositiveIntegerField()
    event_type = models.CharField(max_length=32, db_index=True)  # page_view / nav_click / page_duration / listing_view / favorite / message / report
    page_id = models.CharField(max_length=64, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    occurred_at = models.DateTimeField()
    ui_version = models.CharField(max_length=32, blank=True)
    test_phase = models.CharField(max_length=32, blank=True)
    data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['session_id', 'seq'], name='unique_event_seq'),
        ]
        indexes = [
            models.Index(fields=['event_type', 'occurred_at']),
            models.Index(fields=['page_id', 'occurred_at']),
        ]
```

API 建議：

- `POST /api/events/`：支援單筆與批次；用 `event_id` 做 idempotency，重複事件回傳 duplicate 而不是重複寫入。
- `GET /api/analytics/summary/?from=&to=`：回傳事件數、事件種類、熱門頁面、平均停留時間、listing view 數等。
- 若瀏覽器直接打 API，需處理 CSRF；若是 Streamlit server-to-server，可用 JWT。

#### P2：ListingImage（只有確定要多圖才做）

目前 `Listing` 只有 `cover_image` 與 `image_url`。前端張貼頁接受多檔，但只送第一張。  
如果產品確定要「一篇貼文多張圖」，再新增：

```python
class ListingImage(models.Model):
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name='images')
    image = models.FileField(upload_to='listings/%Y/%m/')
    sort_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
```

若不做多圖，應把前端限制成單張，避免使用者以為可以上傳多張。

#### P2：Conversation / 聊天室（只有確定要做對話串才做）

目前 `Message` 是扁平資料：sender、recipient、listing、body、read_at。  
足以支撐「訊息列表」，但不足以支撐：

- 對話串（thread）
- 已讀／未讀的對話層級
- 同一貼文的多個買賣家對話

若確定要完整聊天室，再新增 `Conversation` / `ConversationParticipant`，並把 `Message` 關聯到 conversation。  
**現在不需要先重構。**

#### P2：Announcement 管理欄位

目前 `Announcement` 只有 title、content、created_at。若要做公告管理，建議補：

- `is_active`
- `published_at`
- `updated_at`
- 可選 `priority` / `created_by`

若只維持首頁最新公告，現在勉強夠用，但 API 應至少支援 `page_size`，且不要固定只回 3 筆。

#### P3：Email 驗證／忘記密碼

若要做，需新增 token 表或使用套件（例如 django-allauth），並設定 SMTP。這不是核心 schema 重構，可以最後做。若不做，前端文案不要聲稱已寄驗證信。

### 2.4 建議補的 constraints / indexes（不影響大結構）

- `Category`：
  - 目前 `unique_together = ('parent', 'slug')` 對 `parent=NULL` 的主分類沒有唯一性（PostgreSQL 的 NULL 不相等）。
  - 建議加 partial unique constraint：`slug` 在 `parent IS NULL` 時唯一。
  - 加 `Meta.ordering = ['sort_order', 'id']`。
- `District`：加 `Meta.ordering = ['sort_order', 'id']`。
- `Message`：加 `(recipient, read_at)` index，常用來查未讀訊息。
- `Notification`：加 `(user, read_at, created_at)` index。
- `Report`：加 `(status, created_at)` index；重複檢舉仍由 API 的 24 小時規則處理。
- `Listing`：可加 `(status, created_at)` index；`price >= 0` 的 CheckConstraint（可選）。
- `UIEvent`：以 `session_id`、`event_type`、`occurred_at` 為主建立索引。

這些都是 additive migration，不需要改掉現有資料表。

---

## 3. 後端工作清單（依優先序）

### P0：先讓專案可驗證、可重建、可上線

- [ ] **備份與盤點正式 DB**
  - 備份 Neon。
  - 執行 `showmigrations marketplace`、`audit_schema`。
  - 確認 `0002`、`0003` 狀態；不要直接 `--fake`。

- [ ] **修復測試與遷移流程**
  - 修正 `marketplace/tests.py` 對 `Interface_design/app_opencode.py` 的引用，改成實際入口 `app.py`，或恢復 canonical 檔名。
  - 讓 CI 使用 `config.schema_test_settings` 跑模型／API 測試。
  - 另外新增「空 DB migration test」；不能只測 `MIGRATION_MODULES = None`。
  - 決定 `0003` fresh-install 修復方案（見 2.2）。

- [ ] **Catalog API 改讀 DB**
  - `GET /api/categories/` 改成查 `Category`，保留 `main=1` / `parent=` 參數。
  - `GET /api/districts/` 改成查 `District`。
  - 靜態 `catalog.json` 只作為 `seed_catalog` 的種子資料或 fallback，不再是 API 真實來源。
  - 確保 `seed_catalog` 執行後 `missing_after` 全部為 0。

- [x] **Feedback model + API（2026-12-04 已完成並套用）**
  - 已新增 `Feedback` model、`0004_feedback` migration、serializer、view、url、Admin。
  - `0004_feedback` 已套用；`audit_schema` 显示 `issues: []`。
  - 直接 POST `/api/feedback/` 已驗證回傳 201，測試資料已 rollback。
  - `POST /api/feedback/`：允許匿名送出，驗證 rating 1–10、feedback_type、content 長度，並套用 throttle。
  - `GET /api/feedback/`：一般使用者只能讀自己的回饋；staff 可讀全部。
  - 已補測試：匿名送出、rating/type 驗證、匿名不可列表、一般使用者不可讀他人回饋。

- [ ] **API contract 文件**
  - 新增 `docs/API_CONTRACT.md` 或 `django_project/API_CONTRACT.md`。
  - 明列 request / response / status code / 錯誤格式 / 分頁格式。
  - 特別標註：前端 `api_items()` 同時接受 list 與 DRF `{count, next, previous, results}`。

- [ ] **環境與部署安全**
  - 建立 `.env.example`，只列欄位名，不寫值。
  - 確認正式環境 `DEBUG=False`、`SECRET_KEY`、`ALLOWED_HOSTS`、`CSRF_TRUSTED_ORIGINS`。
  - 確認 `.env` 不被提交。
  - 確認 media 不會存在 Render 本機；改用 S3 / Cloudinary / persistent disk。

### P1：把核心產品流程補完整

- [ ] **統一列表／詳情／個人中心都走 API**
  - 確認前端不再只依賴 `session_state['created']` 顯示列表。
  - `favorites`、`my-listings`、`messages`、`notifications`、`history`、`settings` 都有實際 API 驗收。

- [ ] **分頁與回應格式一致**
  - `favorites`、`messages`、`notifications`、`history` 目前是固定上限的 list；若要長期使用，建議改 DRF 分頁。
  - `announcements` 目前固定 3 筆；至少支援 `page_size` 或回傳 5 筆。
  - 不要讓前端同時猜「list」與「paginated dict」；契約要寫清楚。

- [ ] **權限與驗證**
  - `MessageView.post` 的 `recipient_id` 目前可指定任意使用者；應限制為貼文賣家或合法對話對象。
  - 檢查 `mark_sold`、`favorite`、`report`、`history clear` 的 owner / auth 行為。
  - 檢查重複檢舉、重複收藏、重複送出訊息。
  - `Report` 的 reason 與 `Listing` 的 status/contact_method 建議用 `TextChoices` 集中管理。

- [ ] **公告管理**
  - Django Admin 增加 list display / filter / search。
  - 若要前台公告頁，補 `Announcement` CRUD 或至少 staff-only 管理 API。

- [ ] **UIEvent + events API**
  - 新增 model/migration。
  - `POST /api/events/` 支援批次與 idempotency。
  - 補 throttle、資料長度限制、`data` JSON 驗證。
  - 決定瀏覽器直打時的 CSRF 策略。

- [ ] **Analytics summary API**
  - 日事件數、事件種類、熱門頁面、平均停留時間、listing view / favorite / message / report 次數。
  - 先做 API + Django Admin，再做 Streamlit Dashboard。

### P2：選配功能

- [ ] **多圖上傳**
  - 新增 `ListingImage`，或明确把前端限制為單張。
  - 舊 `cover_image` 可保留作第一張／相容欄位。

- [ ] **Conversation / 聊天室**
  - 只有確定要做對話串才重構 `Message`。
  - 先做扁平訊息列表也可接受。

- [ ] **Email 驗證／忘記密碼**
  - 需要 SMTP、token、寄信範本、過期與重送機制。
  - 不做就把前端「已寄驗證信」文案移除。

- [ ] **進階搜尋**
  - 目前 `q` 只搜 title/description；可加分類、地區、價格、排序的組合測試。
  - 若要「距離最近」，需要經緯度欄位與地理查詢，這是新功能，不是現有 schema 重構。

---

## 4. API 對照表

| Endpoint | 現況 | 建議 |
|---|---|---|
| `POST /api/auth/register/` | 可用 | 補 Email 驗證（若要做） |
| `POST /api/auth/login/` | 可用 | 保持 |
| `POST /api/auth/refresh/` | 可用 | 保持 rotation/blacklist |
| `GET /api/auth/me/` | 可用 | 保持 |
| `POST /api/auth/logout/` | 可用 | 保持 |
| `GET/PATCH /api/settings/` | 可用 | 保持 |
| `GET/POST /api/listings/` | 可用 | 補契約測試、分頁與錯誤格式 |
| `GET/PATCH/DELETE /api/listings/{id}/` | 可用 | 保持 owner 權限 |
| `GET /api/my-listings/` | 可用 | 保持 |
| `POST/DELETE /api/listings/{id}/favorite/` | 可用 | 保持 idempotent |
| `POST /api/listings/{id}/mark_sold/` | 可用 | 可選：補「重新上架」 |
| `POST /api/listings/{id}/report/` | 可用 | 保持 24h 限制 |
| `GET /api/favorites/` | 可用 | 建議分頁 |
| `GET/POST /api/messages/` | 可用 | 限制 recipient、考慮 conversation |
| `GET /api/notifications/` | 可用 | 建議分頁與未讀數 |
| `GET/DELETE /api/history/` | 可用 | 保持 |
| `GET /api/categories/` | **讀靜態 CATALOG** | 改成讀 DB |
| `GET /api/districts/` | **讀靜態 CATALOG** | 改成讀 DB |
| `GET /api/announcements/` | 最新 3 筆 | 支援 page_size / 公告管理 |
| `POST/GET /api/feedback/` | **已實作** | 匿名可 POST；GET 僅本人／staff |
| `POST /api/events/` | **不存在** | P1 新增 |
| `GET /api/analytics/summary/` | **不存在** | P1 新增 |
| Email 驗證／密碼重設 | **不存在** | P2 決定是否做 |

---

## 5. 建議的 migration 順序

> 前提：先完成正式 DB 備份與 `audit_schema`，且先決定 `0003` fresh-install 修復方案。

1. `0004_feedback`：新增 `Feedback` 與 indexes。
2. `0005_uievent`：新增 `UIEvent` 與 indexes。
3. `0006_listingimage`（選配）：新增 `ListingImage`。
4. `0007_announcement_fields`（選配）：公告管理欄位。
5. 其他 constraints / indexes 可獨立成小 migration。

指令：

```powershell
.\.venv\Scripts\python.exe manage.py makemigrations
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py audit_schema
```

正式環境不要直接把 `migrate` 當成第一步；先確認備份與 migration 狀態。

---

## 6. 建議執行順序（Sprint 規劃）

### Sprint 1：基礎修復（P0）

1. 備份／盤點正式 DB。
2. 修測試入口與 CI 指令。
3. 處理 `0003` fresh-install 問題。
4. Catalog API 改 DB。
5. Feedback model + API。
6. 寫 API contract。

**完成標準：**

- 全新 SQLite／空 PostgreSQL 可以 migrate 到最終 schema。
- `manage.py test` 全綠。
- `seed_catalog` 後 `missing_after` 為 0。
- 前端可以成功送出與讀取自己的回饋。

### Sprint 2：行為追蹤與產品完整度（P1）

1. `UIEvent` model + `/api/events/`。
2. analytics summary API。
3. 公告管理與分頁。
4. 權限／重複行為／錯誤格式測試。
5. 媒體持久化。

**完成標準：**

- 可以收到 `page_view`、`nav_click`、`page_duration`、`listing_view` 等事件。
- 重複 `event_id` 不會重複寫入。
- Dashboard 可以查到每日事件數與熱門頁面。

### Sprint 3：選配功能（P2/P3）

1. 多圖或明確限制單圖。
2. Conversation / 聊天室（若需要）。
3. Email 驗證與忘記密碼（若需要）。
4. 進階搜尋與距離排序（若需要）。

---

## 7. 需要先決定的事

以下問題會影響 schema 與工作量，建議先確認：

1. **正式 DB 是否以目前 Neon normalized schema 為唯一真實來源？**
2. **Week11 行為追蹤 Dashboard 是否在本次驗收範圍？**
3. **刊登是否真的需要多圖？**
4. **訊息是否需要對話串，還是目前扁平列表就夠？**
5. **是否需要 Email 驗證／忘記密碼？**
6. **正式前端入口是 `Interface_design/app.py` 嗎？**  
   目前程式是 `app.py`，但舊文件與測試仍指向 `app_opencode.py`，需收斂。

---

## 8. 最小驗收清單

```powershell
cd django_project

# 1. 靜態檢查
.\.venv\Scripts\python.exe manage.py check --settings=config.test_settings

# 2. 模型與 migration state 是否同步
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run --settings=config.test_settings

# 3. 正式 DB 唯讀盤點（確認備份後再跑）
.\.venv\Scripts\python.exe manage.py showmigrations marketplace
.\.venv\Scripts\python.exe manage.py audit_schema

# 4. 測試（修好入口檔名後應全綠）
.\.venv\Scripts\python.exe -B manage.py test marketplace --settings=config.test_settings
```

另外手動驗收：

- 未登入 `GET /api/auth/me/` 回 401。
- `GET /api/categories/?main=1` 回 8 個主分類，且資料來自 DB。
- `GET /api/districts/` 回傳 DB 地區。
- 刊登草稿 → 我的刊登 → 發布 → 編輯 → 標記售出 → 刪除。
- 收藏 → 取消收藏 → 收藏列表。
- 訊息 → 通知 → 瀏覽紀錄 → 設定。
- `POST /api/feedback/` 成功；一般使用者不能讀取他人回饋。
- `POST /api/events/` 成功；重複 `event_id` 不重複寫入。

---

## 9. 最後判斷

- **資料庫核心結構：現在就行，保留。**
- **資料庫遷移與測試：現在不行，P0 必修。**
- **Feedback：已補上 model、migration、API、Admin 與測試。**
- **行為事件／Dashboard：現在不夠，P1 新增。**
- **多圖／聊天室／Email：現在不夠，但屬選配，不應阻塞核心上線。**

先不要把時間花在「重寫整個資料庫」；把時間花在「修遷移、統一分類來源、補 Feedback、補事件表、讓測試全綠」會得到最大的效益。
