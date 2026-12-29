# Running AI Store Analyst on Windows (step by step)

This guide assumes Docker Desktop is installed and running. If the whale icon in the taskbar says "Docker Desktop is running", you're ready.

All commands are typed in **PowerShell**. To open it, press the Windows key, type `PowerShell`, and press Enter.

## 1. Get the code

Check whether Git is installed:

```powershell
git --version
```

If it prints a version number, run:

```powershell
cd $HOME\Documents
git clone https://github.com/Saniya513/ai-store-analyst.git
cd ai-store-analyst
```

If it says `git` is not recognized, either install Git with `winget install Git.Git` and open a new PowerShell window, or go to the repo on GitHub, click **Code → Download ZIP**, extract the ZIP into `Documents`, and `cd` into the extracted folder.

## 2. Make your settings file

```powershell
Copy-Item .env.example .env
notepad .env
```

Notepad opens the file. Change these lines, then save and close it:

```
HF_TOKEN=hf_...your token...
JWT_SECRET=any-long-random-text-you-make-up
DEMO_PASSWORD=pick-a-password
ADMIN_PASSWORD=pick-another-password
```

- **HF_TOKEN** is your Hugging Face token. Paste it straight into this file.
- Your token is like a password. **Never paste it into a chat, an email, a screenshot or GitHub.** The `.env` file is in `.gitignore`, so Git won't upload it.
- If a token is ever exposed, delete it on Hugging Face (Settings → Access Tokens) and make a new one.

## 3. Start the app

```powershell
docker compose up --build
```

The first time, this takes a few minutes while Docker downloads Python and PostgreSQL. It's ready when you see a line like `Uvicorn running on http://0.0.0.0:8000`. Leave this window open, because closing it stops the app.

## 4. Ask a question

1. Open http://localhost:8000 in your browser.
2. Sign in as `demo`, with the `DEMO_PASSWORD` you set.
3. Click an example question, such as **Daily orders in November 2026**.

You should get an answer, a chart, and a **Show SQL** button. To see the question log, sign out and sign in as `admin`, then click **Question log**.

If you see "The AI model couldn't be reached", read the message. It usually means the token is wrong or your account has no credits (see step 6).

## 5. Run the accuracy test

Open a **second** PowerShell window, go to the same folder, and start with 5 questions:

```powershell
cd $HOME\Documents\ai-store-analyst
docker compose exec app python -m evals.run --limit 5
```

If that works, run all 60 questions. This takes a few minutes:

```powershell
docker compose exec app python -m evals.run
```

The last lines show your score, for example `47 / 60 correct (78.3%)`. A full report is saved in the `evals\reports` folder on your computer. It lists every question and, for misses, what went wrong.

## 6. Hugging Face credits

Since October 2026, free Hugging Face accounts get **no monthly credits** for Inference Providers, which is the service this app uses to run the AI model. Your options:

- **Buy a small amount of prepaid credit** on Hugging Face (Settings → Billing). Each question makes 2 to 4 model calls. Run the 5-question test first, then check **Settings → Billing → Usage** to see what it cost before you run all 60.
- **Upgrade to PRO** ($9 a month, includes $2 of credits each month).
- **Use a free model on your own computer with Ollama** (see below). It's slower, and a small model scores lower on the test.

### Free option: Ollama

1. Install Ollama from https://ollama.com, then run `ollama pull qwen2.5:7b` in PowerShell. It downloads about 5 GB.
2. In `.env`, set:
   ```
   HF_MODEL=qwen2.5:7b
   HF_BACKUP_MODEL=
   MODEL_BASE_URL=http://host.docker.internal:11434/v1
   ```
3. Restart the app: press `Ctrl+C` in the first window, then run `docker compose up` again.

With Ollama, document search uses simple offline word matching instead of the Hugging Face embedding model.

## Stopping and starting again

- Stop the app: press `Ctrl+C` in the window where it's running.
- Start it again: `docker compose up`. You only need `--build` after the code changes.
- Start over with fresh data: `docker compose down -v`, then `docker compose up --build`.
