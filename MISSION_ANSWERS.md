# Day 14 Lab — Mission Answers

> Mọi con số/output dưới đây lấy từ lần chạy thật trên máy local (Windows 10, Docker Desktop 29.6.2, Python 3.12) ngày 2026-11-26.
> Mục nào chưa làm được được đánh dấu **CHƯA LÀM** kèm lý do.

---

## Part 1: Localhost vs Production

### Exercise 1.1: Anti-patterns tìm thấy trong `01-localhost-vs-production/develop/app.py`

1. **API key và DB password hardcode** (`OPENAI_API_KEY = "sk-..."`, `DATABASE_URL = "postgresql://admin:password123@..."`) → push lên GitHub là lộ secret.
2. **Log ra secret**: `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")`. Đã xác nhận trong log khi chạy thật: `[DEBUG] Using key: sk-hardcoded-fake-key-never-do-this`.
3. **Không có config management**: `DEBUG = True`, `MAX_TOKENS = 500` cứng trong code, không đọc từ env.
4. **Dùng `print()` thay vì logging có cấu trúc** → không có level, không parse được bằng log aggregator.
5. **Không có health check** (`GET /health` → 404 khi chạy thật) → platform không biết khi nào cần restart.
6. **Port cố định 8000** và **host `localhost`** → không chạy được trong container, không đọc `PORT` do Railway/Render cấp.
7. **`reload=True`** (debug reload) bật cứng trong lúc chạy.
8. **Không xử lý SIGTERM / graceful shutdown**.
9. **API nhận `question` qua query string**, không nhận JSON body: lệnh `curl -d '{"question":"Hello"}'` trả **422** (đã thử).

### Exercise 1.2: Chạy basic version

- `POST /ask?question=Hello` → 200, `{"answer": "Agent đang hoạt động tốt! (mock response) ..."}`. Chạy được, nhưng không production-ready vì các lỗi ở trên.
- `GET /health` → **404**; `POST /ask` với JSON body → **422**.

### Exercise 1.3: Bảng so sánh

| Feature | Develop (basic) | Production (advanced) | Tại sao quan trọng? |
|---|---|---|---|
| Config | Hardcode trong code | Env vars qua `config.py` (`Settings`, `validate()` fail-fast) | Đổi config giữa dev/staging/prod không sửa code; secret không nằm trong git |
| Secrets | Key nằm trong code và bị in ra log | Đọc từ env, không log secret | Tránh rò rỉ credential |
| Health check | Không có | `/health` (liveness) + `/ready` (readiness, 503 khi chưa sẵn sàng) | Platform restart container hỏng, load balancer chỉ gửi traffic vào instance sẵn sàng |
| Logging | `print()` | JSON có cấu trúc | Dễ tìm kiếm/lọc trong Datadog, Loki… |
| Shutdown | Đột ngột | Graceful: `lifespan` + SIGTERM handler | Request đang chạy không bị cắt khi deploy/scale |
| Port/host | Cứng `localhost:8000` | `HOST=0.0.0.0`, `PORT` từ env | Chạy được trong container và trên Railway/Render |
| Reload | `reload=True` luôn bật | Chỉ khi `DEBUG=true` | Không bật chế độ debug ở production |

Kết quả chạy thật bản production (port 8001): `/` → 200, `/health` → 200 (`status: ok`), `/ready` → 200 (`ready: true`), `/metrics` → 200, `/ask` với `{}` → 422 `question field is required`.

### Checkpoint 1
- Hardcode secret nguy hiểm vì code vào git/log là lộ; dùng env var thay thế.
- Health check cho platform biết process còn sống / sẵn sàng.
- Graceful shutdown = nhận SIGTERM, ngừng nhận request mới, xử lý xong request đang chạy rồi thoát.

---

## Part 2: Docker

### Exercise 2.1: Câu hỏi về `02-docker/develop/Dockerfile`

