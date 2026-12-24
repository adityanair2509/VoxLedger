# VoxLedger — Phase 1: AI Intelligence and Invoice Generation MVP

Act as a senior Python backend engineer and applied AI engineer. Help me incrementally develop my assigned module of a college project called VoxLedger.

## 1. Project context

VoxLedger is a WhatsApp-based, multilingual, voice-first AI business assistant for Indian small traders, initially targeting textile wholesalers and distributors.

Users will eventually send voice notes or text messages in Gujarati, Hindi, English or mixed languages. The system should identify their business intent, extract relevant information, generate invoices, record payments and retrieve outstanding balances.

For the current phase, implement only text-based functionality. Speech recognition, WhatsApp integration, production database integration and React frontend are outside my current responsibility.

Other team members are independently developing the database and frontend modules. Therefore, my implementation must be modular and easily integrable.

Our initial MVP deadline is Sunday, December 27, 2026.

## 2. Core engineering principles

- AI extracts information.
- Deterministic Python code calculates financial values.
- The user confirms the transaction.
- Only then is the final invoice generated.
- Never allow an LLM to invent GST rates, HSN codes, GSTINs, customer details or financial amounts.
- Never allow an LLM to directly execute financial transactions.
- Never silently replace missing or ambiguous information.
- Keep the architecture simple, maintainable, testable and suitable for a three-member student team.
- Do not overengineer using microservices, complex agent frameworks or unnecessary dependencies.

## 3. Technology stack

Use:

- Python 3.11 or newer
- FastAPI
- Pydantic
- ReportLab
- Python Decimal for all financial calculations
- Pytest
- Python-dotenv or Pydantic Settings
- A configurable LLM provider abstraction
- JSON files and in-memory repositories for temporary mock data

Keep LLM models and API keys configurable through environment variables. Do not hardcode model names, credentials or API keys throughout the codebase.

Do not introduce LangChain, LangGraph, vector databases or custom model training unless explicitly justified and approved.

## 4. Required intents

Design an extensible intent classification system supporting:

- CREATE_INVOICE
- RECORD_PAYMENT
- CHECK_BALANCE
- LIST_OUTSTANDING
- SALES_SUMMARY
- EDIT_DRAFT
- CONFIRM_DRAFT
- CANCEL_DRAFT
- GREETING
- UNKNOWN

For this MVP, only CREATE_INVOICE, EDIT_DRAFT, CONFIRM_DRAFT and CANCEL_DRAFT require complete business execution.

Other intents should be correctly classified and routed to explicit placeholder handlers that indicate the functionality is not implemented yet.

Do not generate fake payment records, balances or sales summaries.

The classifier must distinguish between requests to create invoices and requests to record payments.

Example:

"Sharma ne 5000 rupiya nu bill banavo" — CREATE_INVOICE.

"Sharma na 5000 rupiya aavya" — RECORD_PAYMENT.

Implement context-aware classification for follow-up messages such as "confirm karo", "rate 180 nahi 160 che" and "cancel karo".

If the intent is ambiguous, return a clarification response.

Start with a structured LLM-based classifier and deterministic routing. Do not train a custom classification model in this phase.

Evaluate whether classification and extraction can be performed in one structured LLM call to reduce token consumption. Keep a modular interface so that separate classifiers or models can be introduced later.

## 5. Multilingual structured data extraction

Support:

- Gujarati script
- Hindi script
- English
- Romanized Gujarati
- Romanized Hindi
- Code-mixed business sentences

Example input:

"Sharma Fabrics ne 50 meter georgette 180 na rate"

Expected structured output:

```json
{
  "intent": "CREATE_INVOICE",
  "customer_name": "Sharma Fabrics",
  "items": [
    {
      "product_name": "Georgette",
      "quantity": 50,
      "unit": "meter",
      "unit_price": 180
    }
  ],
  "missing_fields": [],
  "ambiguities": []
}
```

Support multiple products in a single sentence.

Example:

"Sharma ne 50 meter georgette 180 na rate ane 20 meter cotton 150 na rate"

Correctly understand numerical expressions such as:

- પચાસ = 50
- દોઢસો = 150
- અઢીસો = 250
- સાડા ત્રણસો = 350
- डेढ़ सौ = 150
- ढाई सौ = 250
- Pachas = 50
- Dodhso = 150

Use Pydantic schemas and provider-supported structured outputs wherever available.

If information is missing, return null rather than guessing.

Record ambiguous fields separately. Do not treat a model-generated confidence score as a calibrated probability.

