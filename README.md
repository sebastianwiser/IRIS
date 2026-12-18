# Photo-to-inventory projects

AI proposes structured inventory records from photos, receipts and chat. A person reviews and confirms every change before it is saved. This repository has three separate local applications:

- `fridge_poc/` is the main system. It scans a fridge photo with GPT-6.3 Astra and walks a person through reviewing the items. Reviewed items are saved in SQLite. A coordinator agent with analytics and recipe specialists answers questions using GPT-6 Luna, USDA and BLS data. It also exposes an MCP server. Setup and code tour: [fridge_poc/README.md](fridge_poc/README.md).
- `ski_poc/` applies the same pattern to a ski lost and found. Security staff scan turned-in skis, snowboards and poles (always logged as lost) and record pickups with an append-only custody history. Their internal agent can read who picked up what; a separate public MCP only answers whether matching gear is being held. Setup: [ski_poc/README.md](ski_poc/README.md).
- `initial_model_testing/` is the original three-model comparison and review tool. It uses an earlier, simpler prompt than the current fridge scan. Its setup is below.

All apps use the root `.env` and Python environment; they run as separate servers (ports 8000, 8001–8002 and 8003–8004).

## IRIS: the shared system

`iris/` is the shared workflow both applications run on. Each application supplies only its domain: its prompts, its schema and database, its agent tools, and the rules for valid changes.

```
                         iris/  (shared)
  ┌──────────────────────────────────────────────────────────────┐
  │ image.py      photo → validated, oriented JPEG               │
  │ llm.py        Responses API call, JSON parsing               │
  │ agent.py      run an app's agent: its tools, turn limit,     │
  │               no provider tracing                            │
  │ activity.py   observed agent/tool events, failures marked    │
  │ proposals.py  propose → person confirms → apply once         │
  │               storage, transaction, conflict check,          │
  │               timestamps (iris_proposals table)              │
  └───────────────┬──────────────────────────────┬───────────────┘
                  │ handlers + tools + prompts   │
        fridge_poc/                        ski_poc/
        food, packages, quantities         skis/boards/poles, pickups, history
        add / set_quantity /               add / update
        recipe_usage / receipt handlers    (pickup details required to release)
        coordinator + analytics + recipe   one assistant agent
        MCP with confirmed deductions      public MCP: lost gear only, no pickups
```

**The rule IRIS enforces for every application:** an agent can only *propose* a change. A proposal is validated by the application's handler and saved as a preview. Nothing in the records changes until a person confirms it in the app (or through an MCP confirmation prompt). Confirmation runs in one write transaction. It applies the change at most once. It rejects the change if the state the preview depended on has changed since. Proposals record when they were created and applied.

**What a handler supplies** (`iris.proposals.Handler`):

- `prepare(db, payload)`: validate and return the preview shown to the person.
- `snapshot(db, details)`: the state the preview depends on. A fridge quantity change depends on that item's row; a new fridge item depends on the whole inventory, since a rescan may already include it; a ski update depends on that ski's revision.
- `apply(db, details, data)`: domain checks on input collected at confirmation, then the write. Fridge receipts take edited lines; skis take pickup details.

Adding a third deployment, such as donation intake or an equipment room, means writing its schema, prompts, tools and handlers. It reuses the IRIS workflow unchanged. IRIS does not include user accounts or authorization; confirming is unauthenticated in these local POCs.

Run every test suite from the repository root (no API calls):

```sh
.venv/bin/python -m unittest iris.tests.test_proposals iris.tests.test_llm iris.tests.test_agent
.venv/bin/python -m unittest ski_poc.tests.test_workflow ski_poc.tests.test_shared_core
(cd fridge_poc && ../.venv/bin/python -m unittest discover -s tests && node --test tests/*.test.cjs)
```

## Three-model comparison tool

A local page for comparing OpenAI, Anthropic, and Google vision responses on the same fridge photo. Each scan sends the selected photo to all three APIs and may incur charges. Photos and responses are stored locally but sent to each provider for processing.

## Setup

1. Install Python 3.11 or later (a recent stable Python release is recommended).
2. Copy `.env.example` to `.env` if you have not already, and add your API keys. Google uses `GEMINI_API_KEY` for the Gemini Developer API.
3. From the project folder, run:

   ```sh
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   cd initial_model_testing
   uvicorn app:app --host 127.0.0.1 --port 8000
   ```

4. Open http://127.0.0.1:8000, select a photo, and click **Run scan**. Stop the server with Ctrl+C.

Keep the server bound to localhost: it has no login. The server reads `.env` at startup; restart it after changing keys. A provider must enable the specified model for your account and billing. The Google integration uses the Gemini Developer API, not Vertex AI credentials.

## What gets saved

The app saves one JSON file per provider in `initial_model_testing/results/<run-id>/`. It records the raw API response, parsed output, validation errors, provider-reported token counts, elapsed time, exact prompt and its hash, image hashes, model, and settings. HTTP errors are saved too. Results, photos, and `.env` are ignored by Git. The response uses the same orientation-normalized JPEG for all providers and for display; the originals stay untouched.

For each result, start the review timer, rate each numbered detection, and optionally add a correction or note. Use **Add missed item** and drag on the image to draw a box; enter a short description. Pause for interruptions and finish when done. Ratings and elapsed time are saved to `initial_model_testing/reviews/<run-id>/`. Save events occur on changes and timer actions; pause before refreshing or leaving the page to save the latest time. **Open latest saved scan** restores the latest completed scan and its saved reviews without making API calls.

The app uses provider defaults except for Anthropic's 8192-token output limit. Token counts and provider reasoning settings are not directly equivalent. No automatic retries are made. A server restart stops in-progress scans; completed scans remain on disk. Responses wrapped in a single Markdown code block are unwrapped for parsing, while the original response is retained. Cost estimates and a summary are not yet included.
