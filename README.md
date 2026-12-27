# MilitaryLaw Bot

A Telegram bot ([@VijskovePravoBot](https://t.me/VijskovePravoBot)) that helps
Ukrainian servicemembers, veterans and their families work through questions of
military law. The user answers questions with buttons and gets a result based on
Ukrainian law. The legal logic was provided by advokaty Daria Tarasenko and
Nazar Oleksiuk; this repository implements it as an interactive bot.

## What the bot does

The main menu has three topics:

- **📋 Відстрочка** — whether the user is entitled to a deferral from
  mobilisation after their contract ends, and for how long. The bot takes into
  account the contract (Постанова КМУ №768, №1538 or general grounds), its term,
  the age at signing, length of service and combat participation. After a
  positive result it explains how to register the deferral.
- **🏥 ВЛК** — the conclusion on fitness for military service under the
  Розклад хвороб. The user searches by disease (also with severity or stage,
  e.g. "астма середньої тяжкості", and everyday names like "щитовидка" or "ЧМТ")
  or browses by group, then picks the article and point and gets the conclusion.
- **🔄 СЗЧ** — how to return to service after unauthorised absence (самовільне
  залишення частини) or desertion. The bot asks about the criminal case (ЄРДР),
  whether it is the first SZCH, whether the user will find a unit themselves,
  the formation (ЗСУ, НГУ, ДПСУ) and the date of SZCH, then gives a numbered
  plan that shows only the texts for these answers.

Every final result has a button for booking an individual consultation.
`/vidstrochka` and `/prydatnist` open a topic directly; admins can see usage
statistics with `/stats`. If the bot restarts in the middle of a topic, the user
carries on from the same question, unless they have been away for more than 24 hours.

## Tech stack

- **Python 3.12+**, type-hinted
- [`python-telegram-bot`](https://github.com/python-telegram-bot/python-telegram-bot)
  21 (async), one `ConversationHandler` tree with reply keyboards
- **SQLite** for the ВЛК data and for usage statistics
- **pytest** for unit tests, **ruff** for linting
- **Docker** / **docker-compose** for deployment, GitHub Actions for tests and deploy

## Architecture

```
src/militarylaw_bot/
├── config.py                # settings from environment variables
├── domain/                  # business logic, no Telegram imports
│   ├── deferral.py          #   Відстрочка: which terms apply and how they're computed
│   ├── quantities.py        #   parsing and validating unit counts entered by the user
│   ├── formatting.py        #   renders a deferral result as text
│   └── suitability.py       #   ВЛК: search and reads from military_medicine.db
├── bot/                     # Telegram layer
│   ├── app.py               #   builds and runs the Application (polling or webhook)
│   ├── commands.py          #   registers the handlers
│   ├── unified_conversation.py  # the single conversation tree: menu, states, back navigation
│   ├── global_session.py    #   per-chat session: current command, step, answers, history
│   ├── unified_keyboards.py #   reply keyboards and the consultation button
│   ├── command_vidstrochka.py   # Відстрочка flow
│   ├── command_prydatnist.py    # ВЛК flow
│   ├── command_szch.py      #   СЗЧ flow: question order and which steps each answer leads to
│   ├── command_stats.py     #   /stats for admins
│   ├── handlers.py, middleware.py  # statistics tracking
│   ├── utils.py             #   data file paths
│   └── texts.py             #   all user-facing Ukrainian copy
└── db/
    ├── statistics.py        # usage statistics in SQLite
    └── migrate_users_json.py  # one-off: moves users from the old users.json
```

`bot` depends on `domain`, never the other way around. The legal rules can be
tested without Telegram, and a change in the law touches the rules or the texts,
not the conversation machinery.

## Data

```
data/
├── suitability/
│   ├── додаток1.txt, додаток2.txt, додаток3.csv   # source texts of the Положення про ВЛЕ
│   ├── military_medicine.db                       # built from them, read by the bot
│   └── tables/                                    # images of tables shown with some points
├── statistics.db        # usage statistics (not in git)
├── bot_state.pickle     # conversation state, survives restarts (not in git)
└── users_json_migrated  # written once the previous version's users are imported (not in git)
```

Answers can be about health or a criminal case, so `bot_state.pickle` is readable only by
its owner, and the answers of a user who has been away for 24 hours are deleted from it
(the bot checks every hour). When the user writes again, the bot says so and shows the menu.
Leave this file out of server backups.

If `bot_state.pickle` can't be read (for example, it was written by an older
version), the bot moves it aside as `bot_state.pickle.unreadable-<time>` and
starts with an empty state instead of crashing.

To update the ВЛК data, edit the Додатки and rebuild the database:

```bash
python scripts/parse_medical_data.py
```

Statistics store user IDs only as HMAC-SHA256 hashes and never record answers.
Logs contain no chat IDs or message texts.

## Configuration

Copy `.env.example` to `.env` and fill it in:

| Variable | Required | Meaning |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | yes | Token from @BotFather |
| `ADMIN_CHAT_IDS` | yes | Comma-separated chat IDs allowed to use `/stats` |
| `STATS_SECRET_KEY` | yes | Key for hashing user IDs; changing it resets user counts |
| `WEBHOOK_URL` | no | Leave empty for polling (local development) |
| `WEBHOOK_SECRET` | with `WEBHOOK_URL` | Secret token for the webhook |
| `WEBHOOK_PORT`, `WEBHOOK_PATH` | no | Default `8443` and `/militarylaw/webhook` |
| `PERSISTENCE_PATH` | no | Default `/app/data/bot_state.pickle` |

Generate secrets with `python3 -c "import secrets; print(secrets.token_hex(32))"`.

## Running locally

```bash
cp .env.example .env
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
militarylaw-bot
```

## Running with Docker

```bash
docker compose up -d --build
```

`./data` is mounted into the container, so the databases and conversation state
survive a restart. `rebuild.sh` does the same with a build without cache; it
touches only this project.

The previous version kept its data in the Docker volume `bot-data`, which
`docker-compose.yml` mounts read-only at `/app/legacy-data`. On start the bot
imports the users from its `users.json` into `statistics.db` (once; the log says
`Migrated N users ...`). After that the volume and its two lines in
`docker-compose.yml` can be removed. To run the import by hand:

```bash
docker compose exec bot python -m militarylaw_bot.db.migrate_users_json
```

## Deploy

Pushing to `main` runs the **Tests** workflow; when it passes, the **Deploy**
workflow deploys the bot to the server. Pull requests to `main` run the tests too.

## Tests

```bash
pytest          # all tests
ruff check .    # lint
```

- `test_deferral.py`, `test_quantities.py`, `test_conversation_flow.py` — the Відстрочка rules.
- `test_suitability_search.py` — ВЛК search and data, against the real `military_medicine.db`:
  diseases named only in Додаток 2, severity and stage, synonyms, false matches, and that
  every article is in a group, sorted by number and has points with a conclusion.
- `test_prydatnist_screens.py` — every ВЛК screen (all articles, points and results, and
  screens opened from a search) is valid Telegram HTML once split into messages.
- `test_szch_flow.py` — runs every path of the СЗЧ questions through the real handlers with a
  fake Telegram: valid messages, step numbering, the plan header, the "why the bot asks"
  lead-in, and that only the texts for the user's formation and date are shown.
- `test_bot_app.py` — the whole bot (`build_application`) with a fake Telegram: back
  navigation, `/vidstrochka`, edited messages, inline buttons from old versions, number
  input, a restart in the middle of a topic, deleting the answers of inactive users, an unreadable state file, failing statistics
  writes, the import of the previous version's users, and the Docker files.
- `tg_html.py` — the check that a message would be accepted by Telegram (supported tags,
  balanced, escaped, under 4096 characters).
