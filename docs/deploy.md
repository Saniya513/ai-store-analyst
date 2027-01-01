# Putting the demo online (free)

The app runs on **Render** (free web service), the database on **Neon** (free PostgreSQL with pgvector), and the model is **Google Gemini** through its free API. No card is needed for any of them.

What to expect on free plans: the app sleeps after 15 minutes without visits, so the first visit after that takes about a minute. Gemini's free tier allows a limited number of requests per minute and per day, so the app is set to 5 questions per minute per user.

## 1. Database (Neon)

1. Sign up at https://neon.com with GitHub.
2. Create a project named `ai-store-analyst`, database name `store`, region close to you (for example AWS US East).
3. On the project dashboard click **Connect**, turn **Connection pooling off**, and copy the connection string. It looks like `postgresql://neondb_owner:...@ep-....neon.tech/store?sslmode=require&channel_binding=require`.

The app turns on pgvector and creates the read-only `store_reader` user itself on first start.

## 2. Model key (Gemini)

1. Go to https://aistudio.google.com and sign in with a Google account.
2. Click **Get API key → Create API key** and copy it.

If Google has renamed the models, check the model list in AI Studio and change `HF_MODEL` and `HF_BACKUP_MODEL` in Render.

## 3. App (Render)

1. Sign up at https://render.com with GitHub.
2. **New → Blueprint**, pick this repo, and click **Apply**.
3. Render asks for two values: `DATABASE_URL` (the Neon string) and `HF_TOKEN` (the Gemini key).
4. Wait for the first deploy (about 5 minutes; loading the data the first time takes another minute or two), then open the `onrender.com` address.

Sign in as `demo` / `demo1234`. The admin password is made by Render: open the service, **Environment**, and look at `ADMIN_PASSWORD`. Keep it to yourself, since the admin page shows every question asked.

Every push to `main` redeploys automatically.

## If something goes wrong

- **Logs:** Render → the service → **Logs**.
- **"Could not reach the model" or 429 errors:** the free Gemini limit was hit. Wait a minute, or check the key in AI Studio.
- **Document answers are weaker than on your PC:** the log line "Local embeddings unavailable" means document search fell back to word matching. It still works.
