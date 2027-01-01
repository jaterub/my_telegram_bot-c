# Auditor bot for Telegram

**An integration prototype: one flow that joins Telegram, Databricks, SQLite and OpenAI.**

Send a ledger in Excel to a Telegram chat. Databricks runs the checks, a language model explains the alerts, and you can ask about them by text or voice. The goal was to connect the pieces end to end, not to build an audit product. See it with the rest of my work at [jaterub.github.io](https://jaterub.github.io).

[![Video of the bot auditing a ledger](demo/thumbnail_bot.png)](demo/bot_demo.mp4)

> **Status:** prototype for one user, tried with synthetic ledgers that contain errors on purpose. The bot answers in Spanish.

## What it alerts about

- Transaction IDs that appear more than once in a company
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

## Design choices

- **Code finds, the model explains.** The checks are fixed rules in the Databricks notebook, so the same file gives the same alerts.
- **An alert is a prompt to look, not a verdict.** A repeated ID can be a duplicate or a normal entry with several lines. The bot shows both and a person decides.

## How I built it

I built the first version in autumn 2025. AI coding agents helped later with the clean-up: the README, dead code, the `/history` fix and the command tests.

## What it would need for real use

- **Access control.** Anyone who finds the bot can use it, and all chats share the same history.
- **A shared database.** SQLite is a local file, enough for one user.
- **Number formats.** A dot is read as a thousands separator, so `100.5` becomes `1005`.
- **Tests of the checks.** Today the tests cover the chat commands only.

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

You need Python 3.11, a Telegram bot token, an OpenAI key and a Databricks workspace. The Databricks job runs the code in `NotebookDBricks.txt`.

1. Create a `.env` file:

   ```
   TELEGRAM_TOKEN=...
   OPENAI_API_KEY=...
   DATABRICKS_HOST=...
   DATABRICKS_TOKEN=...
   DATABRICKS_JOB_ID_AUDIT=...
   DATABRICKS_WS_BASE=/Users/you@example.com/bot_audit
   ```

2. Install and start:

   ```bash
   pip install -r requirements.txt
   python app.py
   ```

To run the tests, without keys or network: `python -m unittest`.

The `audit_sintetico_*.xlsx` files are synthetic ledgers to try it with.
