# Deployment Information

> **CHƯA DEPLOY.** File này là bản nháp: chưa có URL public, chưa có screenshot. Các mục `<...>` phải điền sau khi deploy thật. Không điền URL giả.

## Public URL
`<điền URL Railway/Render sau khi deploy>`

## Platform
Railway (cấu hình sẵn: `06-lab-complete/railway.toml`) hoặc Render (`06-lab-complete/render.yaml`).

## Cách deploy (Railway)
```bash
cd 06-lab-complete
npm i -g @railway/cli
railway login
railway init
railway variables set AGENT_API_KEY=<chuỗi-ngẫu-nhiên>
railway variables set ENVIRONMENT=production
# REDIS_URL: thêm plugin Redis trên dashboard Railway rồi tham chiếu biến của plugin
railway up
railway domain
```

## Test Commands (thay `<URL>` và `<KEY>`)

```bash
# 1. Health — 200
curl <URL>/health

# 2. Ready — 200 (503 nếu Redis chưa kết nối)
curl <URL>/ready

# 3. Không có key — 401
curl -X POST <URL>/ask -H "Content-Type: application/json" -d '{"question":"Hello"}'

# 4. Có key — 200
curl -X POST <URL>/ask -H "X-API-Key: <KEY>" -H "Content-Type: application/json" \
  -d '{"question":"Hello"}'
```

Kiểm tra bằng script chấm sau khi deploy:
```bash
python check_production_ready.py --public-url <URL>
```

## Environment Variables Set
- `PORT` (platform tự cấp)
- `ENVIRONMENT`
- `AGENT_API_KEY` (secret — không ghi giá trị vào repo)
- `REDIS_URL`
- `RATE_LIMIT_PER_MINUTE`
- `DAILY_BUDGET_USD`

## Screenshots (chưa có)
- `screenshots/dashboard.png`
- `screenshots/running.png`
- `screenshots/test.png`
