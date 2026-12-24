# VoxLedger

Phase 1A provides the Python backend foundation for a multilingual, text-based invoice assistant. Python 3.11 or newer is required. Development verification currently uses Python 3.13.2.

## Setup

Run these PowerShell commands from the project root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload
```

Copy the example environment file only for initial setup. Preserve existing local configuration.

Open [Swagger UI](http://127.0.0.1:8000/docs) or [health](http://127.0.0.1:8000/health). Health returns `{"status":"ok","service":"VoxLedger"}`. The catalogue is validated at startup, so missing or malformed fixtures fail startup visibly.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Tests run offline without API credentials. They cover health and Swagger, environment settings, fixture loading, Decimal validation, incomplete extraction data, detached repository copies, duplicate records, and concurrent revision updates.

## Foundation files

- `backend/app/main.py` creates the FastAPI application and initializes per-app repositories.
- `backend/app/core/config.py` loads prefixed environment variables and the root .env file. Environment variables override file values. Relative catalogue paths resolve from the project root.
- `backend/app/schemas/models.py` defines intents, catalogue records, partial extraction data, draft storage and health contracts.
- `backend/app/repositories/interfaces.py` defines replaceable repository protocols and storage exceptions.
- `backend/app/repositories/mock.py` loads JSON catalogue data and stores drafts in memory.
- `backend/app/data/mock_catalogue.json` contains synthetic business, customer, product and alias fixtures.
- `backend/tests/` contains the initial test suite.

Draft storage starts at revision 1. Replacement requires the expected current revision and a new revision exactly one higher. Reads and writes return detached copies. A process-local lock protects storage operations. Draft state transitions, billing and confirmation transactions arrive in Phase 1D. Database integration must supply durable transactions and coordination across processes.

Aliases are preserved in catalogue records for matching in Phase 1C. GSTIN and HSN fields are null until supplied from trusted data. All sample prices, tax rates and business details are demonstration fixtures and do not establish legal classifications. Decimal values serialize as JSON strings to preserve precision.

## Milestone status

Phase 1A implements configuration, schemas, mock repositories, health and tests. Later milestones add the provider, classification, extraction, billing, confirmation, PDF output and full API flow. Supply type must be explicitly provided for billing. Discounts, cess, complex place-of-supply determination and statutory e-invoicing are outside the MVP.

Only GET /health is implemented as a business API at this checkpoint. Model and provider settings are optional until live AI work begins. ReportLab will be added with PDF generation in Phase 1E.

Start new project chats with [agent instructions](AGENTS.md), the [handoff](HANDOFF.md), and the [memory graph](memory/README.md). The [original brief](PHASE1.md) defines milestone approval gates.

Implementation references include [Pydantic settings documentation](https://docs.pydantic.dev/latest/concepts/pydantic_settings/) and [FastAPI testing documentation](https://fastapi.tiangolo.com/tutorial/testing/).

## Phase 1B manual testing

Keep your existing .env. Start Uvicorn from the root using the setup command and open /docs. POST /api/v1/ai/classify accepts {"text":"confirm karo","active_draft":true}. Expect CONFIRM_DRAFT and executed=false. Set active_draft to false to see UNKNOWN. Try a mixed message such as Sharma ભાઈ को bill બનાવો to exercise fallback.

Set VOXLEDGER_GEMINI_API_KEY and VOXLEDGER_GROQ_API_KEY in the root .env. VOXLEDGER_LLM_PROVIDER selects local, gemini or groq for Swagger. Restart after editing. Local mode returns offline for unmatched text. The evaluation command selects providers independently. Leave the model override blank for comparison.

From the project root run these commands separately. Each live run uses quota and pauses seven seconds per request. Hybrid sends unmatched examples only. Direct sends every example. Each provider stops at its first error and marks the result incomplete. Check status in evaluation/results before retrying.

    .\.venv\Scripts\python.exe -m evaluation.evaluate_intent
    .\.venv\Scripts\python.exe -m evaluation.evaluate_intent --provider both
    .\.venv\Scripts\python.exe -m evaluation.evaluate_intent --provider both --mode direct

Use --split dev for 40 development examples. The default test split has 80 synthetic examples, including 50 mixed. Groups gu, hi and en identify single languages. ge, he, gh and ghe denote combinations of Gujarati, Hindi and English. Errors refer to CSV line numbers. Confusion rows are expected intents and columns are predictions. Offline UNKNOWN includes abstentions. Inspect local coverage separately from accuracy. The split changed during development and needs independent review before generalizing scores.

## Phase 1C manual extraction

POST /api/v1/ai/extract accepts the same text and active_draft fields as classification. The extracted object contains source details and missing fields. resolved_items contains catalogue IDs, tax fields and approved defaults. defaults_used lists each field supplied from the catalogue. clarification_questions lists unresolved details. Numeric strings preserve Decimal precision.

The new endpoint performs classification and extraction in one structured request. Test with the existing Aditya Nair or Hriday messages. Unknown customers and products retain their names and require catalogue clarification. Run the existing pytest command for all 51 tests. The 50 generated extraction examples are templated and need diverse independent review before reporting general accuracy.

Local extraction now precedes LLM fallback and returns source=local or source=gemini. Use POST /api/v1/ai/extract. Run python -m evaluation.compare_extraction with the project virtual environment to reproduce the cached 30-case comparison. Delete its extraction-live.json cache only when intentionally requesting a new paid/quota-consuming run. Current samples are templated and favor the supported grammar.

## Multiple actions

POST /api/v1/ai/classify now returns intents. For multiple actions intent is null, status is choose_action, and choices lists the actions. The message asks which action to handle first. Single-action responses preserve intent. This endpoint classifies and asks the question; follow-up selection and transaction execution require the later conversation workflow.
