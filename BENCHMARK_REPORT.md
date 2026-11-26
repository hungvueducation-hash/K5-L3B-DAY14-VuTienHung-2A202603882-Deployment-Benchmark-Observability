# Benchmark & Observability Report — Day 14

**Họ tên:** Vũ Tiến Hùng (2A202603882)

**Ngày chạy:** 2026-11-26
**Môi trường:** Windows 10 Pro, Docker Desktop 29.6.2, Python 3.12.10. Agent develop chạy **trực tiếp trên host, 1 process uvicorn** (không phải Docker). Máy đang dùng ~95% RAM trong lúc đo, và các lần đo chạy cùng lúc với các tiến trình khác của máy, nên số tuyệt đối có thể kém hơn máy rảnh.

> **Trạng thái:** Mục 1–3 lấy từ `reports/*.json`; mục 4–5 lấy từ stack Docker thật (screenshot trong `screenshots/`, CSV trong `benchmark-results/`). Không có số liệu nào được ước lượng.
> Stack production phần Part 7 (`06-lab-complete/benchmark-observability/production`) gồm agent ×2 + Nginx + Prometheus + Grafana + Jaeger + Locust, chạy trên Docker Desktop (VM ~2,8 GB RAM). Docker Hub ban đầu chặn pull (429) cho đến khi đăng nhập `docker login`.
> **Sửa lỗi trong đề:** `production/Dockerfile` của Part 7 làm agent crash-loop (`ModuleNotFoundError: No module named 'uvicorn'`) vì package cài bằng `pip install --user` ở builder rồi copy sang `/home/agent/.local` nhưng thiếu `ENV PYTHONUSERBASE`; đã thêm dòng này.

---

## 1. SLO của agent

| SLI                          | SLO                      | Lý do chọn ngưỡng này                                                                                                                                                                                |
| ---------------------------- | ------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| p95 latency `/ask`           | < 500 ms                 | Mock LLM có latency nền ~120–200 ms; 500 ms để người dùng vẫn thấy phản hồi gần như tức thì và còn dư địa cho retrieval + thỉnh thoảng chậm. Đặt theo p95 (không phải avg) vì avg che mất đuôi chậm. |
| Error rate `/ask`            | < 2 %                    | Mock cố ý có ~1% lỗi 503 (`MOCK_ERROR_RATE`); 2% cho phép dao động ngẫu nhiên nhưng vẫn báo động nếu lỗi tăng gấp đôi.                                                                               |
| Accuracy trên golden dataset | ≥ 85 % (quality gate CI) | Đủ cao để chặn regression, vẫn cho phép vài câu khó; mục tiêu thực tế sau khi sửa KB là 100%.                                                                                                        |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`, 300 request/lần)

### 2.1 Concurrency vs latency (agent v2, `MOCK_SLOW_RATE` mặc định 0.03)

| Concurrency | RPS   | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO           |
| ----------- | ----- | -------- | -------- | -------- | ---------- | ------------- |
| 1           | 3.74  | 202.4    | 258.2    | 1737.3   | 1.33 %     | ✅ PASS       |
| 10          | 39.39 | 197.3    | 463.9    | 1714.0   | 1.67 %     | ✅ PASS       |
| 50          | 50.54 | 490.9    | 2538.5   | 3336.7   | 1.33 %     | ❌ FAIL (p95) |
| 100         | 38.44 | 1399.6   | 5190.3   | 5850.2   | 0.00 %     | ❌ FAIL (p95) |

**Nhận xét:** RPS **không** tăng tuyến tính theo concurrency. Từ 1 → 10 RPS tăng ~10 lần (39.4 vs 3.7) vì mỗi request chủ yếu chờ (sleep giả lập LLM) nên chạy song song hiệu quả. Nhưng từ 10 → 50 chỉ tăng thêm ~28% và 100 lại **giảm** (38.4): hệ thống bão hòa ở khoảng 40–50 RPS với 1 process, thêm người dùng chỉ làm hàng đợi dài ra → p50 nhảy từ 197 ms lên 1400 ms. Điểm gãy SLO nằm giữa concurrency 10 và 50. (Error rate ở c=100 bằng 0% là do dao động ngẫu nhiên của lỗi mock ~1%, không có ý nghĩa.)

### 2.2 Tail latency (concurrency 20, 500 request)

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
| ---------------- | -------- | -------- | -------- |
| 0                | 207.7    | 264.9    | 476.4    |
| 0.03 (mặc định)  | 247.0    | 499.1    | 1683.2   |
| 0.1              | 344.1    | 1710.5   | 1733.2   |

**Nhận xét:** Khi tỉ lệ request chậm tăng từ 0 → 10%, avg chỉ tăng ~66% (208 → 344 ms) nhưng p95 tăng ~6,5 lần (265 → 1710 ms) và p99 ~3,6 lần. Chỉ số nhạy nhất với request chậm là **p95/p99**, vì chúng đo trực tiếp nhóm người dùng bị chậm, còn avg bị pha loãng bởi đa số request nhanh. Vì vậy SLO phải đặt theo percentile: một hệ thống có avg đẹp vẫn có thể khiến 1 trong 10 người dùng chờ gần 2 giây. Cũng cần lưu ý RPS giảm 95.5 → 52.6 khi tỉ lệ chậm tăng, vì các request chậm giữ chỗ trong hàng đợi.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`, 23 câu)

