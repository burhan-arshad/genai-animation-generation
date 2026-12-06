# From a personal tool to a service for other people

This is a plan, not code. The system today is built for ONE person on ONE Windows machine (one SQLite file, one `.env`, one YouTube login,
Chrome and Kokoro on the same PC). A service for other people changes almost every one of those. Do the phases in order: each one is useful on its own.

## Phase 0: be sure the product works (now, 2-4 weeks, no new code needed)
- Run your own channel with the length test and the retention report until you know what makes a video hold viewers (see Analytics > Where viewers leave).
- A service sells a RESULT (channels that grow), not a tool. Without a proven result for your own channel there is nothing to sell.
- Decide who the customer is: a creator who wants videos made for his channel (done-for-you), or a creator who runs the tool himself (self-serve). Done-for-you needs
  almost no new software (you run the tool for each client, one project folder and one `brand.json` per client); start there.

## Phase 1: done-for-you for 3-5 clients (no multi-user software)
- One folder (or one copy of the project) per client with its own `brand.json`, `.env`, YouTube login (`token.json`) and niche pack. `python -m shorts_agent.backup` per client.
- Each client authorises his own channel (Google OAuth, YouTube upload permission). You never hold his password.
- Price per month for N videos; track your real cost per video (LLM tokens, voice, render minutes). The usage database already counts calls.
- What to write down for every client: niche, audience, language (English, Urdu or Hindi), upload times, what he may not say (a block list), who approves videos.

## Phase 2: one server, many clients (self-serve foundation)
What has to change, and why:

| Today | Needed | Why |
|---|---|---|
| `jobs.db`, `usage.db` (SQLite files) | PostgreSQL, a `tenant_id` on every table | many clients write at once; one client must never see another's data |
| `brand.json`, `autopilot.json`, `.env` on disk | settings per tenant in the database; secrets in an encrypted store | many brands; API keys must not sit in plain files |
| one `token.json` | one OAuth token per tenant, encrypted, refreshed by the server | each client has his own channel |
| `projects/<slug>/` on the local disk | object storage (S3 or Cloudflare R2) for finished files; local disk only while rendering | the disk of one machine does not scale |
| the assistant loop inside the dashboard process | a queue (Redis + RQ or Celery) and worker processes | a render takes minutes and must not block the web server; workers can run on many machines |
| Chrome render on the same PC | render workers in Docker (Playwright image) | the same result on every machine |
| the Kokoro voice on the PC | Gemini or a paid voice API; Kokoro only on workers with enough CPU | quality and speed |
| one dashboard password | accounts (e-mail login), roles (owner, client, reviewer) | clients log in; a reviewer approves videos before upload |

Order of work: (1) a `tenant` table and a `tenant_id` column, (2) move settings into the database, (3) the queue and workers, (4) object storage, (5) accounts and a web dashboard for clients.

## Phase 3: running it as a business
- Limits per plan (videos per month, channels, languages); the queue enforces them. Fair-use limits on the free LLM tiers do NOT carry over: free tiers are for personal use.
  Every provider (Gemini, Groq, OpenRouter, Cloudflare) has its own terms. Read them for commercial use before you sell anything, and budget for paid API usage.
- Voices: ElevenLabs' free plan is not licensed for commercial use. Gemini TTS, Google Cloud TTS and a paid ElevenLabs plan are options; check each licence.
- YouTube: the Data API has a daily quota per Google Cloud project (uploads cost a lot of it). Many channels in one project need a quota extension request to Google, and your
  app needs the OAuth verification of Google (privacy policy, a demo video). Plan weeks for this: it is the longest wait of the whole project.
- Content safety: a client can make videos about anything. Keep the block lists, the fact-check and a human approval step. You are responsible for what is published through your tool.
  YouTube's policy on "inauthentic content" and on synthetic media (the disclosure setting) applies to every client channel.
- Money: Stripe for subscriptions; invoices; a refund rule. Keep client data per tenant and delete it when he leaves (privacy law).
- Operations: monitoring and an alert when a queue is stuck, logs per tenant, daily backups of the database (`python -m shorts_agent.backup` is the single-machine version),
  a status page, and a person (you) who answers a client within a day.

## Risks to look at first
1. Terms of the AI and voice providers for commercial use (can stop the business).
2. YouTube API quota and OAuth verification (can delay it by weeks).
3. Videos that are repetitive or low effort can be demonetised by YouTube. Quality per channel (own niche, own cast, own voice) matters more than volume.
4. One bug that publishes a wrong or harmful video under a client's name. Keep the approval step on by default.

## What this repository already gives you
Backups (`backup.py`), a disk guard and a stage watchdog (`health.py`), per-model usage and limits (`llm.py`), an API-key page, a language option, tests in CI,
retention analytics, and a visual regression check of the film engine. These are the parts a service needs first.
