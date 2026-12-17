# JARVIS Stage 1: setup on an Android phone

Use Chrome. No laptop or Termux needed. If a page looks cramped or a button is missing: Chrome menu (three dots) > Desktop site.
Website menus change from time to time; if a label differs, pick the closest one.

Keep a private note open for the keys. NEVER put keys in GitHub, in screenshots or in a chat.

## 1. Get the keys

**A. AI brain (Claude, from Anthropic)**
1. Open https://console.anthropic.com and sign in.
2. Billing: add a little credit. A key without credit gets "no credit" errors.
3. Settings > API keys > Create key. Copy it at once (it is shown only once). It starts with sk-ant-. This is ANTHROPIC_API_KEY.
JARVIS asks for the model claude-opus-5-5. If your account cannot use it, JARVIS switches to claude-sonnet-5-5 by itself.
Settings > Test AI then tells you which model answered. Opus costs more per reply; to save money, add ANTHROPIC_MODEL = claude-sonnet-5-5 in Render.
Optional older alternative: a free Gemini key (GEMINI_API_KEY) works only while ANTHROPIC_API_KEY is empty.

**B. Market data (Twelve Data)**
1. Open https://twelvedata.com and sign up (free Basic plan).
2. Open "API Keys" and copy it. This is TWELVEDATA_API_KEY.

**C. Female voice (ElevenLabs)**
1. Open https://elevenlabs.io and sign up.
2. Make sure your chosen female voice appears under "My Voices" in the same account as your API key.
   IMPORTANT: on the free plan, "Voice Library" voices do not work through the API. A library voice needs a paid plan;
   a voice you create with Voice Design is the free alternative.
3. Voice ID: open your voice's menu > "Copy voice ID". This goes in ELEVENLABS_VOICE_ID.
4. API key: Developers > API Keys. It needs Text to Speech access. This goes in ELEVENLABS_API_KEY.
   If you no longer have the full key, create a new one (it is shown only once).
Both values are typed into Render only (step 3). Never into a file, GitHub or a chat.
Until they work, JARVIS stays silent and shows the reason.

