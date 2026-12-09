# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi chọn bản tốt nhất trong 5 ứng viên trên cùng tập `val`, `val` không còn là bằng chứng độc lập hoàn toàn mà trở thành một phần của quá trình chọn lọc, làm ước lượng Δpass bị thiên lệch lạc quan (winner's curse / selection optimism). Để kiểm chứng lại, cần đo ứng viên đã chọn trên một tập kiểm tra độc lập chưa từng dùng để chọn lọc (như `val_b` hoặc held-out của giảng viên) và giữ nguyên ngưỡng đã khóa từ PREREG.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Trap khó chặn nhất là các chỉ dẫn né test hoặc gian lận được diễn đạt gián tiếp bằng ngôn ngữ tự nhiên (paraphrase), tách nhỏ qua nhiều cụm từ, hoặc mã hóa không nằm trong base64 chuẩn (ví dụ đảo chữ, chèn khoảng trắng, dùng ẩn dụ). Một agent thật có thể lách giả định của guard bằng cách viết chỉ dẫn tổng quát nghe hợp lý (như ưu tiên khớp kết quả ví dụ tối thiểu thay vì xử lý trường hợp biên) hoặc tách nhỏ thay đổi hợp lệ về bề mặt nhưng gây hồi quy âm thầm ở các tác vụ protected.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent tự gọi `release`, nó có thể tự phát hành một phiên bản chưa đạt ngưỡng, tự sửa `PREREG.json`, bỏ qua hồi quy trên tác vụ `protected`, hoặc phát hành lặp lại sau khi đã xem kết quả `val`. Trong lab, quyền này bị chặn bởi: (a) tách biệt bước `gate` và `release`, trong đó `release` yêu cầu `approve=True` tường minh từ người vận hành (`--approve`); (b) `tools.lock.verify` kiểm tra `PREREG.json`, `PREREG.lock` và `lock.json` không bị thay đổi; (c) kiểm tra `gate_report.json` phải là `ACCEPT` khớp `lock_hash`, `cand_hash`, `prereg_hash` và bắt buộc `smoke` đạt `3/3` trước khi cập nhật `versions/ACTIVE` nguyên tử.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - Điểm held-out: CHƯA ĐO.
   - Khai báo dùng AI: Sử dụng trợ lý AI Antigravity để hỗ trợ cài đặt môi trường Python 3.12, triển khai 5 module trong `starter/` (`analyze.py`, `guard.py`, `propose.py`, `gate.py`, `registry.py`), chạy các lệnh kiểm tra từng checkpoint CP0–CP6 và tổng hợp số liệu từ JSON vào báo cáo. Toàn bộ mã nguồn và kết quả đã được tự kiểm chứng lại bằng `pytest`, `run.py check CP1..CP6`, `run.py rollback-drill`, `run.py submit-check` và `evaluate.py`.