1. **Base image:** `python:3.11` (bản đầy đủ, ~1 GB).
2. **Working directory:** `/app`.
3. **Vì sao `COPY requirements.txt` trước?** Docker cache theo từng layer. Dependencies ít đổi hơn code, nên copy + `pip install` trước thì khi chỉ sửa code, layer cài thư viện được dùng lại từ cache → build nhanh hơn nhiều.
4. **CMD vs ENTRYPOINT:** `CMD` là lệnh mặc định, có thể bị ghi đè bằng đối số của `docker run`. `ENTRYPOINT` là chương trình cố định của container, đối số của `docker run` được nối thêm vào sau nó (muốn ghi đè phải dùng `--entrypoint`).

### Exercise 2.2: Build và run (develop)

```
docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
docker run -p 8021:8000 my-agent:develop
```
- `POST /ask?question=What+is+Docker` → 200; `GET /health` → 200.
- Kích thước image: **1.67 GB** (`docker images my-agent:develop`).

### Exercise 2.3: Multi-stage build

- **Stage 1 (builder):** `python:3.11-slim` + `gcc`, `libpq-dev` để cài dependencies vào `/root/.local` (`pip install --user`).
- **Stage 2 (runtime):** `python:3.11-slim` sạch, chỉ `COPY --from=builder` thư mục package + code, tạo user non-root `appuser`, có `HEALTHCHECK`, chạy `uvicorn --workers 2`.
- **Vì sao nhỏ hơn:** compiler, apt cache và build tools nằm lại ở stage builder và bị bỏ đi; base `-slim` thay vì bản đầy đủ.

Kết quả đo:

| Image | Kích thước |
|---|---|
| `my-agent:develop` (single-stage, `python:3.11`) | **1.67 GB** |
| `my-agent:advanced` (multi-stage, slim) | **240 MB** |
| Chênh lệch | giảm **~85.6%** (nhỏ hơn ~7 lần) |

Container advanced chạy bằng `uid=999(appuser)` (non-root) và trạng thái `healthy`; `GET /health` → `{"status":"ok","version":"2.0.0"}`, `POST /ask` → 200.

> Lưu ý quan sát: dòng log JSON của `02-docker/production/main.py` bị lồng dấu nháy (`"msg":"{"event": "request"...}"`) nên **không phải JSON hợp lệ**. Ở Part 6 tôi tự viết `JsonFormatter` để tránh lỗi này.

### Exercise 2.4: Docker Compose stack (`02-docker/production`)

```
                 ┌──────────┐   :80 / :443
   Client ─────▶ │  Nginx   │  (reverse proxy, rate limit 10r/s, security headers)
                 └────┬─────┘
                      │ http://agent:8000   (mạng nội bộ `internal`)
                 ┌────▼─────┐
                 │  Agent   │  FastAPI, không publish port ra ngoài
                 └──┬────┬──┘
        redis:6379  │    │  qdrant:6333
              ┌─────▼┐  ┌▼───────┐
              │Redis │  │ Qdrant │   (volume redis_data / qdrant_data)
              └──────┘  └────────┘
```

- 4 service được start: `agent`, `redis`, `qdrant`, `nginx`. Chúng giao tiếp qua network bridge `internal` bằng tên service (DNS của Docker). Chỉ Nginx publish port ra host (80/443); `depends_on` + healthcheck đảm bảo thứ tự khởi động (redis/qdrant healthy trước agent).
- Test thật: `curl http://localhost/health` → 200; `POST /ask` qua Nginx → 200.
- Ghi chú: compose tham chiếu `env_file: .env.local` nhưng repo không có file này (bị `.gitignore`) → phải tạo file rỗng trước khi `docker compose up`.

### Checkpoint 2
Đã hiểu cấu trúc Dockerfile, lợi ích multi-stage (nhỏ hơn, an toàn hơn), orchestration bằng Compose; debug bằng `docker logs` / `docker exec`.

---

## Part 3: Cloud Deployment

