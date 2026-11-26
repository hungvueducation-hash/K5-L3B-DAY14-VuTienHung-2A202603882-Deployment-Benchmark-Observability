# Deployment Information

## Public URL
https://agent-production-2911139e.up.railway.app

## Platform
Railway. Project `day14-ai-agent`, môi trường `production`, gồm 2 service: `agent` (build bằng `06-lab-complete/Dockerfile`, cấu hình `06-lab-complete/railway.toml`) và `Redis` (database của Railway, có volume).

Deploy bằng Railway CLI từ thư mục `06-lab-complete`:
```bash
railway init --name day14-ai-agent
railway add --database redis
railway add --service agent
railway variables --service agent --set AGENT_API_KEY=<key> --set ENVIRONMENT=production \
  --set RATE_LIMIT_PER_MINUTE=10 --set DAILY_BUDGET_USD=1.0 --set 'REDIS_URL=${{Redis.REDIS_URL}}'
railway up --service agent --detach
railway domain --service agent
```

## Test Commands

### Health Check
```bash
curl https://agent-production-2911139e.up.railway.app/health
# {"status":"ok","uptime_seconds":...,"environment":"production"}   → 200
```

### Readiness (Redis đã kết nối)
```bash
curl https://agent-production-2911139e.up.railway.app/ready
# {"ready":true}   → 200
```

### Không có API key → 401
```bash
curl -X POST https://agent-production-2911139e.up.railway.app/ask \
  -H "Content-Type: application/json" -d '{"question": "What is deployment?"}'
# {"detail":"Invalid or missing API key. Send header: X-API-Key: <key>"}   → 401
```

### Có API key → 200
```bash
curl -X POST https://agent-production-2911139e.up.railway.app/ask \
  -H "X-API-Key: YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{"question": "What is deployment?"}'
# {"question":"What is deployment?","answer":"Deployment là quá trình đưa code từ máy bạn lên server để người khác dùng được."}   → 200
```

### Rate limiting (10 request / phút / API key)
Gọi liên tiếp 15 lần trong 1 phút: 9 lần đầu `200` (lệnh test trước đó đã tính 1 lần) rồi `429` cho các lần còn lại.

### Script chấm với URL công khai
```
python check_production_ready.py --static-only --public-url https://agent-production-2911139e.up.railway.app
✅ Public URL: GET https://agent-production-2911139e.up.railway.app/health → 200
```

## Environment Variables Set
- `AGENT_API_KEY` (secret, sinh ngẫu nhiên bằng `secrets.token_urlsafe(32)`; **không** ghi giá trị vào repo)
- `ENVIRONMENT=production`
- `RATE_LIMIT_PER_MINUTE=10`
- `DAILY_BUDGET_USD=1.0`
- `REDIS_URL` (tham chiếu biến của service Redis: `${{Redis.REDIS_URL}}`)
- `PORT` do Railway tự cấp (Dockerfile đọc `${PORT:-8000}`)

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png): project có `agent` và `Redis` đều Online
- [Service running](screenshots/running.png): deployment `ACTIVE`, "Deployment successful", domain công khai
- [Test results](screenshots/test.png): output thực tế của các lệnh curl ở trên (key đã ẩn). Ảnh này được dựng từ output thật của lệnh `curl` đã chạy lúc 2026-11-26 16:29 (UTC+7), không phải ảnh chụp cửa sổ terminal.

## Lưu ý
Railway hiển thị gói dùng thử "30 days or $5.00 left" cho tài khoản này, nên dịch vụ có thể bị dừng khi hết thời hạn hoặc hết credit. Nếu URL không còn hoạt động khi chấm, cần nâng gói hoặc deploy lại.
