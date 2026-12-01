<div align="center">

# Proofit

Prove your fit · បញ្ជាក់ភាពសក្តិសមរបស់អ្នក

[Live site](https://proofit-alpha.vercel.app) · [API health](https://proofit-api.onrender.com/api/health) · [Product spec](PROJECT_SPEC.md) · [Report an issue](https://github.com/DyDavid/proofit/issues)

</div>

![Proofit landing page](docs/screenshot.png)

Proofit checks a resume against a job post, one requirement at a time. It reads both, puts them into the same schema, and marks each requirement as proven, partial or missing. Every verdict quotes the resume line it is based on.

It is built for fresh graduates in Cambodia, so coursework, class projects and part-time work count as evidence. The rewrite step can suggest better wording for a resume line, but a validator rejects any rewrite that claims something the resume does not support.

Proofit is our Final Year Project at the American University of Phnom Penh (AUPP), 2026.

## Contents

- [What it does](#what-it-does)
- [How an analysis runs](#how-an-analysis-runs)
- [Tech stack](#tech-stack)
- [Repository layout](#repository-layout)
- [Running it locally](#running-it-locally)
- [Configuration](#configuration)
- [API](#api)
- [Plans](#plans)
- [Tests and CI](#tests-and-ci)
- [Deployment](#deployment)
- [Security and privacy](#security-and-privacy)
- [Further reading](#further-reading)
- [Contributing](#contributing)
- [License](#license)

## What it does

| Verdict | Meaning |
|---|---|
| Proven | The resume has clear evidence for the requirement |
| Partial | There is some evidence, but it is weak or incomplete |
| Missing | Nothing in the resume supports it |

| Feature | Details |
|---|---|
| Resume upload | PDF or DOCX, up to 5 MB |
| Job input | Paste the text or give a URL. The same job post is only stored once (content-hash dedupe). |
| Matching | Gemini decides each verdict, helped by embedding similarity |
| Baseline | A TF-IDF keyword matcher runs next to the LLM so the two can be compared |
| Rewrites | Finds strengths the resume undersells and suggests rewrites, which a validator checks for inflated claims |
| Country rules | Resume conventions for each destination country |
| Accounts | Supabase Auth. Guests get one free analysis every 24 hours, behind Cloudflare Turnstile. |
| Plans | Free, Job Hunt Pass and Campus, paid through Stripe Checkout (sandbox) or an offline mock |
| Retention | Analysis history, saved resumes and jobs are deleted after 30 days |

## How an analysis runs

```mermaid
flowchart LR
    A[Resume<br/>PDF / DOCX] --> C[Ingest]
    B[Job post<br/>text / URL] --> C
    C --> D[Normalize<br/>shared schema]
    D --> E[Match<br/>Gemini + embeddings]
    D --> F[Baseline<br/>TF-IDF]
    E --> G[Verdicts<br/>proven · partial · missing]
    F --> G
    G --> H[Rewrite<br/>validated suggestions]
```

| Stage | Module | Job |
|---|---|---|
| Ingest | `engine/ingest/` | Pull text out of PDFs, DOCX files and job URLs |
| Normalize | `engine/normalize/` | Convert the resume and the job post into one Pydantic schema |
| Match | `engine/match/` | Give each requirement a verdict and cite the evidence |
| Rewrite | `engine/rewrite/` | Suggest rewrites and reject any that overclaim |
| Country | `engine/country/` | Apply the destination country's resume conventions |

Analyses run as background tasks. The frontend polls the API and shows each stage as it finishes.

## Tech stack

| Layer | Used |
|---|---|
| Frontend | Next.js 15 (App Router), React 19, TypeScript (strict), Tailwind CSS 4 |
| API | FastAPI, pydantic-settings, `BackgroundTasks` for analyses |
| Engine | Importable Python package (`engine/`), Pydantic v2 schema |
| LLM | Google Gemini via `google-genai`, `gemini-embedding-001` embeddings (768-d) |
| Baseline | Our own TF-IDF cosine keyword matcher |
| Parsing | `pdfminer.six` (PDF), `python-docx` (DOCX), `httpx` (URLs) |
| Database | Supabase (PostgreSQL + pgvector), falling back to in-memory storage when not configured |
| Auth | Supabase Auth, Cloudflare Turnstile |
| Payments | Stripe Checkout in sandbox mode, or a mock provider |
| Hosting | Vercel (web), Render in Singapore (API, Docker) |
| CI | GitHub Actions |

## Repository layout

```text
proofit/
├── web/          # Next.js frontend: landing, analyze, results, dashboard, pricing, billing
├── api/          # FastAPI service: routes, auth, billing, quotas, error envelope, storage
├── engine/       # Analysis engine: ingest → normalize → match → rewrite, plus country rules
├── data/         # Golden fixtures, sample job posts, anonymized resumes, SQL migrations
├── deploy/       # Docker Compose, Render blueprint, runbook, pgvector schema
├── scripts/      # Dev launchers, type generation, seeding, smoke tests
├── tests/        # pytest suite (API, engine, rewrite validator, fixtures)
├── eval/         # Evaluation harness: pair runner, Cohen's kappa analysis
└── docs/         # Error contract, progress log, phase plans
```

## Running it locally

You need Python 3.12+ and Node 20+. Docker is optional.

```bash
git clone https://github.com/DyDavid/proofit.git
cd proofit

python -m venv .venv
.venv/bin/pip install -e ".[api,parse,dev]"     # Windows: .venv\Scripts\pip ...
cd web && npm install && cd ..

cp .env.example .env
```

The default `.env` runs in mock mode, which returns saved fixtures instead of calling Gemini, so you can try the app without any API keys.

Start both servers:

| OS | Command | Frontend | API |
|---|---|---|---|
| macOS / Linux | `./scripts/dev.sh` | http://localhost:3000 | http://localhost:8000 |
| Windows | `dev.cmd` | http://localhost:3001 | http://localhost:8000 |

`web/next.config.ts` forwards `/api/*` to the API, so the browser only ever talks to its own origin and you don't need to set up CORS.

To run just the API in Docker (mock mode, no keys):

```bash
docker compose -f deploy/docker-compose.yml up --build
```

## Configuration

[`.env.example`](.env.example) documents every variable. The ones you are most likely to change:

| Variable | Purpose |
|---|---|
| `ENGINE_MODE` | `mock` (default) returns fixtures; `live` calls Gemini |
| `MOCK_DELAY_SECONDS` | Delay before a mock analysis finishes, so the loading states are visible |
| `MAX_UPLOAD_BYTES` | Resume size limit (default 5 MB) |
| `APP_VERSION` | Returned by `/api/health` and stored with every match |
| `GEMINI_API_KEY` | Needed in `live` mode, and for rewrites in either mode |
| `GEMINI_MODEL` | Default model (`gemini-4-hydrogen`) |
| `GEMINI_REWRITE_MODEL` | Optional separate model for rewrites |
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | Database connection, server side only |
| `SUPABASE_JWT_SECRET` | Legacy HS256 secret; leave empty when using JWKS |
| `GUEST_IP_SALT` | Salt for hashing guest IP addresses |
| `TURNSTILE_SECRET_KEY` | Server-side Turnstile check |
| `BILLING_PROVIDER` | `mock` or `stripe_sandbox` |
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | Stripe test-mode keys |
| `SITE_URL` | Base URL for checkout redirects |
| `NEXT_PUBLIC_API_URL` | Where Next.js forwards `/api/*` |
| `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Browser auth |
| `NEXT_PUBLIC_TURNSTILE_SITE_KEY` | Turnstile widget key |
| `NEXT_PUBLIC_SITE_URL` | Canonical URL for SEO metadata |

Anything prefixed `NEXT_PUBLIC_` ends up in the browser bundle, where anyone can read it. Never use that prefix for a secret.

## API

Every route starts with `/api`.

| Method | Path | What it does |
|---|---|---|
| `GET` | `/health` | Liveness, engine mode and version |
| `GET` | `/auth/me` | The signed-in user's profile |
| `POST` | `/resumes` | Upload a PDF or DOCX, returns `resume_id` |
| `POST` | `/jobs` | Submit `{text}` or `{url}`, returns `job_id` and whether it was cached |
| `POST` | `/jobs/fetch-url` | Fetch a job URL and return its text for preview |
| `POST` | `/analyses` | Start an analysis (202), returns `analysis_id` |
| `GET` | `/analyses/{id}` | Status, current stage, match and baseline results |
| `GET` | `/analyses?resume_id=` | Past analyses for one resume |
| `POST` | `/analyses/{id}/retry` | Run again with the same inputs |
| `POST` | `/analyses/{id}/rewrites` | Hidden strengths and validated rewrites |
| `GET` | `/countries` | Supported destination countries |
| `GET` | `/countries/{destination}` | Resume conventions for one country |
| `GET` | `/billing/plans` | Plans and their limits |
| `GET` | `/billing/subscription` | The user's plan and usage |
| `POST` | `/billing/checkout` | Start a checkout session |
| `GET` | `/billing/checkout/{session_id}` | Checkout status |
| `POST` | `/billing/checkout/{session_id}/simulate` | Fake a payment (mock provider only) |
| `POST` | `/billing/webhooks/stripe` | Stripe webhook |

Errors all use the same shape. The codes are listed in [`docs/errors.md`](docs/errors.md).

```json
{
  "error": {
    "code": "RESUME_TOO_LARGE",
    "message": "Human-readable explanation",
    "error_id": "unique-id-for-support"
  }
}
```

## Plans

| Plan | Price | Analyses |
|---|---|---|
| Guest | Free | 1 per 24 hours |
| Free | $0 | 3 per 30 days |
| Job Hunt Pass | $5, one-time | 50 per 30-day pass |
| Campus | Custom, billed yearly | Unlimited |

The limits are defined in [`api/billing/plans.py`](api/billing/plans.py). Stripe runs in sandbox mode only, so no real payments are taken.

## Tests and CI

```bash
pytest                        # Python tests (forced into mock mode)
ruff check .                  # Python lint
cd web && npx tsc --noEmit    # TypeScript type check
bash scripts/gen-types.sh     # Regenerate web/lib/types.ts from the engine schema
```

[`ci.yml`](.github/workflows/ci.yml) runs ruff and pytest, checks that the Docker image's dependencies import, type-checks and builds the web app, and fails if `web/lib/types.ts` no longer matches the schema.

The [`eval/`](eval/) harness compares the engine's verdicts with human reviewers and reports agreement as Cohen's kappa.

## Deployment

| Part | Where | Config |
|---|---|---|
| Frontend | Vercel | Deploys from `main` |
| API | Render, Docker, Singapore | [`deploy/render.yaml`](deploy/render.yaml) |
| Database | Supabase | [`data/supabase_schema.sql`](data/supabase_schema.sql) and [`data/migrations/`](data/migrations/) |
| Keep-alive | GitHub Actions | [`keepalive.yml`](.github/workflows/keepalive.yml) pings `/api/health` so the free Render instance stays awake |

The full setup is in [`deploy/runbook.md`](deploy/runbook.md).

## Security and privacy

The Gemini, Supabase service and Stripe keys are only read by the API process and never reach the browser. Guest analyses go through a Turnstile check, and guest IPs are stored as salted hashes. The upload size limit is enforced on the server as well as in the browser. Analysis history, saved resumes and jobs are deleted after 30 days.

If you find a security problem, please email the maintainers instead of opening a public issue.

## Further reading

| Document | Covers |
|---|---|
| [`PROJECT_SPEC.md`](PROJECT_SPEC.md) | Product and technical spec |
| [`engine/README.md`](engine/README.md) | Engine contract |
| [`docs/errors.md`](docs/errors.md) | API error codes |
| [`deploy/runbook.md`](deploy/runbook.md) | Deployment steps |
| [`BRAND.md`](BRAND.md) | Naming, colour and voice |
| [`scripts/README.md`](scripts/README.md) | Developer scripts |

## Contributing

Branch from `main`, and run `pytest`, `ruff check .` and `npx tsc --noEmit` before opening a pull request. If you change `engine/normalize/schema.py`, run `bash scripts/gen-types.sh` too, or CI will fail.

## License

MIT.
