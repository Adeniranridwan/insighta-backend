# Insighta Labs+ — Backend API

> Stage 3: Secure Access & Multi-Interface Integration

## System Architecture

```
┌─────────────┐     ┌─────────────────────────────────┐     ┌──────────────┐
│  CLI Tool   │────▶│         FastAPI Backend          │────▶│  PostgreSQL  │
└─────────────┘     │                                  │     └──────────────┘
                    │  • GitHub OAuth + PKCE           │
┌─────────────┐     │  • JWT Auth (3min / 5min)        │     ┌──────────────┐
│ Web Portal  │────▶│  • RBAC (admin / analyst)        │────▶│  GitHub API  │
└─────────────┘     │  • Rate limiting (60 req/min)    │     └──────────────┘
                    │  • Request logging               │
                    │  • API versioning (X-API-Version)│
                    └─────────────────────────────────┘
```

## Auth Flow

1. Client calls `GET /auth/github` (with PKCE params)
2. Server generates `code_verifier` + `code_challenge` (SHA-256), stores in memory with a `state` key
3. Client is redirected to GitHub OAuth
4. GitHub redirects back to `GET /auth/github/callback?code=...&state=...`
5. Server verifies `state`, exchanges code + `code_verifier` with GitHub
6. Server fetches GitHub user profile and upserts into the `users` table
7. Server issues a short-lived **access token** (3 min) and **refresh token** (5 min) as JWTs
8. CLI receives tokens in the callback URL params; web portal receives them as HTTP-only cookies

## Token Handling Approach

- **Access tokens** expire in 3 minutes — short window minimises exposure
- **Refresh tokens** expire in 5 minutes and are stored in the `refresh_tokens` table
- On `POST /auth/refresh`, the old refresh token is **immediately revoked** before a new pair is issued (prevents replay attacks)
- Both tokens are signed with HS256 using `JWT_SECRET_KEY`

## Role Enforcement Logic

Roles are set per user in the `users.role` column (`admin` | `analyst`).

Enforcement is centralised in two FastAPI dependencies:

- `get_current_user` — verifies the JWT, loads the user, checks `is_active`. Applied to **all** `/api/*` routes.
- `require_admin` — calls `get_current_user` then checks `role == "admin"`. Applied to `POST /api/profiles` and `DELETE /api/profiles/{id}`.

No role checks are scattered inside route logic.

## Natural Language Parsing

The `/api/profiles/search?q=` endpoint parses free-text queries using regex rules in `app/nlp_parser.py`:

- Gender: `male`, `female`, `women`, `girls`, etc.
- Age group: `child`, `teenager`, `adult`, `senior`, `elderly`
- Age ranges: `above 30`, `under 18`, `older than 25`, `aged 22`
- Country: `from Nigeria`, `in Ghana` → resolved to ISO codes

## Local Setup

```bash
git clone https://github.com/YOUR_USERNAME/insighta-backend
cd insighta-backend

python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # Mac/Linux

pip install -r requirements.txt

cp .env.example .env
# Fill in DATABASE_URL, GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET, JWT_SECRET_KEY

uvicorn app.main:app --reload
```

API docs: http://localhost:8000/docs

## API Reference

All `/api/*` endpoints require:
- Header: `X-API-Version: 1`
- Header: `Authorization: Bearer <access_token>`

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| GET | `/api/profiles` | analyst | List profiles with filters & pagination |
| GET | `/api/profiles/search?q=` | analyst | Natural language search |
| GET | `/api/profiles/{id}` | analyst | Get single profile |
| POST | `/api/profiles` | **admin** | Create profile |
| DELETE | `/api/profiles/{id}` | **admin** | Delete profile |
| GET | `/api/profiles/export?format=csv` | analyst | Export CSV |
| GET | `/auth/github` | public | Start OAuth flow |
| GET | `/auth/github/callback` | public | OAuth callback |
| POST | `/auth/refresh` | public | Refresh tokens |
| POST | `/auth/logout` | public | Revoke tokens |
| GET | `/auth/me` | analyst | Current user info |

## Running Tests

```bash
pip install pytest httpx
pytest tests/ -v
```

## Deployment (Render.com)

1. Push to GitHub
2. Create a new **Web Service** on Render, connect your repo
3. Set environment variables in Render dashboard
4. Set **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
