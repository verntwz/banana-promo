# Share the demo from your Windows PC (local model, free)

The app, the data and the language model all run on your PC. Tailscale Funnel gives the app a
fixed public `https://` link. Nobody needs an account, and there is no API cost.

```
Interviewer's browser ──https──▶ Tailscale Funnel ──▶ your PC: app (port 8501) ──▶ local model server
```

## What you need (one time)

1. **A local model server** that speaks the OpenAI API (LM Studio or similar), with
   **Qwen2.5 7B Instruct, Q4_K_M** loaded on the GPU.
   - Set the model's **context length to 8192** when you load it. The default 4096 is too small for some Copilot prompts.
   - Start the server. Note its address, for example `http://localhost:1235/v1`.
2. **Tailscale** with **Funnel enabled** (`tailscale funnel 8501` prints a `https://...ts.net` address).
3. **Git**: https://git-scm.com/download/win. The setup script installs **uv** for you.

## Set up (one time, about 10 minutes)

Open **PowerShell** and run:

```powershell
cd $HOME
git clone -b claude/optimistic-newton-9xl629 https://github.com/verntwz/banana-promo.git
cd banana-promo
powershell -ExecutionPolicy Bypass -File scripts\setup-windows.ps1
```

Then open `.env` (for example `notepad .env`) and:
- set `DEMO_PASSWORD=` to a password you will send with the link;
- check `OPENAI_BASE_URL` matches your model server's address.

## Before each interview

1. Open your model app, load the model, and start the server.
2. Start the demo:
   ```powershell
   cd $HOME\banana-promo
   powershell -ExecutionPolicy Bypass -File scripts\start-demo.ps1
   ```
   It prints the link to send. Keep the window open.
3. In a second PowerShell window, check that everything answers:
   ```powershell
   cd $HOME\banana-promo
   powershell -ExecutionPolicy Bypass -File scripts\check-demo.ps1
   ```
4. Open the link yourself once, enter the password, and click one suggested Copilot question.
5. Send the interviewer the link and the password.

Keep the PC awake (Windows Settings → System → Power → Sleep: Never) while the demo is shared.
Press **Ctrl+C** in the start window to stop sharing.

## Demo settings (in `.env`)

| Setting | Default | What it does |
| --- | --- | --- |
| `DEMO_PASSWORD` | empty | Password page before the app. Empty means anyone with the link can use it. |
| `DEMO_MAX_QUESTIONS` | 25 | Copilot questions per visitor that use the model. After that, answers use simple rules. |
| `DEMO_DAILY_LIMIT` | 300 | Copilot questions per day for all visitors together. |
| `LLM_MAX_CONTEXT_CHARS` | 12000 | Caps prompt size for small context windows. |

## If something goes wrong

| Problem | Fix |
| --- | --- |
| "Cannot reach the model server" | Load the model and start the server in your model app. Check `OPENAI_BASE_URL` in `.env`. |
| Answers are very slow | Check the model runs on the GPU. Close games, browsers with many tabs, and video apps to free GPU memory. |
| Copilot answers say "fallback" | The model returned something unusable, so the app used a ready-made query. The answer is still correct, just less flexible. |
| The link shows an error page | The start window was closed, or the PC went to sleep. Run `start-demo.ps1` again. |
| Scripts are blocked | Run them with `powershell -ExecutionPolicy Bypass -File ...` as shown above. |
