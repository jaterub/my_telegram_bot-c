# Auditor bot for Telegram

Send a ledger in Excel to a Telegram chat and get the audit findings back in plain language.

[![Video of the bot auditing a ledger](demo/thumbnail_bot.png)](demo/bot_demo.mp4)

> **Status:** working prototype, tested with synthetic ledgers. The bot answers in Spanish.

## What it finds

- Duplicate transactions
- Entries where debit and credit do not match
- Missing required fields, such as company or account
- Invalid dates

You can then ask about the results by text or voice.

## How it works

```mermaid
flowchart LR
    T[Excel in Telegram] --> D[Databricks job<br/>runs the checks]
    D --> S[(SQLite<br/>audit history)]
    D --> L[OpenAI<br/>writes the summary]
    L --> R[Reply in the chat]
```

The checks are plain code. The language model only writes up what they found.

## Commands

| Command | What it does |
|---|---|
| `/audit` | Audit an Excel file |
| `/audits` | Latest audits with their key figures |
| `/history` | Past audits with their summary |
| `/session` | Files from this session |
| `/chat` | Ask about the results, by text or voice |
| `/reset` | Clear the conversation |

## Run it

You need a Telegram bot token, an OpenAI key and a Databricks workspace. The Databricks job runs the code in `NotebookDBricks.txt`.

1. Create a `.env` file:

   ```
   TELEGRAM_TOKEN=...
   OPENAI_API_KEY=...
   DATABRICKS_HOST=...
   DATABRICKS_TOKEN=...
   DATABRICKS_JOB_ID_AUDIT=...
   DATABRICKS_TASK_KEY=...
   DATABRICKS_WS_BASE=/Users/you@example.com/bot_audit
   DATABRICKS_DBFS_BASE=/Users/you@example.com/bot_audit
   ```

2. Install and start:

   ```bash
   pip install -r requirements.txt openai
   python -c "from utils.db import init_db; init_db()"
   python app.py
   ```

The `audit_sintetico_*.xlsx` files are synthetic ledgers to try it with.
