# Fridge scan proof of concept

Choose a fridge photo, scan it with GPT-6.3 Astra, and review an editable list of visible items. Each scan sends the image to OpenAI and may incur API charges. This app is intended for local use and has no login.

This app runs on the shared IRIS workflow in the repository's `iris/` folder: image preparation, model calls, agent runs, the activity log, and the propose-and-confirm engine. Fridge-specific rules live in `backend/proposals.py` (one handler per kind of change), along with this app's prompts, tools and data.

## Run the app

From the repository root, with `OPENAI_API_KEY` in the root `.env`:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd fridge_poc
uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

Open http://127.0.0.1:8001. The original comparison app can still run independently on port 8000. Stop either server with Ctrl+C. If the virtual environment and dependencies are already installed, activate it and start at `cd fridge_poc`.

### Complete setup

1. Choose a JPEG, PNG or WebP photo up to 10 MB. **Scan photo** sends it to Astra.
2. **Confirm** accepts an identified item directly from the list if its size and fullness are filled in, or if it is a loose item. Tap the name instead to correct it. **Review next** walks through larger crops, starting with uncertain matches. **View photo** shows the whole fridge without leaving the form.
3. Check the proposed name, package size and highlighted fullness. Tap Empty, ¼, ½, ¾ or Full to correct it. **Enter exact amount** switches to a single numeric input. **Edit** changes the name, packaging, size or count. Choose **Not sure** if the amount is unknowable.
4. **Confirm & next** saves the current product and advances. **Back to list** closes the editor without committing the current form. Use **Undo** in the list to reverse the most recent saved edit, addition, removal or retake application.
5. **Finish setup** becomes available once every item is reviewed. If a detail genuinely cannot be determined, mark it unknown explicitly. These entries appear together under **Reviewed · unknown details** so you can check them before finishing. **Finish setup** saves the list and opens chat. Choose **Scan & review → Edit inventory** to revisit your local draft.

**Matching items** share a review when the proposed names and packaging match. Unidentified objects stay separate. Expand a row to review different amounts individually. Each original detection retains its own box and ID. Adding to the count creates entries without boxes. Reducing it removes entries from the end of that group.

**+ Add items** accepts comma-separated entries such as `Eggs, butter, 3 apples`. A leading whole number creates that many loose items. You can change the packaging in review. The limit is 99 additions per submission.

## What the scan tells you

The V5 prompt asks Astra to inspect each shelf, door bin and drawer in a single call. One package gets one box. Three loose apples get three boxes. The app assigns each detection its own ID.

Each row answers two independent questions. The warning color tells you how certain Astra was about the food. The line under the name describes the package and where its **full size** came from.

| Example display | `container_type` | `capacity` | `unit` | `capacity_source` |
| --- | --- | --- | --- | --- |
| Bottle · 200 mL · From label | bottle | 200 | mL | label |
| Carton · 12 items · Estimated | carton | 12 | item | estimated |
| Jar · 350 g · Default size | jar | 350 | g | estimated (size_defaulted) |
| Loose item | null | null | item | not_applicable |

V5 asks Astra for a full size and a fill level for every package, including unidentified ones. **From label** means Astra reports reading the printed size. **Estimated** means it used clues such as the product format or nearby objects. **Default size** means the app filled a missing size using the product or container type.

Astra estimates fullness independently from visible contents, fill lines, counts or a seal. **Assumed** means a guess with limited evidence. When there is no useful clue, the starting value is 50%. Zero means empty. Loose items count as one each. You can correct any of these values before confirming.

These rules apply to full scans and close-ups. The browser also fills missing fields on older unreviewed items and manual additions without calling Astra. It preserves reviewed values, including deliberate unknowns.

Confirming a 200 mL bottle as half full records 100 mL remaining. Counts inside packages round to whole items. If the full size is unknown, you can record an amount with its unit or a percentage alone. The app never infers a full package from a blank amount.

## Optional section rescans

