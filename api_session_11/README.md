# Lab01

## Thiết kế webhook thanh toán

**a.** Payload `payment.paid` (`id` là id của sự kiện, gửi lại không đổi) trong [sender.py](sender.py):

```json
{
  "id": "evt_1001",
  "type": "payment.paid",
  "created_at": "2026-12-06T10:00:00Z",
  "data": {
    "payment_id": "pay_8f2a",
    "order_id": "ord_42",
    "amount": 150000,
    "currency": "VND",
    "status": "paid"
  }
}
```

**b.** Cơ chế retry và chống cộng trùng:
- Phía sender ([sender.py](sender.py)) thử gửi tối đa `MAX_ATTEMPTS = 4` lần theo exponential backoff **1s, 2s, 4s** khi gặp lỗi phía server (`5xx`). Nếu nhận `200` hoặc lỗi `4xx` thì dừng ngay, không gửi lại.
- Merchant ([receiver.py](receiver.py)) có thể nhận trùng sự kiện nếu đã cộng tiền xong nhưng gặp sự cố trước khi trả phản hồi (trong code mô phỏng bằng biến `simulate_crash = True` trả về `500`); nếu không bỏ qua `id` đã xử lý thì `revenue` sẽ bị cộng 2 lần.

**c.** Xác thực chữ ký và Idempotency:
- Header `X-Signature` = HMAC-SHA256 của raw body với secret chung (`whsec_demo`), kiểm tra bằng `hmac.compare_digest`; sai chữ ký trả `401 {"error": "invalid_signature"}`.
- Merchant lưu `event["id"]` vào `processed_event_ids`; khi gặp lại `id` đã xử lý thì bỏ qua việc cộng tiền và trả `200 {"status": "duplicate"}`.

## Demo

Chạy 2 terminal từ thư mục gốc:

```powershell
# Terminal 1: khởi động webhook receiver (port 5000)
.\venv\Scripts\python.exe .\api_session_11\receiver.py

# Terminal 2: chạy webhook sender
.\venv\Scripts\python.exe .\api_session_11\sender.py
```

Lần 1 `receiver.py` cộng `150000` vào `revenue` nhưng giả lập sập trả `500`; `sender.py` chờ `1s` rồi gửi lại cùng `evt_1001`, lần 2 `receiver.py` nhận ra sự kiện trùng nên trả `200` (`duplicate`) và không cộng tiền lần nữa:

![alt text](lab1_sender.png)

Gửi request với chữ ký sai để kiểm tra trả về `401`:

```powershell
curl.exe -i -X POST http://127.0.0.1:5000/webhooks/payments -H "Content-Type: application/json" -H "X-Signature: wrong_sig" -d '{\"id\":\"evt_1002\"}'
```

![alt text](lab1_bad_signature.png)

---

# Bài tập về nhà

Phân tích **GitLab REST API** (`https://gitlab.com/api/v4`).

## Pattern GitLab dùng

| Pattern | Ở GitLab |
| --- | --- |
| Phương thức chuẩn | `GET`/`POST /projects/{id}/issues`, `GET /projects/{id}/issues/{issue_iid}` |
| Cập nhật một phần | `PUT /projects/{id}/issues/{issue_iid}` `{"state_event": "close"}` (hoặc truyền từng field như `title`) |
| Lọc | `?state=closed&labels=bug` |
| Phân trang | Header `Link` (`rel="next"`, `rel="last"`), `x-next-page`, `x-page`; hỗ trợ `?pagination=keyset` |
| Tham chiếu | Issue nhúng object `author` thu gọn và `_links` (`self`, `notes`, `award_emoji`, `project`) |
| Add / remove | `POST /projects/{id}/members`, `DELETE /projects/{id}/members/{user_id}` |
| Cầu nối | `/projects/{id}/members/{user_id}` lưu `access_level` (`10` Guest, `30` Developer, `40` Maintainer...) và `expires_at` |
| Operation dài | `POST /projects/{id}/export` trả `202 Accepted` khi đang nén dữ liệu nền, client poll `GET /projects/{id}/export` |
| Job chạy lại | GitLab CI/CD: `POST /projects/{id}/jobs/{job_id}/retry` |
| Webhook | Header `X-Gitlab-Token` (secret token) / `X-Gitlab-Event` / `X-Gitlab-Event-UUID` |
| Retry / Rate limit | Vượt giới hạn trả `429 Too Many Requests` kèm header `Retry-After` |

Lọc `state=closed` + phân trang `Link` / `x-next-page` (ví dụ repo `gitlab-org/gitlab` mã hóa URL thành `gitlab-org%2Fgitlab`):

```powershell
curl.exe -i "https://gitlab.com/api/v4/projects/gitlab-org%2Fgitlab/issues?state=closed&per_page=2"
```

![alt text](btvn_pagination.png)

Operation dài (`POST /projects/{id}/export` với project của bạn có quyền Maintainer/Owner và Personal Access Token scope `api`) trả `202 Accepted` để xử lý bất đồng bộ:

```powershell
curl.exe -i -X POST --header "PRIVATE-TOKEN: <YOUR_TOKEN>" "https://gitlab.com/api/v4/projects/<PROJECT_ID>/export"
```

![alt text](btvn_202.png)

## Anti-pattern

1. **Phân trang offset mặc định**: Nhiều endpoint như `GET /projects/{id}/repository/commits` vẫn dùng `page=` và `per_page=`, dễ lệch/trùng dữ liệu khi có commit mới và chậm ở trang sâu (GitLab thậm chí bỏ header `x-total` trên commits vì tốn hiệu năng). Nên dùng `?pagination=keyset` (cursor).
2. **Dùng `PUT` để cập nhật một phần & Hierarchy quá sâu**: API update issue dùng `PUT /projects/{id}/issues/{issue_iid}` cho partial update thay vì `PATCH`; ngoài ra có endpoint lồng quá sâu như `/projects/{id}/issues/{issue_iid}/notes/{note_id}/award_emoji/{award_id}`.
3. **Không có field mask**: Truyền `?fields=id,title` bị bỏ qua, API vẫn trả nguyên object đầy đủ (muốn chọn trường phải dùng GraphQL API):

```powershell
curl.exe -s "https://gitlab.com/api/v4/projects/gitlab-org%2Fgitlab/issues?per_page=1&fields=id,title"
```

![alt text](btvn_fields.png)