| Chỉ số                | Agent v1          | Agent v2          | Agent v2 (sau khi sửa KB)        |
| --------------------- | ----------------- | ----------------- | -------------------------------- |
| Accuracy              | 4.3 % (1/23)      | 91.3 % (21/23)    | **100 % (23/23)**                |
| Avg tokens / câu      | 56.3              | 109.1             | 113.7                            |
| Tổng cost (USD)       | 0.000393          | 0.000762          | 0.000790                         |
| Cost / câu đúng (USD) | 0.00039315        | 0.00003627        | 0.00003436                       |
| Quality gate          | ❌ FAIL (min 80%) | ✅ PASS (min 80%) | ✅ PASS (min 100%, 0 regression) |

**Những câu v2 trả lời sai ban đầu và cách sửa:**

| ID                                                       | Keyword bị thiếu                  | Đã sửa gì                                                                                                                                                             |
| -------------------------------------------------------- | --------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `scaling-03` (Kubernetes HPA scale dựa trên chỉ số nào?) | `cpu`, `memory`, `custom metrics` | Thêm tài liệu vào `KNOWLEDGE_BASE` (`develop/utils/mock_llm.py`), khóa `["hpa","kubernetes","autoscal"]`, nói rõ HPA scale theo CPU, memory hoặc custom metrics.      |
| `security-02` (JWT khác gì API key?)                     | `token`, `hết hạn`, `chữ ký`      | Thêm tài liệu khóa `["jwt"]`: API key cố định không tự hết hạn; JWT là token có chữ ký số, chứa user + thời điểm hết hạn, server xác minh chữ ký mà không cần tra DB. |

Hai khóa mới chỉ khớp 2 câu này nên không ảnh hưởng câu khác: chạy lại eval với `--baseline reports/eval_v2.json` cho **2 câu được cải thiện, 0 regression**.

**Trade-off chất lượng / chi phí / latency giữa v1 và v2:** v2 có bước retrieval nên prompt dài gần gấp đôi (56 → 109 token/câu) và tổng cost tăng ~94%, mỗi câu thêm ~20 ms retrieval. Đổi lại accuracy từ 4% lên 91–100%. Tính theo **cost trên mỗi câu đúng** thì v2 rẻ hơn v1 ~11 lần ($0.0000363 so với $0.000393), vì v1 gần như trả lời sai hết nên mọi token đều lãng phí. Chú ý: p95 eval của v2 dao động (1729 ms ở lần chạy trước, 232 ms sau khi sửa) chỉ vì các request "chậm" ngẫu nhiên của mock rơi vào lần nào, không liên quan đến việc sửa KB.

**CI quality gate:** `.github/workflows/eval.yml` chạy agent v2 và `run_eval.py --min-accuracy 0.85`; script thoát mã 1 nếu không đạt nên PR bị chặn.

---

## 4. Observability stack (production)

Tải nền: Locust 30 user, ramp 5, ~18–19 RPS qua Nginx (`X-API-Key: day14-lab-key`).

### 4.1 Screenshot

- [x] Dashboard Grafana khi đang có tải: [`screenshots/grafana-dashboard.png`](screenshots/grafana-dashboard.png) (chụp lúc thí nghiệm A: Error rate 19,11%, p95 531 ms, Instances up = 2)
- [x] Một trace chậm trong Jaeger: [`screenshots/jaeger-slow-trace.png`](screenshots/jaeger-slow-trace.png)
- [x] Một trace lỗi trong Jaeger (có dấu lỗi ở `POST /ask` 503, `agent.run` và span `chat mock-llm-small`): [`screenshots/jaeger-error-trace.png`](screenshots/jaeger-error-trace.png)
- [x] Trang Alerts của Prometheus với alert đang **firing** (`AgentHighErrorRate`): [`screenshots/prometheus-alert-firing.png`](screenshots/prometheus-alert-firing.png)

Unit test alert rules: `promtool test rules alert_rules_test.yml` → `SUCCESS`.

### 4.2 Thí nghiệm "phá hệ thống"