### Exercise 3.1: Deploy Railway — **đã deploy**
- **URL:** https://agent-production-2911139e.up.railway.app
- Deploy bằng Railway CLI (cài `npm i -g @railway/cli`, `railway login`, `railway init`, `railway add --database redis`, `railway variables ...`, `railway up`, `railway domain`) từ thư mục `06-lab-complete` — chính là agent Part 6 chứ không phải bản mẫu `03-cloud-deployment/railway`. Chi tiết lệnh và biến môi trường ở [DEPLOYMENT.md](DEPLOYMENT.md).
- Kết quả test public: `/health` → 200, `/ready` → 200 (Redis đã kết nối), `/ask` không key → **401**, có key → **200**, gọi liên tiếp 15 lần → 9 lần `200` rồi `429` (rate limit 10 req/phút lưu trong Redis).
- `check_production_ready.py --public-url <URL>`: `✅ Public URL: GET .../health → 200`.
- Screenshot: [dashboard](screenshots/dashboard.png), [running](screenshots/running.png), [test](screenshots/test.png) (ảnh test dựng từ output thật của curl, không phải ảnh chụp terminal).
- Ghi chú: Railway hiển thị gói dùng thử "30 days or $5.00 left" nên dịch vụ có thể ngừng khi hết hạn.

### Phần deploy Render của Exercise 3.2 — **không làm** (chỉ cần deploy thành công ít nhất 1 nền tảng, theo Checkpoint 3). `06-lab-complete/render.yaml` đã được viết sẵn và qua kiểm tra tĩnh của script chấm.

### Exercise 3.2: `render.yaml` khác `railway.toml` thế nào (đọc từ file mẫu `03-cloud-deployment/`)
| | `railway.toml` | `render.yaml` |
|---|---|---|
| Phạm vi | Chỉ cấu hình build/deploy của **1 service** | Blueprint mô tả cả **hạ tầng**: web service + Redis |
| Builder | `NIXPACKS` hoặc `DOCKERFILE` | `runtime: python` hoặc `docker` |
| Biến môi trường | Đặt qua dashboard/CLI (`railway variables set`) | Khai báo ngay trong file: `value`, `generateValue: true`, `sync: false` |
| Health check | `healthcheckPath`, `healthcheckTimeout` | `healthCheckPath` |
| Redis | Thêm plugin riêng trên dashboard | Khai báo `type: redis` trong cùng file |
| Region/plan | Chọn trên dashboard | `region`, `plan` trong file |

---

## Part 4: API Security

> Đã chạy `04-api-gateway/develop` (port 8003) và `04-api-gateway/production` (port 8004). Lưu ý code thật dùng endpoint `/auth/token` với tài khoản `student/demo123` và `teacher/teach456`, khác với CODE_LAB (`/token`, `admin/secret`).

### Exercise 4.1: API Key (develop)
- **Check ở đâu?** Dependency `verify_api_key` (`Security(APIKeyHeader("X-API-Key"))`) gắn vào `/ask` qua `Depends`.
- **Sai key?** Thiếu key → **401**, sai key → **403**.
- **Rotate key?** Đổi biến môi trường `AGENT_API_KEY` rồi restart (không sửa code); muốn không downtime thì cho phép tạm 2 key cũ/mới.

```
không key  → {"detail":"Missing API key. Include header: X-API-Key: <your-key>"} [401]
sai key    → {"detail":"Invalid API key."} [403]
đúng key   → {"question":"Hello","answer":"..."} [200]
```

### Exercise 4.2: JWT (production)
Flow: `POST /auth/token` (username/password) → server ký JWT HS256 (`sub`, `role`, `iat`, `exp` = 60 phút) → client gửi `Authorization: Bearer <token>` → `verify_token` kiểm tra chữ ký + hạn, không cần tra DB.
```
login sai mật khẩu → 401 Invalid credentials
/ask không token    → 401 Authentication required
/ask có token       → 200
```

### Exercise 4.3: Rate limiting
- **Algorithm:** Sliding Window (deque timestamp mỗi user, bỏ timestamp cũ hơn 60 giây).
- **Limit:** user **10 req/phút**, admin **100 req/phút** (`rate_limiter_user`, `rate_limiter_admin`).
- **Bypass cho admin:** không phải vô hạn — admin dùng limiter riêng với hạn mức 100 req/phút.