After a new scan, the app opens **Sections** with the lowest-scoring section selected if a close-up could help. Otherwise it goes straight to the item list. **All items** skips rescans. From a saved draft, tap **Sections** to reopen the map. Its badge counts suggested rescans. Choose **Edit inventory** first if setup is finished.

Each score measures identification of items detected in the original photo. An identified or confirmed name counts as 1, a possible name counts as 0.5, and an unknown name counts as 0. For example, one identified name and one possible name give 75%. The score excludes package size and fill level. Even 100% can miss items.

| Score | Guidance for unreviewed, uncertain names |
| --- | --- |
| 85–100% | Good |
| 60–84% | Rescan suggested |
| Below 60% | Rescan recommended |

Select a section on the photo or in the list. **Review manually** opens only its pending items. **Draw section** groups items by their centers, including when shelves are uneven. You can also draw over a missed area with no boxes. **Undo** reverses the last drawing and **Reset** restores the automatic groups.

1. Choose **Rescan section** and upload a closer photo of that area.
2. Check the preview. **Scan close-up** sends the new image and just this section’s item numbers, names, statuses, container types and relative positions to Astra. This costs one additional API call. Selecting a section, choosing a file and calculating scores are local.
3. Compare the proposed matches to the numbered thumbnails. Conflicts, ambiguous results and reviewed targets require manual selection. Choose **Add as new** for a missed item or **Skip** to leave the draft unchanged.
4. **Apply selected** returns the changed entries to review. Matches keep the original photo boxes. New items have close-up thumbnails only, so they stay outside the original map. Other entries remain untouched. To reverse the whole rescan, return to the list and use **Undo** before saving another change.

`frontend/sections.js` groups detections using vertical gaps, spacing and two-dimensional size limits. `prompts/retake.txt` adds close-up instructions to the regular prompt. The backend checks that each suggested number appears in the selected section and is used only once.

## Local saving

The app keeps one setup in this browser’s IndexedDB, including the original photo, detections, applied close-up crops, drawn groups and saved edits. Wait for **Saved on this device** before closing the tab. The latest successful new scan replaces this setup after confirmation. **Review guide → Clear local setup** deletes the browser copy. Use the same browser profile and address to resume. Clearing site data can erase the setup. The reviewed inventory and chat history live in local SQLite files. Clearing browser data leaves both databases intact. There are no accounts. Anyone who can reach this server can access this data.

### The SQLite inventory

When you press **Finish setup**, the browser sends the reviewed items to `PUT /api/inventory`. FastAPI validates them and `backend/database.py` saves the current inventory in `data/inventory.db`. The database file is ignored by Git. `GET /api/inventory` returns the current rows as JSON. Python's built-in `sqlite3` library needs no extra package.

Each row represents one physical item. The ID comes from the draft and stays the same when that draft is saved again. Capacity, unit and remaining quantity are independent fields. Missing values remain null. If a person only knows the fullness percentage, `percent` preserves that decision. `name_unknown` distinguishes an unidentified description from a confirmed food name.

Saving replaces the current table contents in one transaction, so a failed write rolls back the whole change. The API requires an inventory revision with each save and rejects a stale revision. This proof of concept supports one current inventory. Starting and finishing a different scan replaces it. Draft edits continue to save in the browser until you finish again. To save an existing completed browser review, select **Edit inventory**, then **Finish setup**. No new scan is needed.

The SQLite-specific code is isolated in `backend/database.py`. A different SQL database would need a new connection and SQL implementation behind the same functions, plus any required driver and schema adjustments. The POC stores original units and does not yet convert them for recipes. Photos and full scan history stay in browser storage rather than the SQLite inventory.

## Activity and transparency

Each chat streams **View activity** while it runs, a local record of observed SDK
agent and tool events, including provider-reported web-search status. “Returned”
means a tool returned a result, which does not prove the result was correct.
A tool that returns an error, or raises one, is marked failed. Every tool's input and output is recorded, truncated to a size limit. The list is saved
in the chat database. Old replies have no recorded activity. Activity streams during a request. A failed whole request does not save its partial activity. It is a debugging aid for this local POC and is not a
complete audit log. It excludes private model reasoning.