Thời gian đo bằng script polling `/api/v1/alerts` của Prometheus mỗi 3 giây, **tính từ lúc `docker compose up -d` áp dụng xong** (bản thân việc áp dụng mất ~10–17 giây). Giữa các thí nghiệm hệ thống được đưa về cấu hình gốc.

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` | `AgentHighErrorRate` (pending ở +18,9 s) | **79,2 s** | Error rate (19,11%); "Requests/s theo status code" xuất hiện 503 |
| B | `MOCK_SLOW_RATE=0.3` | `AgentHighLatencyP95` (pending ở +22,4 s) | **143,0 s** | Latency p95/p99 (avg tăng ít hơn) |
| C | `LLM_MODEL=mock-llm-large` | `LLMCostBurnRateHigh` (pending ở +21,5 s) | **139,0 s** | Cost burn rate (USD/giờ) |
| D | `docker pause day14-p7-agent-1` | `AgentInstanceDown` (pending ở +6,8 s) | **36,9 s** (rule `for: 30s`) | Instances up giảm xuống 1 |
| E | `AGENT_VERSION=v1` | **Không có alert mới** | — (chờ 200 s) | Retrieval hit ratio, tokens/s, bảng phiên bản |

Thời gian khớp với tham số `for:` của từng rule (1 phút, 2 phút, 2 phút, 30 giây) cộng thời gian Prometheus scrape/đánh giá.

**Lưu ý trung thực về chất lượng số đo:**
- `AgentInstanceDown` luôn chuyển `pending` thoáng qua 1–7 giây ở đầu mỗi thí nghiệm. Đó là lúc `docker compose up` tạo lại container agent, không phải sự cố thật.
- **Ngưỡng `LLMCostBurnRateHigh` ($2/giờ) quá sát baseline.** Với 30 user và model nhỏ, burn rate baseline đo được khoảng **$1,7–2,0/giờ** (Prometheus trả 2,008 USD/giờ lúc sau thí nghiệm C), nên alert này dao động quanh ngưỡng. Vì thế ở thí nghiệm D và E alert này đã firing sẵn từ giây đầu: đó là tồn dư/dao động baseline, **không** do D hay E gây ra. Với C, tôi chỉ kết luận được vì lúc bắt đầu C baseline sạch (0 alert active) và alert lên `pending` sau 21,5 s; ở thực tế nên nâng ngưỡng hoặc tính theo mức tăng so với baseline.
- Thí nghiệm D: baseline chưa sạch hẳn (còn `LLMCostBurnRateHigh`); chỉ dòng `AgentInstanceDown` (36,9 s) là kết quả của D.

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

Metric hạ tầng (error rate, latency, up) không thấy lỗi **chất lượng** vì agent v1 vẫn trả 200 nhanh và rẻ. Cần phát hiện bằng: (1) **eval chạy định kỳ/trước mỗi deploy** với golden dataset và `--baseline` (như ở mục 3: v1 chỉ đạt 4,3% so với v2 91–100%); (2) metric chất lượng ở tầng ứng dụng, ví dụ tỉ lệ câu trả lời "generic" / retrieval hit ratio giảm (panel "Retrieval hit ratio" đã phản ánh việc mất retrieval); (3) alert theo phiên bản đang chạy (`agent_info`) để biết đã rollback nhầm; (4) phản hồi người dùng (thumbs up/down) và eval trên mẫu traffic thật.

### 4.3 Debug bằng trace

Trace chậm nhất tìm được trong Jaeger (lấy qua API `/api/v3/traces` của Jaeger 2.x, 300 trace gần nhất):

- `trace_id`: `677860dbb7b455091160f16cb7e5f7d3`
- Tổng thời gian: **1708,0 ms**
- Span chiếm nhiều thời gian nhất: `chat mock-llm-small` (**1690,0 ms ≈ 99%**); `agent.retrieve_context` chỉ 14,6 ms. Vậy nút thắt là **lời gọi LLM**, không phải retrieval hay code của agent.
- Dòng log tương ứng (grep theo `trace_id` trong `docker compose logs agent`):

```json
{"ts": "2026-11-26T08:24:58.638006+00:00", "level": "INFO", "service": "observable-agent", "instance": "84e2f61820c0", "event": "llm_call", "trace_id": "677860dbb7b455091160f16cb7e5f7d3", "span_id": "605365b8e56387fb", "request_id": "11892c74b15c", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 74, "output_tokens": 37, "cost_usd": 3.3e-05, "llm_ms": 1689.1}
{"ts": "2026-11-26T08:24:58.638899+00:00", "level": "INFO", "service": "observable-agent", "instance": "84e2f61820c0", "event": "http_request", "trace_id": "677860dbb7b455091160f16cb7e5f7d3", "span_id": "605365b8e56387fb", "request_id": "11892c74b15c", "method": "POST", "route": "/ask", "status": 200, "ms": 1706.7}
```

Trace lỗi (thí nghiệm A): `trace_id` `9922f3b006365747766b662d85b76cd0`, 920 ms, trả 503; log cùng `trace_id` ghi `"event": "llm_error", "error": "Upstream LLM error: 503 Service Unavailable (mock)"` ở instance `5af01f8fd259`. Trong 300 trace gần nhất có 57 trace lỗi; cả 57 đều có lỗi ở span `chat ...` (LLM) và 0 trace lỗi ở `agent.retrieve_context` (đã đếm trực tiếp từ dữ liệu trace).

---

## 5. Benchmark scaling (Locust headless, 100 users, 2 phút)

Số liệu từ `benchmark-results/scale_1_stats.csv` và `scale_3_stats.csv` (dòng `POST /ask`). Số instance được **kiểm chứng bằng Prometheus** (`count(up{job="agent"}==1)`) trong suốt thời gian chạy Locust: lượt 1 luôn = 1, lượt 2 luôn = 3 (mỗi instance nhận đều ~22,7 req/s).

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | 58,9 | 200 | 590 | 1700 | 66 / 6991 (0,94%) |
| 3 | 59,7 | 200 | 290 | 1700 | 72 / 7113 (1,01%) |

**Giải thích kết quả:**
- **RPS gần như không đổi** (58,9 → 59,7) vì tải này bị giới hạn **phía client**: 100 user mỗi người nghỉ 0,5–2 s giữa các lần gọi (`wait_time = between(0.5, 2)`), nên tối đa chỉ sinh ra ~60–65 req/s dù server có mạnh đến đâu. Một instance đã đủ nuốt toàn bộ lượng tải đó, thêm instance không làm RPS tăng.
- **p95 giảm gần một nửa** (590 → 290 ms). Lời giải thích hợp lý nhất (suy luận, chưa đo trực tiếp độ sâu hàng đợi): với 1 instance (1 process uvicorn, 68,7 req/s lúc cao điểm) các lúc dồn request tạo hàng đợi làm đuôi p95 dài ra; 3 instance chia nhỏ tải (~22,7 req/s mỗi cái) nên ít xếp hàng hơn. Đây là lợi ích của scale ở bài này: **độ trễ đuôi**, không phải thông lượng. Cần lặp lại nhiều lần để biết mức chênh 590 vs 290 có ổn định hay không (tôi chỉ chạy mỗi cấu hình một lần).
- **p99 không đổi** (1700 ms) và failures ~1% cả hai: đó là các request bị `MOCK_SLOW_RATE` (3%, thêm ~1,5 s) và `MOCK_ERROR_RATE` (1%) của mock LLM, không liên quan đến năng lực của agent. **Nút thắt nằm ở độ trễ của LLM**, scale ngang agent không sửa được nó (panel "LLM latency" và trace ở 4.3 đều chỉ vào span `chat ...`).

> **Lưu ý về một lượt đo đã bị loại bỏ:** lượt chạy đầu tiên dùng `docker compose run locust` (không có `--no-deps`) khiến Compose tự đưa agent về số replicas mặc định (2) ngay khi bắt đầu, nên cả hai lượt đều chạy với 2 instance (Prometheus cho thấy `count(up)` chuyển 3→2 và 1→2). Hai file CSV đó đã bị xóa và đo lại với `--no-deps`; chỉ số liệu ở bảng trên được dùng.

---

## 6. Kết luận

- 3 điều học được (kết hợp cả load test, eval, observability và scale):
  1. **Average nói dối, percentile nói thật**: slow rate 0 → 10% chỉ làm avg tăng 66% nhưng p95 tăng ~6,5 lần; SLO phải đặt theo p95/p99.
  2. **Thông lượng bão hòa trước khi lỗi xuất hiện**: 1 process đạt trần ~40–50 RPS; vượt concurrency ~10–50 thì latency tăng vọt dù error rate vẫn thấp. Chỉ nhìn error rate sẽ bỏ lỡ sự cố này.
  3. **Đo chất lượng cũng như đo hiệu năng**: eval với golden dataset và `--baseline` cho thấy cả accuracy lẫn regression; v2 đắt hơn mỗi câu nhưng rẻ hơn nhiều trên mỗi câu đúng.
- Nếu đưa agent lên production thật, tôi sẽ thêm: metric tỉ lệ câu trả lời "generic/không có context" (proxy chất lượng), cost/ngày theo user kèm alert theo tốc độ tăng, saturation (số request đang xử lý, độ sâu hàng đợi), và eval chạy định kỳ trên mẫu traffic thật.