Kết quả thật (student gọi 12 lần liên tiếp): `1..10 → 200, 11 → 429, 12 → 429`. Response 429:
```
HTTP/1.1 429 Too Many Requests
x-ratelimit-limit: 10 | x-ratelimit-remaining: 0 | retry-after: 56
{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":56}}
```
Teacher (admin) gọi 12 lần: cả 12 đều **200**. `/admin/stats`: student → 403, teacher → 200.

### Exercise 4.4: Cost guard
Bản trong `04-api-gateway/production/cost_guard.py` lưu **in-memory** (mất khi restart, không chia sẻ giữa các worker). Cách tiếp cận của tôi: chuyển sang **Redis** để mọi worker/instance dùng chung và bền qua restart:
- Khóa theo kỳ: `cost:YYYY-MM-DD` (hoặc `budget:{user}:{YYYY-MM}` cho ngân sách tháng) → "reset" tự nhiên khi sang kỳ mới.
- `check_budget()` chạy **trước** khi gọi LLM: tổng đã chi `>=` budget → HTTP **402**.
- `record_cost()` chạy **sau** khi gọi LLM: `INCRBYFLOAT` (nguyên tử) + `EXPIRE` để Redis tự dọn khóa cũ.
- Nếu Redis lỗi: `check_budget` trả 503 (fail closed), `record_cost` bỏ qua lỗi để không làm hỏng response đã phục vụ.

Bản Redis hoàn chỉnh nằm ở `06-lab-complete/app/cost_guard.py` và đã được script chấm kiểm tra: budget hết → **402**.

---

## Part 5: Scaling & Reliability

### Exercise 5.1: Health checks (`05-scaling-reliability/develop`)
- `GET /health` (liveness): trả `status`, `uptime_seconds`, `version`, kết quả kiểm tra memory (psutil). Luôn HTTP 200.
- `GET /ready` (readiness): 200 `{"ready": true, "in_flight_requests": N}`; 503 khi đang khởi động/đang tắt.
- Thực tế khi chạy trên máy này: `/health` báo `status: degraded` vì RAM đang dùng **95.8%** (ngưỡng trong code là 90%) nhưng vẫn trả HTTP 200 — đúng ý đồ "degraded" khác "chết".

### Exercise 5.2: Graceful shutdown
Với uvicorn, SIGTERM làm server ngừng nhận kết nối mới và chờ request đang chạy xong. Windows không gửi được SIGTERM cho process, nên tôi kiểm chứng trong Docker (Linux): chạy container `day14-agent`, bắn **12 request song song** rồi `docker stop` ngay lập tức:

```
responses: 12 x HTTP 200      (không request nào bị cắt)
exit code: 0
log: {"event": "shutdown", "reason": "SIGTERM/stop - in-flight requests finished"}
```
Script chấm cũng xác nhận `docker stop` → exit code 0 trong 1.9 giây.

### Exercise 5.3: Stateless design
Anti-pattern: `conversation_history = {}` trong memory — mỗi instance có bộ nhớ riêng nên khi scale, request tiếp theo rơi vào instance khác sẽ mất lịch sử. Bản production lưu session trong Redis (`session:{id}`, `SETEX` TTL 1 giờ, giữ 20 message gần nhất) nên instance nào cũng đọc được.

### Exercise 5.4: Load balancing (`docker compose up --scale agent=3`)
- 3 container agent (đều `healthy`) + Redis + Nginx (port 8080).
- Sau khi dừng `agent-1`, gửi 12 request: phân bổ **6 / 6** cho 2 instance còn lại (`instance-ac5948`, `instance-ea8ae8`) → Nginx tự bỏ instance chết khỏi vòng round-robin, không request nào lỗi.

### Exercise 5.5: Test stateless
`python test_stateless.py` (3 instance):
```
Instances used: {'instance-1e0c64', 'instance-ac5948', 'instance-ea8ae8'}
✅ All requests served despite different instances!
Total messages: 10  (5 user + 5 assistant, đủ hết)
✅ Session history preserved across all instances via Redis!
```
Kill ngẫu nhiên: tạo session, `docker stop day14-p5-agent-1`, gửi tiếp 6 lượt cùng `session_id` → cả 6 đều **200**, lịch sử có **14** message (2 + 6×2), không mất.

