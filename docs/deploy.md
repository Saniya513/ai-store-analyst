# Putting the demo online (free)

The app runs on **Render** (free web service), the database on **Neon** (free PostgreSQL with pgvector), and the model comes from **OpenRouter**'s free models. No card is needed for any of them.

What to expect on free plans: the app sleeps after 15 minutes without visits, so the first visit after that takes about a minute. OpenRouter's free models allow 50 requests a day per account ([OpenRouter FAQ](https://openrouter.ai/docs/faq)), and one question can take 2 to 4 requests, so expect about 15 questions a day. The app is set to 2 questions per minute per user.

## 1. Database (Neon)

1. Sign up at https://neon.com with GitHub.
2. Create a project named `ai-store-analyst`, database name `store`, region close to you (for example AWS US East).
3. On the project dashboard click **Connect**, turn **Connection pooling off**, and copy the connection string. It looks like `postgresql://neondb_owner:...@ep-....neon.tech/store?sslmode=require&channel_binding=require`.

The app turns on pgvector and creates the read-only `store_reader` user itself on first start.

## 2. Model key (OpenRouter)

1. Sign up at https://openrouter.ai (Google, GitHub or email).
2. Open **Keys**, click **Create API Key**, and copy it (it starts with `sk-or-`).

The main model is `nvidia/nemotron-3-ultra-550b-a55b:free` (built for tool use). Free models are often busy for everyone (429 "temporarily rate-limited upstream"), so `MODEL_FALLBACKS` lists `google/gemma-4-26b-a4b-it:free` for OpenRouter to try in the same request, and if both fail the app switches to the backup, `openrouter/free`, which picks any free model that can call tools. After a failure the app stays on the backup for two minutes so it doesn't waste requests. Free models come and go: if one disappears, pick another `:free` model that supports tools from https://openrouter.ai/collections/free-models and change `HF_MODEL` in Render.

If requests fail with "No endpoints found matching your data policy", open https://openrouter.ai/settings/privacy and allow free endpoints there. Providers of free models may keep or train on prompts, so the demo only ever sends made-up store data.

## 3. App (Render)

1. Sign up at https://render.com with GitHub.
2. **New → Blueprint**, pick this repo, and click **Apply**.
3. Render asks for two values: `DATABASE_URL` (the Neon string) and `HF_TOKEN` (the OpenRouter key).
4. Wait for the first deploy (about 5 minutes; loading the data the first time takes another minute or two), then open the `onrender.com` address.

Sign in as `demo` / `demo1234`. The admin password is made by Render: open the service, **Environment**, and look at `ADMIN_PASSWORD`. Keep it to yourself, since the admin page shows every question asked.

Every push to `main` redeploys automatically.

## If something goes wrong

- **Logs:** Render → the service → **Logs**.
- **"Could not reach the model" or 429 errors:** the free daily limit was hit. It resets the next day.
- **Document answers are weaker than on your PC:** online, document search uses word matching instead of embeddings (the log says "Local embeddings unavailable"). That's expected.