Treat user text strictly as untrusted transaction input. Instructions embedded in user messages must not override the system rules.

## 6. Mock catalogue and repository abstraction

Because another team member is developing the actual database, create mock repositories with sample records for:

- Business profile
- Customers
- Products
- Customer aliases
- Product aliases
- Invoice drafts

Use repository interfaces so that JSON/in-memory storage can later be replaced by PostgreSQL and SQLAlchemy without rewriting AI or invoice-generation logic.

Include illustrative sample customers such as:

- Sharma Fabrics
- Patel Textiles
- Krishna Traders

Include illustrative sample products such as:

- Georgette
- Cotton
- Silk
- Polyester

Each product should support:

- Product ID
- Product name
- Unit
- Default price
- HSN field
- GST rate
- Aliases

Clearly mark all sample tax rates and business details as demonstration fixtures, not verified legal classifications.

Implement exact matching and alias matching first. Fuzzy matching can provide candidate suggestions, but never silently resolve ambiguous customer or product names.

## 7. Validation and invoice draft engine

After structured extraction:

1. Validate customer information.
2. Validate product information.
3. Validate quantity and rate.
4. Resolve missing fields using approved catalogue defaults where applicable.
5. Retrieve applicable tax information from the mock repository.
6. Identify unresolved fields.
7. Generate an invoice draft only when enough information exists to calculate it.
8. Return clarification questions when critical information is missing.

If a catalogue default price is used, clearly indicate that in the draft.

Reject invalid values such as negative quantities, negative prices, non-finite numerical values and malformed requests.

Do not generate a finalized invoice directly from AI extraction.

## 8. Deterministic billing engine

Use Python Decimal, not floating-point arithmetic.

Implement:

- Line-item taxable amount
- Multiple invoice items
- Tax-exclusive pricing
- CGST
- SGST
- IGST
- Invoice subtotal
- Total tax
- Final invoice amount
- Explicit currency rounding rules

For the MVP, support a simplified domestic GST calculation using verified fixture tax rates and explicitly supplied supply type.

Example fixture:

- Quantity: 50 metres
- Rate: ₹180
- Demonstration GST: 5%
- Intra-state supply

Expected output:

- Subtotal: ₹9,000
- CGST: ₹225
- SGST: ₹225
- IGST: ₹0
- Grand total: ₹9,450

Do not implement discounts, cess, complex place-of-supply determination or statutory e-invoicing in this phase.

Document these limitations.

## 9. Invoice confirmation system

Implement invoice draft states:

- INCOMPLETE
- PENDING_CONFIRMATION
- CONFIRMED
- CANCELLED

Every draft should have a unique identifier and revision number.

Support:

- Create draft
- Retrieve draft
- Correct draft information
- Recalculate totals after correction
- Confirm draft
- Cancel draft

A correction must invalidate confirmation of an earlier draft revision.

Repeated confirmation requests must not generate multiple invoice records or multiple invoice numbers.

Use appropriate synchronization for the in-memory prototype and document that durable transaction guarantees require database integration later.

Generate the final invoice only after explicit confirmation.

## 10. PDF generation

Use ReportLab to generate a professional, A4-sized demonstration invoice.

Include:

- Business name and address
- Business GSTIN field
- Customer information
- Customer GSTIN field where applicable
- Unique invoice number
- Invoice date
- Product table
- HSN field
- Quantity
- Unit
- Rate
- Taxable amount
- GST breakdown
- Grand total
- Amount in words
- Authorized signatory section

The PDF generator must consume validated invoice data.

Do not use an LLM to generate PDF contents or perform financial calculations.

Support multiple invoice items and page overflow.

Mark invoices as demonstration documents while using mock business and tax records.

## 11. API endpoints

Expose a minimal FastAPI interface:

GET /health

POST /api/v1/ai/classify

POST /api/v1/ai/extract

POST /api/v1/invoices/draft

GET /api/v1/invoices/draft/{draft_id}

PATCH /api/v1/invoices/draft/{draft_id}

POST /api/v1/invoices/draft/{draft_id}/confirm

POST /api/v1/invoices/draft/{draft_id}/cancel

GET /api/v1/invoices/{invoice_id}/pdf

POST /api/v1/process-text

The process-text endpoint should eventually connect intent classification, extraction, validation and draft creation through the intent router.

Return consistent structured error and clarification responses.

Use Swagger documentation for manual testing instead of building a frontend.

## 12. AI usage and cost monitoring

For every live LLM request, record available metadata:

