# Ski lost & found POC

A second application using the same FastAPI, SQLite, OpenAI and MCP approach as the fridge POC. It uses the root `.env` and existing `requirements.txt`; the fridge database and files stay separate.

This app runs on the shared IRIS workflow in the repository's `iris/` folder: image preparation, model calls, agent runs, the activity log, and the propose-and-confirm engine. Ski-specific rules (the `AddSki` and `UpdateSki` handlers, pickup details, custody history) live in `backend/database.py`, along with this app's prompts, tools and data.

## Run the app

From the repository root:

```sh
source .venv/bin/activate
uvicorn ski_poc.backend.main:app --host 127.0.0.1 --port 8003
```

Open http://127.0.0.1:8003. Scan a photo of turned-in skis, snowboards or poles, correct the suggestions (type, name, description), and save. Everything scanned in is logged as **lost**, meaning the desk is holding it; it only becomes picked up through a confirmed handoff. To add or change a record later, ask the assistant; inspect and confirm its proposal. The photo is sent to OpenAI, so use a photo you are comfortable sending.

A found ski requires the full name, phone, email and lift ticket of the person who picked it up. Enter these in the confirmation form, not in chat. Pickup details are stored only when a ski is released. Reverting to lost clears the ski's current pickup details, but the earlier pickup stays in its history.

Each item shows its type and when it was logged and picked up. **History** lists its custody events: logged, picked up (by whom, with lift ticket), corrected, returned to lost and edited. History is append-only and comes from `GET /api/skis/{id}/history`. Times are server UTC and shown in the browser's time zone. There are no staff accounts, so the history does not record which staff member made a change. Each pair of skis, pair of poles or snowboard is its own record. Internally the table is still called `skis`, with an `item_type` column (`ski`, `snowboard`, `poles`); older records upgrade as skis. Inventory persists in `ski_poc/data/skis.sqlite3`; chat history lasts until the page is refreshed.

## Run the read-only MCP

In another terminal from the repository root:

```sh
source .venv/bin/activate
python -m ski_poc.backend.mcp_server
```

The server listens at `http://127.0.0.1:8004/mcp`. It is the public-facing plugin: one `list_lost_skis` tool that answers whether gear matching someone's description is being held. It returns only the type, name, description and logged time of gear currently marked lost: no IDs, released skis or pickup details, and no write tools. Ownership is checked in person at the desk, so keep identifying details (names, serial numbers) out of descriptions.

**ChatGPT website:** a localhost address alone is not accessible from ChatGPT. A secure, authenticated public HTTPS connection and a ChatGPT account/configuration supporting custom MCP are needed. This POC has no authentication; do not expose its app or MCP directly to the public internet. The ChatGPT connection has not been configured by starting the local server.

## How it fits together

- `backend/vision.py` and `prompts/initial_scan.txt`: prepare one photo and ask the vision model for skis, snowboards and poles with a type and description. New records are always lost, from a scan or from the agent; pickup details are only collected when a handoff is confirmed.
- `backend/models.py`: validates incoming records and pickup details.
- `backend/database.py`: all ski SQL, the append-only `ski_events` history, and the ski handlers for the IRIS proposal engine. IRIS stores proposals in an `iris_proposals` table in the same file. Proposals hold only ski fields; pickup details arrive at confirmation. The app and MCP share the same database file. `list_private` and `history` serve internal staff and their agent; `list_lost_for_public` is the only query the MCP uses.
- `backend/agent.py`: the internal security-desk agent, run through IRIS. It has full read access (every ski, who picked it up, and each ski's custody history) so staff can ask "who took the red Atomics?". It can only propose additions or changes, and never writes pickup details: those come from the confirmation form. Tools cannot directly apply updates. Confirmation is rejected if the ski changed after the proposal.
- `backend/main.py`: serves the UI and API. `backend/mcp_server.py`: separate, public, read-only MCP interface.
- `frontend/`: HTML, CSS and JavaScript for scanning, review, chat, activity, and confirmations. `format.js` is reused from the fridge app.

The app is a **local, single-user proof of concept**, not a secure production lost-and-found system: it has no accounts or access controls. Pickup details are stored in a local SQLite file, which is excluded from Git. Access depends on the audience: the internal agent reads pickup details (so they are sent to OpenAI when it answers, with storage off), while the public MCP never receives them. In a deployment the internal app would sit behind staff login. Keep contact details in the form, not in chat. Tool activity shows observed calls and results, not hidden model reasoning.

The scan defaults to `gpt-6.3-astra` and chat uses `OPENAI_CHAT_MODEL` from the existing environment or `gpt-6-luna`. Set `SKI_VISION_MODEL` if your accessible model differs.