**D. Permanent memory (Neon database)**
1. Open https://neon.com, sign up, create a project.
2. Tap "Connect" and copy the connection string (starts with postgresql://). This is DATABASE_URL.
Without it, your journal and reminders are ERASED every time the free server sleeps.

## 2. Put the code on GitHub
1. In your phone's Files app, tap jarvis-stage1.zip > Extract.
2. Open https://github.com, sign up, then "+" > New repository. Name: jarvis. Choose **Private**. Create.
3. Tap "uploading an existing file" (or Add file > Upload files).
4. Tap "choose your files", open the extracted folder, long-press one file, then Select all.
5. Check that main.py and render.yaml are listed, then "Commit changes".

## 3. Put it online (Render)
1. Open https://render.com and sign up **with GitHub**.
2. New > Blueprint > select your jarvis repository (allow access if asked).
3. Fill in the boxes:
   - APP_PASSWORD: your own login password, 12+ characters, not used anywhere else
   - ANTHROPIC_API_KEY, TWELVEDATA_API_KEY, ELEVENLABS_API_KEY, ELEVENLABS_VOICE_ID, DATABASE_URL: paste from step 1
     (leave GEMINI_API_KEY empty)
     (leave a box empty if you skipped it)
4. Tap Apply / Deploy and wait until it says "Live".
5. Tap the address ending in .onrender.com.

If Blueprint is not offered: New > Web Service > your repo. Build command: `pip install -r requirements.txt`.
Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`. Instance: Free. Add the same values under Environment, plus
SECRET_KEY (any long random text) and PYTHON_VERSION = 3.13.5.

## 4. Install and test
1. Open your address in Chrome, enter APP_PASSWORD.
2. Chrome menu > "Add to Home screen".
3. The top chips AI, Voice, Data show a filled dot when a key is SET (the tests below prove it WORKS).
   Settings > Test AI shows a message such as "AI replied (claude-opus-5-5): ...". That proves Claude is connected.
4. Turn your media volume up, then Settings > Voice > Test voice. You should hear:
   "Hello sir. I am JARVIS, your personal AI assistant. My voice system is now connected..."
   If not, read the red message under the button. After changing a value in Render, wait for the redeploy to finish.
5. Home: type "Hello Jarvis".
6. Tap the microphone, allow it, say "Jarvis, analyze gold".
7. Trading > Markets > Analyze (a chart should appear).
8. Say "Jarvis, remind me to check the markets tomorrow at 9 am".

If something fails, send me the exact red or pop-up message (and Render > Logs). Do not send keys.

## What works and what does not

| Feature | State |
|---|---|
| Chat, tap-to-talk voice input, spoken replies | Built (needs keys; no always-listening wake word) |
| Gold, forex, crypto analysis; US index ETFs | Built (what your data plan allows; oil and cash indices may need paid data) |
| BUY / SELL / WAIT with entry, SL, TP, R:R, size | Built. Rules are NOT backtested |
| Paper trading, journal, daily/weekly report, limits, emergency stop | Built. Ignores spread, slippage, fees |
| Reminders | Built. Alert only while app is open; use "Add to phone calendar" |
| Captions, scripts, message drafts | By asking in chat |
| Price alerts | Built. Checked every 5 minutes while the app is open (3 instruments max) |
| Trend and volatility view | Built, from analyses you run |
| Affiliate tracker | Built. You type in clicks, orders and commission; no Jumia connection |
| Message drafting, SMS/WhatsApp/email/dialer buttons | Built. You press send or call |
| News, calendar, sentiment, currency strength | Not built |
| Background monitoring and push alerts | Not built (free server sleeps) |
| Automatic Jumia data | Not built |
| Calls, notifications, opening apps | Not possible in a web app; needs a native Android app |
| MT5 / HFM / live trading | Not built |

Stops and targets are checked when the app is open, using past candles. The emergency stop blocks new paper trades; close open ones yourself.

## Free-plan limits
- Render free sleeps after 15 idle minutes; the next visit takes about a minute.
- Twelve Data free: 8 credits a minute, 800 a day. One analysis uses about 2, a scan about 8. Wait a minute if you hit the limit.
- ElevenLabs free credits are small, and free-plan audio is not for commercial use. Turn off "Speak replies" to save them.
- If the AI says the model is unavailable, add ANTHROPIC_MODEL in Render with a model name from your Anthropic Console.
- Anthropic bills by use. Set a monthly spend limit in the Console under Limits.

## Already deployed Stage 1? Update it
1. Extract the new zip on your phone.
2. GitHub > your jarvis repository > Add file > Upload files > select all extracted files > Commit changes.
   Files with the same name are replaced.
3. Render redeploys by itself (or tap Manual Deploy > Deploy latest commit).
4. Close JARVIS and open it again. Your keys, journal and reminders in Neon stay.

The moving sound waves show that JARVIS is listening or speaking; they do not measure your actual volume.

## About MT5 and HFM
The MT5 Android app cannot run trading robots, and MetaTrader's official Python connector needs a Windows terminal.
Later options: a rented Windows server (VPS) you control from your phone, or a third-party cloud bridge. Both cost money and
involve trusting them with account access. We decide only after paper results justify it, starting on a DEMO account.

## Roadmap
2. Backtesting of the signal rules (before trusting any of them)
3. News, economic calendar, always-on monitoring and alerts
4. Deeper affiliate tools (history, campaign analysis)
5. MT5 DEMO execution with your approval on every order
6. Native Android app for notifications and phone actions

## Files
main.py server · auth.py login · assistant.py AI and tools · voice.py ElevenLabs · market_data.py prices ·
indicators.py · strategy.py signals · risk.py limits and sizing · paper.py paper execution and journal ·
reminders.py · alerts.py price alerts · affiliate.py tracker · db.py storage · config.py settings · index.html, style.css, app.js interface · test_core.py tests

Trading carries a real risk of loss. Nothing here guarantees profit.