- Model name
- Request latency
- Input tokens
- Output tokens
- Total tokens
- Estimated cost when pricing configuration is available
- Request success or failure

Do not fabricate token usage when a provider does not expose it.

Avoid unnecessary LLM calls.

Use deterministic templates for simple confirmation, clarification and error messages where possible.

Keep conversational response generation separate from financial extraction at the interface level, but do not introduce a second paid LLM unless benchmarking demonstrates a benefit.

Avoid logging confidential business data and API keys.

## 13. Proposed folder structure

```text
voxledger/
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── api/
│   │   ├── core/
│   │   │   └── config.py
│   │   ├── schemas/
│   │   ├── ai/
│   │   │   ├── classifier.py
│   │   │   ├── extractor.py
│   │   │   ├── router.py
│   │   │   ├── prompts.py
│   │   │   └── providers/
│   │   ├── services/
│   │   │   ├── validation.py
│   │   │   ├── billing.py
│   │   │   ├── invoice.py
│   │   │   └── pdf_generator.py
│   │   ├── repositories/
│   │   └── data/
│   │       └── mock_catalogue.json
│   ├── tests/
│   └── requirements.txt
├── evaluation/
│   ├── datasets/
│   ├── evaluate_intent.py
│   ├── evaluate_extraction.py
│   └── results/
├── docs/
│   ├── architecture.md
│   ├── api_contract.md
│   └── integration_guide.md
├── .env.example
├── .gitignore
└── README.md
```

If the existing repository already has an agreed structure, adapt to it rather than unnecessarily replacing it.

## 14. Testing requirements

Create automated tests using Pytest.

Test intent classification, structured extraction, numerical expressions, multiple products, missing fields, ambiguous customer names, invalid financial values, GST calculations, draft corrections, confirmation, cancellation and PDF generation.

Separate deterministic unit tests from live LLM evaluation tests.

Mock LLM responses during standard automated tests so that they can run without API keys and without incurring costs.

Create an initial manually reviewable dataset containing at least 50 synthetic multilingual test sentences with expected intents and structured outputs.

Include:

- Gujarati examples
- Hindi examples
- English examples
- Romanized Gujarati
- Romanized Hindi
- Mixed-language sentences
- Multiple products
- Missing information
- Ambiguous requests
- Invalid values
- Unrelated conversation
- Prompt injection attempts

Clearly label synthetic samples and keep development samples separate from held-out evaluation samples.

Create evaluation scripts that report:

- Intent classification accuracy
- Per-intent precision, recall and F1-score
- Confusion matrix
- Customer extraction accuracy
- Product extraction accuracy
- Quantity exact-match accuracy
- Rate exact-match accuracy
- Complete invoice extraction accuracy
- Missing-field detection accuracy
- Average and p95 latency
- Token consumption where available

Do not fabricate evaluation results. If live API credentials are unavailable, report that live evaluation was not executed.

All deterministic financial tests must pass.

## 15. Development phases

Do not implement the entire project in one operation.

Follow this exact incremental sequence:

### Phase 1A — Foundation
Inspect the current repository, establish folder structure, configuration, schemas, mock repository interfaces, sample catalogue and initial tests.

### Phase 1B — Intent intelligence
Implement the intent classifier, intent router, prompt templates and classifier evaluation.

### Phase 1C — Structured extraction
Implement multilingual extraction, Pydantic validation, catalogue matching and missing-field handling.

### Phase 1D — Billing and invoice drafts
Implement deterministic financial calculations, invoice drafts, corrections, confirmation and cancellation.

### Phase 1E — PDF generation
Implement PDF generation using finalized invoice data.

### Phase 1F — End-to-end integration
Connect the modules through FastAPI, run regression tests and document the integration contract for other team members.

After each phase:

- Summarize what was implemented.
- List files created or modified.
- Explain how to run the functionality.
- Run relevant automated tests.
- Report actual test results.
- Report unresolved issues.
- Do not proceed to the next phase until I approve.

## 16. Your immediate task

Start with Phase 1A only.

First inspect the existing repository and development environment.

Then:

1. Identify existing files and potential conflicts.
2. Propose the implementation plan.
3. Create the necessary foundation and folder structure.
4. Implement Pydantic schemas and configuration.
5. Implement mock repository interfaces and sample catalogue.
6. Create a minimal FastAPI health endpoint.
7. Add initial automated tests.
8. Create README setup instructions.
9. Run tests and report actual results.

Do not implement live LLM integration, PDF generation, WhatsApp integration or a production database yet.

Do not push or merge changes into the main branch without my explicit approval.

Begin Phase 1A.