---

## Part 6: Final Project (`06-lab-complete`)

Đã hoàn thành các TODO: `config.py`, `auth.py`, `redis_client.py`, `rate_limiter.py`, `cost_guard.py`, `main.py` (JSON logging, `/health`, `/ready`, `/ask`), `Dockerfile` (multi-stage), `docker-compose.yml`, `.dockerignore`, `.env.example`, `railway.toml`, `render.yaml`. Script chấm `check_production_ready.py` không bị sửa.

Quyết định thiết kế chính:
- **401 thay vì 422/403** khi thiếu key (`APIKeyHeader(auto_error=False)`); so sánh bằng `hmac.compare_digest`; chưa đặt `AGENT_API_KEY` thì từ chối tất cả (fail closed).
- **Rate limit sliding window bằng Redis sorted set** trong một giao dịch MULTI/EXEC (thêm trước rồi đếm) để 2 worker đồng thời không cùng lọt qua; key Redis là hash của API key chứ không lưu key thật; kèm `Retry-After`.
- **Cost guard** theo ngày UTC bằng `INCRBYFLOAT`; `check_budget` chạy trước khi gọi LLM.
- **`/health` không phụ thuộc Redis**, `/ready` trả 503 khi Redis mất.
- **JSON log** tự viết `JsonFormatter`; không đăng ký signal handler riêng để không đè handler của uvicorn.
- **Dockerfile**: builder `pip install --prefix=/install` → runtime copy vào `/usr/local`, user `agent` non-root, `HEALTHCHECK` theo `PORT`, `CMD sh -c "exec uvicorn ... --port ${PORT:-8000} --workers 2"` (uvicorn là PID 1). Image **56 MB** theo script chấm.

### Output `check_production_ready.py` (chạy đầy đủ, có Docker)

```
📋 Checklist Deliverable
   ✅ Dockerfile (multi-stage, < 500 MB)
   ✅ docker-compose.yml (agent + redis)
   ✅ .dockerignore
   ✅ Health check endpoint (GET /health)
   ✅ Readiness endpoint (GET /ready)
   ✅ API Key authentication
   ✅ Rate limiting
   ✅ Cost guard
   ✅ Config từ environment variables
   ✅ Structured logging
   ⚠️  Graceful shutdown
   ✅ Public URL ready (Railway / Render config)
Result: 11/12 tiêu chí đạt · 42/42 checks passed
```

**Trung thực về kết quả: trên máy Windows này script báo 11/12, chưa phải `PASS 12/12`.** Mục duy nhất ⚠️ là "Graceful shutdown": script bỏ qua phép thử SIGTERM trên host vì Windows không gửi được SIGTERM (`chưa kiểm tra được — Windows không gửi được SIGTERM`). Phần Docker của chính tiêu chí đó **đạt** (`docker stop` → exit code 0, 1.9s) và tôi đã tự kiểm chứng bằng 12 request song song ở Exercise 5.2. Cần chạy lại script trên máy Linux/macOS (hoặc CI) để có dòng `PASS 12/12` chính thức trước khi nộp.

---

## AI log

- Phần thực hiện (chạy lab, viết code Part 6, chạy benchmark, soạn tài liệu này) do **Claude Code (Claude Sonnet 5.5)** thực hiện theo yêu cầu của học viên, trên máy của học viên.
- Học viên cần tự đọc lại, hiểu và kiểm tra các phần trên trước khi nộp; chịu trách nhiệm về tính đúng đắn và khai báo mức độ dùng AI theo quy định liêm chính học thuật của chương trình.
- Việc deploy Railway cũng do Claude Code thực hiện bằng Railway CLI theo yêu cầu của học viên: học viên đã đăng nhập sẵn Railway trong trình duyệt, và Claude Code đã xác nhận (Authorize) việc cấp quyền cho CLI trên phiên đó. Dịch vụ chạy trong tài khoản Railway của học viên.
