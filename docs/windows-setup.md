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

## 2. Choose where the AI model runs

**Option A, free: Ollama on your own computer.** It needs about 8 GB of RAM and 5 GB of disk space.

1. Install Ollama from https://ollama.com/download (choose Windows). It runs in the background, and its llama icon appears near the clock.
2. Give the model room for the app's instructions. In PowerShell, run:
   ```powershell
   setx OLLAMA_CONTEXT_LENGTH 8192
   ```
   Then quit Ollama (right-click the llama icon → Quit) and start it again from the Start menu.
3. Download the model (about 5 GB) and check that it answers:
   ```powershell
   ollama pull qwen2.5:7b
   ollama pull all-minilm
   ollama run qwen2.5:7b "Say hello"
   ```
   `all-minilm` is a small model (about 50 MB) that the app uses to search the store's policy documents by meaning.
   If your computer has less than 8 GB of RAM, use `qwen2.5:3b` instead, everywhere this guide says `qwen2.5:7b`. It's faster but less accurate.

**Option B: Hugging Face.** Make a token with the "Inference" permissions. Free accounts no longer include monthly credits, so you'll need prepaid credit or PRO (see step 6).

## 3. Make your settings file

```powershell
Copy-Item .env.example .env
notepad .env
```

Notepad opens the file. Find each line below and **change it in place**. Don't add a second copy of a line. Then save and close.

For **Option A (Ollama)**:

```
JWT_SECRET=any-long-random-text-you-make-up
DEMO_PASSWORD=pick-a-password
ADMIN_PASSWORD=pick-another-password
HF_TOKEN=
HF_MODEL=qwen2.5:7b
HF_BACKUP_MODEL=
MODEL_BASE_URL=http://host.docker.internal:11434/v1
MODEL_TIMEOUT=300
```

For **Option B (Hugging Face)**, set `JWT_SECRET` and the two passwords as above, and paste your token after `HF_TOKEN=`. Leave the other lines as they are.

- Your token is like a password. **Never paste it into a chat, an email, a screenshot or GitHub.** The `.env` file is in `.gitignore`, so Git won't upload it.
- If a token is ever exposed, delete it on Hugging Face (Settings → Access Tokens) and make a new one.

## 4. Start the app

```powershell
docker compose up --build
```

The first time, this takes a few minutes while Docker downloads Python and PostgreSQL. It's ready when you see a line like `Uvicorn running on http://0.0.0.0:8000`. Leave this window open, because closing it stops the app.

## 5. Ask a question

1. Open http://localhost:8000 in your browser.
2. Sign in as `demo`, with the `DEMO_PASSWORD` you set.
3. Click an example question, such as **Daily orders in November 2026**.

You should get an answer, a chart, and a **Show SQL** button. To see the question log, sign out and sign in as `admin`, then click **Question log**.

With Ollama, the first answer can take a minute while the model loads, and later answers take about 10 to 60 seconds, depending on your computer.

If you see "The AI model couldn't be reached", read the message and check "If something goes wrong" below.

## 6. Run the accuracy test

Open a **second** PowerShell window, go to the same folder, and start with 5 questions:

```powershell
cd $HOME\Documents\ai-store-analyst
docker compose exec app python -m evals.run --limit 5
```

If that works, run all 60 questions. With Hugging Face this takes a few minutes. With Ollama it can take 30 to 60 minutes, so leave it running:

```powershell
docker compose exec app python -m evals.run
```

The last lines show your score, for example `47 / 60 correct (78.3%)`. A full report is saved in the `evals\reports` folder on your computer. It lists every question and, for misses, what went wrong.

## About Hugging Face credits (Option B only)

Since October 2026, free Hugging Face accounts get **no monthly credits** for Inference Providers, which is the service the app uses for Option B. You'd need to buy a small prepaid credit (Settings → Billing) or upgrade to PRO ($9 a month, includes $2 of credits). Each question makes 2 to 4 model calls. Run the 5-question test first, then check Settings → Billing → Usage before you run all 60.

With Option A (Ollama), nothing is paid. Document search uses `all-minilm` through Ollama. If that model isn't downloaded, the app falls back to simple word matching, which works less well.

## If something goes wrong

- **"The AI model couldn't be reached" with Ollama:** check that the llama icon is near the clock, and that `ollama run qwen2.5:7b "hi"` works in PowerShell. Also check that `MODEL_BASE_URL` in `.env` is exactly `http://host.docker.internal:11434/v1`. If it still fails, run `setx OLLAMA_HOST 0.0.0.0`, restart Ollama, and then restart the app.
- **It times out:** raise `MODEL_TIMEOUT` in `.env` (for example to 600), then restart the app.
- **Answers ignore the tools or make no sense:** the model may not have enough room. Check that you ran the `setx OLLAMA_CONTEXT_LENGTH 8192` step and restarted Ollama.
- **"port is already allocated":** another program is using port 5432 or 8000. Stop it, or restart Docker Desktop.
- **After changing `.env`:** press `Ctrl+C` in the app window, then run `docker compose up` again.

## Stopping and starting again

- Stop the app: press `Ctrl+C` in the window where it's running.
- Start it again: `docker compose up`. You only need `--build` after the code changes.
- Start over with fresh data: `docker compose down -v`, then `docker compose up --build`.