## Ask your fridge

Open [chat](http://127.0.0.1:8001/chat) or choose **Ask fridge** after finishing setup. Open the scan page using the same browser and hostname as before to access its local photos. The chat page can load the saved inventory even if this browser has no photo.

- Search the inventory locally. Each row shows the amount left, with a fill bar when the fraction is known. The mobile **Inventory** button switches views.
- A suggested question or the send button sends a request to OpenAI. Photo scans use Astra. Text questions use GPT-6 Luna with reasoning off. Both use the same server-side API key.
- **History** reopens saved conversations. **Clear messages** keeps an empty conversation. **Delete chat** removes that conversation and its messages. Both actions affect only the local chat database. A new chat is saved after its first successful reply.
- **New chat** starts with the current inventory and no prior messages. Refreshing a conversation reopens its ID from the URL. The app has one shared local user, so chat separation controls context, not access.

### Inventory analytics

The coordinator can delegate stock and cost questions to the analytics specialist in
`backend/agents/analytics.py`. Its inventory report comes from
`backend/tools/analytics.py`, which reads the inventory and computes fullness,
duplicate names and known totals by unit. It also owns every price lookup (BLS,
the USDA catalog and web search) and calorie-goal arithmetic. It cannot write. Try “Which items are at or below 50%?”
or “Give me a current inventory report.” Open **Report** from chat for a printable view of the same calculations, with adjustable low-stock thresholds. The prompt is in `prompts/analytics.txt`.

These results describe the current snapshot. The database does not track
consumption history, prices or expiry dates, so it cannot calculate trends or
forecasts. Unknown fullness is listed separately. The agent's language and
selection should still be checked against the data.

### Recipes, nutrition and prices

The coordinator can delegate recipe questions to `backend/agents/recipe.py`.
The specialist reads inventory, searches for evidence and calls
`backend/tools/research.py` for nutrition and arithmetic. It does not look up
prices. For a recipe's cost the coordinator asks the recipe specialist for
ingredient amounts, then asks the analytics specialist to price them. The prompt lives in
`prompts/recipe.txt`. Amounts, prices and nutrient matches are estimates and
need review. Missing values produce partial totals with the missing ingredients
listed. Web search may incur extra OpenAI charges.

For USDA nutrition search, add `USDA_API_KEY=your_key` to the root `.env`
and restart the server. A USDA key is optional. Without one, the agent can
search the web for nutrition or say data is unavailable. The app limits USDA searches to eight per request to control latency and repeated calls. Large inventory questions may return a partial result. Prices depend on
location, store and date. The app does not buy food. Recipe deductions require your confirmation.
The web search and model can make mistakes, and web prices may not be available.

Try asking “Suggest a dinner for two from my inventory, with approximate
calories per serving” or “Estimate the ingredient cost for that recipe in
Denver, with sources.” Review the ingredient matches, sources, units and
assumptions. If a number cannot be sourced, the answer should say so.

### How one question works

1. `frontend/chat.html`, `chat.css` and `chat.js` show the chat and searchable inventory. The browser sends a question and optional chat ID to `POST /api/chat`.
2. `backend/routes/chat.py` reads the current rows from `data/inventory.db` in read-only mode and loads only the requested conversation from `data/chat.db`. No photos or API keys appear in the model input.
3. `backend/services/chat_service.py` prepares the conversation and question using `prompts/chat.txt`. Its token budget check includes the inventory as an allowance. OpenAI's input token counter checks the full candidate input. If it exceeds the budget, a binary search finds the longest recent sequence of complete question/answer pairs that fits. This can take several counting requests. Older messages can reach OpenAI for counting but stay out of the final answer request. A question that cannot fit with the inventory alone returns an error.
4. `backend/agents/coordinator.py` configures the OpenAI Agents SDK. It can call the read-only `list_inventory` tool in `backend/tools/inventory.py`. The SDK manages the model and tool turns. `backend/chat_database.py` saves the completed pair in one transaction. If a chat changed while waiting for OpenAI, the outdated reply is discarded. The full local conversation stays visible even as older turns leave the model's context.

The root `.env` can override `CHAT_INPUT_LIMIT=10000` and `OPENAI_CHAT_MODEL=gpt-6-luna`. The input limit applies to the preliminary token count, which sends inventory to OpenAI even when the agent does not call its tool. It does not count tool definitions or later SDK turns, so it is not a hard limit on the whole agent run. Short conversations use only what they need. Replies have a separate 900-token limit. A replacement model must support the Responses API and reasoning effort `none`. Restart the server after configuration changes.

To inspect the two files from `fridge_poc/` after your first chat, use

```sh
sqlite3 -readonly -header -column data/inventory.db "SELECT name, remaining_quantity, unit FROM inventory_items;"
sqlite3 -readonly -header -column data/chat.db "SELECT chat_id, question, answer FROM turns ORDER BY id;"
```

## Follow the code

1. `frontend/index.html` defines the page; `frontend/app.js` sends the upload and manages the original scan and editable draft; `frontend/styles.css` controls presentation.
2. `backend/main.py` creates FastAPI and serves the page. `backend/routes/scans.py` accepts `POST /api/scans` and translates failures into readable errors.
3. `backend/services/scan_service.py` prepares the image, calls the adapter, validates the model's item list and gives each detection an ID. It returns the normalized image too, so the page and model see the same orientation.
4. `backend/adapters/astra.py` prepares JPEG requests for the shared OpenAI adapter. `backend/config.py` holds the model name, prompt version, limits, and environment settings.
5. `backend/schemas/scan.py` validates boxes, positive sizes, units and sources. `prompts/initial_scan.txt` holds the active V5 prompt. Update the prompt version in `config.py` when changing the active prompt.

The review logic lives in small browser scripts.

- `frontend/inventory.js` groups matching products, parses additions and calculates amounts.
- `frontend/editor.js` manages one product or batch at a time.
- `frontend/sections.js` groups nearby boxes for retakes.
- `frontend/retake.js` compares a close-up with the selected group.
- `frontend/storage.js` saves and restores the current setup.

The API still returns a scan, including model, prompt version, image, detections, API time and provider-reported token counts. Cost is not calculated.

## Run the checks

From `fridge_poc/`, with the virtual environment active:

```sh
python -m unittest discover -s tests -v
node --test tests/*.test.cjs
```

The tests use fake model responses and do not call OpenAI. They cover image orientation, invalid images and boxes, package data, endpoint responses and a failed model call. Chat tests use temporary SQLite files, scripted model replies and simulated token counts to check isolated histories, budget limits, read-only inventory and deletion. To assess V5 accuracy, compare the same photos across prompts. Track missed items, invented items and wrong names separately. Compare proposed sizes and fill levels with the actual products. Track corrections to assumed fill levels and default sizes separately from corrections to visible estimates. Track how many items a person accepts unchanged, along with review time.


## Agent pages and recipe updates

Use Chat, Analytics or Recipes in the top navigation. Main chat can select
Auto, Analytics or Recipe. The analytics report links to a direct specialist
chat. Analytics tools only read inventory. The coordinator can also delegate.

When you say you made a recipe and ask to deduct ingredients, the recipe
specialist may propose deductions. Open its activity to review the quantities
and select **Confirm deductions**. Python validates item IDs, matching units,
available amounts and unchanged values, then updates all rows atomically.
Repeating confirmation does not deduct twice. No automatic unit conversion is
performed. Completed browser drafts refresh from the saved database on return. An
in-progress review keeps its edits and detects changes when it tries to save.
If the database changed, saving is blocked and **Reload saved inventory**
lets you replace the draft after confirmation. Reloading discards unsaved edits.

The activity view includes captured tool input and output, limited to 12,000
characters, and may include inventory or recipe details. It is stored locally in
the chat database. It is an operational event log, not private model reasoning.
Web search status comes from the provider and does not include the full search
contents. Treat external sources and AI-generated calculations as unverified.


## Nutrition goals and food prices

The analytics specialist can use USDA nutrition lookup and compute a
user-provided calorie goal over a chosen number of days. It does not choose
a health target. `backend/tools/goals.py` contains the arithmetic.

`backend/tools/prices.py` imports the included USDA ERS fruit and vegetable
CSV files into `data/food_prices.db` on first use. The source files are
2023 US national average retail prices, not current store prices. They cover
fruits and vegetables, not all groceries. Each catalog result carries its
source, year, form and original price unit. Cost estimates require exact
matching units, and unknown items remain missing. The agent may also use
web search for sourced current estimates. Search incurs OpenAI charges.
No price lookup changes the inventory.


### Recent BLS prices

The analytics agent can query the public BLS API (version 1 requires no key)
through `backend/tools/bls.py`. It supports seven mapped national series:
whole milk, large eggs, white bread, stick butter, ground coffee, bananas and
uncooked long-grain white rice. It reports the observation month, year, unit
and source. The estimate tool uses the exact BLS unit and reports unknown or
incompatible items separately. BLS may be unavailable or rate limited.
For foods outside this list, the USDA 2023 catalog remains available.
Neither source represents an exact current price at a local store.

## MCP demo

The MCP server is a separate process using the same local inventory database.
From `fridge_poc/`, start it with

```sh
python -m backend.mcp_server
```

It listens on `127.0.0.1:8002/mcp`. It exposes read-only `list_inventory`
and `inventory_overview`, plus `deduct_inventory`. The deduction tool
prepares a preview and requests confirmation through MCP elicitation before
applying the existing validated transaction. If the client cannot provide
confirmation, the update is not applied. A client can potentially handle an
elicitation automatically, so test its actual confirmation behavior before
using real data.

The listener has no authentication and must remain local. Do not expose it
directly to the internet. ChatGPT needs a supported secure MCP tunnel or an
authenticated HTTPS deployment. Connection features depend on the ChatGPT
account or workspace. The local protocol test does not establish ChatGPT
compatibility. Start with disposable inventory and test confirmation, refusal,
and stale changes before the demo.


### Inventory changes from chat

The coordinator and recipe assistant can propose adding one item or setting an
existing item's remaining quantity. The user sees the proposal in Activity and
must select **Confirm change**. Inside the transaction the server checks that
an item being changed still has the values shown in the preview, so unrelated edits
do not block it. Additions are rejected if any part of the inventory changed, because
a rescan saved after the preview may already include the same items. Repeated
confirmation is safe. If a check fails, ask the assistant for a new proposal. Unknown package details
remain unknown. General changes to an item's name, package or unit still use
Scan & review.


### Receipt photos in chat

Use the **+** button in the chat composer to attach a JPEG, PNG or WebP receipt
(up to 10 MB), then send it. The coordinator calls `inspect_receipt` to send
the photo to Astra and `propose_receipt_items` to create one review batch.
The receipt image is not stored by the app. Extracted lines and price details
can appear in the locally saved chat activity. Do not include payment or loyalty
details you do not want sent to OpenAI.

Review names and package sizes, uncheck unwanted lines, and select **Confirm
change**. Each package becomes a separate inventory row. New packages are recorded as full. If package size is known, remaining quantity
equals capacity. If size is unknown, fullness is stored as 100% without an amount. A receipt price and abbreviated name
do not verify the exact product or package size. Estimated sizes are guesses.
Exact-name historical USDA 2023 comparisons appear when available; they do not
represent current store prices. If the inventory changes before confirmation,
the batch is rejected and needs a fresh scan, so a rescan cannot double-count it.
