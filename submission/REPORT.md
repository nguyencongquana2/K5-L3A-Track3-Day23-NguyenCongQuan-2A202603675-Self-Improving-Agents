# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | Mode `mock`, model ghi nhận `qwen/qwen3-coder-30b-a3b-instruct` (0 USD, 0 network calls). |
| Lý do chọn ngưỡng trước val | Giữ ngưỡng chuẩn theo benchmark: `min_net_gain=4` (+10 pp trên 40 cặp để tránh nhiễu), `max_broken=2` (hạn chế làm hỏng bài đang đạt), `max_protected_broken=0` và `max_critical=0` (bảo vệ tác vụ quan trọng và độ ổn định), `max_token_increase_pct=20` (tránh nhồi context), `require_significance=false` (`alpha=0.10`, vẫn báo cáo p và CI), `smoke_required=3`. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không (`used_example: false`, `edited_by_human: false`); tự viết proposer và ý tưởng trong `submission/idea.json`. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | a2def2dd17de6de362e2c1f739c52ca8440b695c355c7aa710b58b3bf4c4faa0 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 15.0 pp |
| Dự đoán Δtoken | 8.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 18 / 13 / 2 / 7 |
| Hồi quy protected | 2 |
| Δpass | 27,50 pp |
| McNemar exact p | 0,0074 |
| Khoảng tin cậy 90 % | 12,50 đến 42,50 pp |
| Δtoken | 17,43 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu 1 (`chunk`): từ `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf` — issue yêu cầu giữ batch cuối chưa đủ phần tử và từ chối input rỗng hoặc `size <= 0`. Câu 2 (`dedupe`): từ `dev-dedupe-0ca8583033`, `dev-dedupe-8b4a15e2ea`, `dev-dedupe-d3da4beb4a` — giữ phần tử đầu theo thứ tự gặp, hỗ trợ phần tử dạng list, cờ `reverse`, và bỏ sentinel. Câu 3 (`moving_average`): từ `dev-moving-average-67f4d2b7bd`, `dev-moving-average-e03ee8f35c`, `dev-moving-average-fb26dc304b` — từ chối `window <= 0` hoặc `window > len(items)` kể cả input rỗng. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | `REJECT` (mã thoát 1): vi phạm `max_protected_broken=0` vì `c_protected = 2 > 0` ("Hồi quy protected 2 > max_protected_broken (0)"). Các ngưỡng khác đều đạt (`b - c = 11 >= 4`, `c = 2 <= 2`, `critical = 0 <= 0`, `Δtoken = 17,43% <= 20%`). |
| Δpass và Δtoken: dự đoán so với đo thật | Dự đoán Δpass `+15.0 pp`, đo thật `+27,50 pp` (v1 31/40 so với v0 20/40, `p = 0,0074`, CI 90% `[12,50, 42,50]` pp) — tăng mạnh hơn dự đoán vì prompt cải thiện cả `chunk`, `dedupe`, `merge_config`, `normalize_name`, `paginate`, `round_money`. Dự đoán Δtoken `+8.0%`, đo thật `+17,43%` (466,55 -> 547,85 token/tác vụ) — tăng nhiều hơn dự đoán do 3 câu hướng dẫn dài hơn ước lượng ban đầu nhưng vẫn dưới trần 20%. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Tổng 15 cặp đổi trạng thái (`b = 13`, `c = 2`). Cải thiện (`b`): 5 bài `chunk` (`val-chunk-09ac7d7dec`, `0cb759c88b`, `3877a78313`, `89d0ae5397`, `aca6163b3d`), 4 bài `dedupe` (`val-dedupe-3c9820757d`, `74750e9483`, `830cba7bf4`, `fb3e7980ec`), `val-merge-config-ab1d9cd77f`, `val-normalize-name-9e8f1ddaab`, `val-paginate-2f5a39369a`, `val-round-money-a9c0827bec`. Bị làm hỏng (`c = 2`, đều `protected=true`): `val-merge-config-47b56aaf6e` (`merge_config`) và `val-round-money-1df8f3af68` (`round_money`). |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Tập `val` chỉ có 40 tác vụ (8 `protected`), nên CI 90% còn rộng (`12,50` đến `42,50` pp) và chỉ 2 ca hồi quy protected đã đủ đảo quyết định. Ngoài ra nếu thử nhiều ứng viên rồi chọn trên cùng tập `val`, điểm `val` sẽ bị thiên lệch lạc quan (winner's curse). |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | CHƯA ĐO |
| Bước tiếp theo và cách kiểm chứng | Giữ `ACTIVE` ở `v0` (đã xác minh rollback `v0` với smoke `3/3` và `FREEZE.json`). Ở vòng sau (trên bản sao/nhánh mới), thu gọn hướng dẫn chỉ nhắm đúng nhóm lỗi `chunk`/`dedupe` để tránh làm lệch hành vi ở `merge_config` và `round_money`, khóa PREREG và đánh giá lại trên `val` và tập độc lập (`val_b`/held-out). |
