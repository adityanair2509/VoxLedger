# VoxLedger database design (proposal)

**Status:** proposed future architecture. Nothing here is wired into Phase 1.

**Not yet verified:** the repository and `PHASE1.md` were not available. Everything about existing code comes from the assignment brief. Check section 13 and the assumptions against the code before adopting this.

## 1. Project overview

VoxLedger is a WhatsApp-based, multilingual, voice-first business assistant for Indian small businesses, starting with textile wholesalers and distributors.

**Current implementation (per the brief):** Python 3.11+, FastAPI, Pydantic v2, a JSON mock catalogue, in-memory invoice drafts, `CatalogueRepository` (`get_business`, `get_customer`, `list_customers`, `get_product`, `list_products`), `DraftRepository` (`create`, `get`, `replace`), and 98 passing tests.

**Proposed:** a PostgreSQL database behind those same interfaces.

## 2. Database requirements

- Many businesses in one shared schema, isolated by `business_id`.
- Exact money arithmetic, and invoices that keep their historical values.
- Partial and full payments.
- WhatsApp conversations, messages and transcriptions.
- AI extraction results stored for audit, never trusted for financial figures.
- Financial history retained.

### Assumptions to confirm

1. Currency is INR only.
2. Money has 2 decimals, quantity 3. Each line's subtotal and tax are rounded half-up.
3. One tax rate per line. No CGST/SGST/IGST split, GSTIN, HSN code, discount or invoice round-off is modelled.
4. No advance payments, overpayments, credit notes or refunds. Voiding a payment only corrects a wrong entry.
5. The application supplies `invoice_number`. It is unique per business; the numbering format and gap rules are undecided.
6. One conversation per business and participant phone.
7. Users, logins and roles are out of scope. They are needed before real authorization can exist.
8. Existing mock IDs may be strings, so `external_ref` can hold them beside the UUID.

## 3. Technology comparison

| Criterion | PostgreSQL | MySQL (InnoDB) | MongoDB |
|---|---|---|---|
| Relational integrity | Foreign keys, checks, deferrable constraint triggers | Foreign keys and checks, no deferred checking | No foreign keys; the application enforces references |
| Transactions | ACID | ACID | Multi-document transactions on replica sets and sharded clusters |
| Money | Exact `NUMERIC` | Exact `DECIMAL` | `Decimal128`, type discipline left to the application |
| Joins | Strong | Good | `$lookup`, less natural for ledger queries |
| AI metadata | `JSONB` with GIN indexing | `JSON`, indexed through generated or multi-valued indexes | Native documents, its main strength |
| Scaling | Vertical, read replicas, partitioning | Similar | Built-in sharding |
| Multi-tenancy | Row-level security | No native row-level security | Query filters and roles |
| Python / FastAPI | SQLAlchemy, psycopg, asyncpg | SQLAlchemy, several drivers | PyMongo, ODMs |

## 4. Recommendation: PostgreSQL

Your preference holds up. The core data is a ledger of related records, where the database itself should reject a cross-tenant reference, a mismatched total or an overpayment. PostgreSQL does this with composite foreign keys, constraint triggers and row-level security, while `JSONB` covers the flexible extraction output.

MySQL would be workable but would push tenant isolation and deferred checks into the application. MongoDB would suit the message and extraction data but not the financial core, and two databases are not justified at this size.

## 5. Entities

| Table | Purpose |
|---|---|
| `businesses` | Tenant root |
| `customers`, `products` | Each business's buyers and catalogue |
| `conversations`, `messages` | WhatsApp history and transcriptions |
| `invoice_drafts`, `invoice_draft_items` | Editable, possibly incomplete invoices |
| `invoices`, `invoice_items` | Issued, immutable financial records |
| `payments` | Append-only payment ledger |
| `invoice_deliveries` | Send attempts and their status |
| `ai_extraction_records` | What the model produced, and whether it passed validation |

**Invoice statuses:** `issued` and `cancelled` are stored. `unpaid`, `partially_paid` and `paid` are derived in the `invoice_balances` view, so they cannot drift from the payments. Overdue is `balance_due > 0 AND due_date < current date in India`. Unissued invoices live in `invoice_drafts`.

## 6. Schema and data dictionary

Generated from the database created by `sql/001_schema.sql`. In the Key and index lists, composite keys include `business_id`.

### businesses

Tenant root. Archived with deleted_at, not deleted.

| Column | Type | Null | Default | Note |
|---|---|---|---|---|
| `id` | uuid | NOT NULL | `gen_random_uuid()` |  |
| `external_ref` | text | NULL |  | String ID used by the current mock data, if any |
| `name` | text | NOT NULL |  |  |
| `phone` | text | NULL |  |  |
| `created_at` | timestamp with time zone | NOT NULL | `now()` |  |
| `updated_at` | timestamp with time zone | NOT NULL | `now()` |  |
| `deleted_at` | timestamp with time zone | NULL |  |  |

**Primary key:** `PRIMARY KEY (id)`

**Unique:** `UNIQUE (external_ref)`

**Checks:** `CHECK ((btrim(name) <> ''::text))`

### customers

A business's buyers. Names and phones are deliberately not unique.

| Column | Type | Null | Default | Note |
|---|---|---|---|---|
| `id` | uuid | NOT NULL | `gen_random_uuid()` |  |
| `business_id` | uuid | NOT NULL |  |  |
| `external_ref` | text | NULL |  |  |
| `name` | text | NOT NULL |  |  |
| `phone` | text | NULL |  |  |
| `created_at` | timestamp with time zone | NOT NULL | `now()` |  |
| `updated_at` | timestamp with time zone | NOT NULL | `now()` |  |
| `deleted_at` | timestamp with time zone | NULL |  |  |

**Primary key:** `PRIMARY KEY (id)`

**Foreign keys:** `FOREIGN KEY (business_id) REFERENCES businesses(id) ON DELETE RESTRICT`

**Unique:** `UNIQUE (business_id, external_ref)`; `UNIQUE (business_id, id)`

**Checks:** `CHECK ((btrim(name) <> ''::text))`

**Other indexes:** `customers (business_id, lower(name)) WHERE (deleted_at IS NULL)`; `customers (business_id, phone)`

### products

Current catalogue. Invoice items keep their own copies of values.

| Column | Type | Null | Default | Note |
|---|---|---|---|---|
| `id` | uuid | NOT NULL | `gen_random_uuid()` |  |
| `business_id` | uuid | NOT NULL |  |  |
| `external_ref` | text | NULL |  |  |
| `sku` | text | NULL |  |  |
| `name` | text | NOT NULL |  |  |
| `unit` | text | NOT NULL |  |  |
| `unit_price` | numeric(14,2) | NULL |  |  |
| `tax_rate` | numeric(5,2) | NULL |  |  |
| `created_at` | timestamp with time zone | NOT NULL | `now()` |  |
| `updated_at` | timestamp with time zone | NOT NULL | `now()` |  |
| `deleted_at` | timestamp with time zone | NULL |  |  |

**Primary key:** `PRIMARY KEY (id)`

**Foreign keys:** `FOREIGN KEY (business_id) REFERENCES businesses(id) ON DELETE RESTRICT`

**Unique:** `UNIQUE (business_id, external_ref)`; `UNIQUE (business_id, id)`

**Checks:** `CHECK ((btrim(name) <> ''::text))`; `CHECK (((tax_rate >= (0)::numeric) AND (tax_rate <= (100)::numeric)))`; `CHECK ((unit_price >= (0)::numeric))`

**Other indexes:** `products (business_id, sku) WHERE (sku IS NOT NULL)` (unique); `products (business_id, lower(name)) WHERE (deleted_at IS NULL)`

### conversations

One WhatsApp thread per business and participant phone.

| Column | Type | Null | Default | Note |
|---|---|---|---|---|
| `id` | uuid | NOT NULL | `gen_random_uuid()` |  |
| `business_id` | uuid | NOT NULL |  |  |
| `customer_id` | uuid | NULL |  |  |
| `participant_phone` | text | NOT NULL |  |  |
| `created_at` | timestamp with time zone | NOT NULL | `now()` |  |
| `updated_at` | timestamp with time zone | NOT NULL | `now()` |  |

**Primary key:** `PRIMARY KEY (id)`

**Foreign keys:** `FOREIGN KEY (business_id, customer_id) REFERENCES customers(business_id, id)`; `FOREIGN KEY (business_id) REFERENCES businesses(id) ON DELETE RESTRICT`

**Unique:** `UNIQUE (business_id, id)`; `UNIQUE (business_id, participant_phone)`

**Other indexes:** `conversations (business_id, customer_id)`

### messages

| Column | Type | Null | Default | Note |
|---|---|---|---|---|
| `id` | uuid | NOT NULL | `gen_random_uuid()` |  |
| `business_id` | uuid | NOT NULL |  |  |
| `conversation_id` | uuid | NOT NULL |  |  |
| `whatsapp_message_id` | text | NULL |  | Unique per business so webhook retries are not stored twice |
| `direction` | text | NOT NULL |  |  |
| `sender_phone` | text | NOT NULL |  |  |
| `message_type` | text | NOT NULL |  |  |
| `body` | text | NULL |  |  |
| `media_ref` | text | NULL |  |  |
| `transcription` | text | NULL |  |  |
| `language_code` | text | NULL |  |  |
| `sent_at` | timestamp with time zone | NOT NULL |  |  |
| `created_at` | timestamp with time zone | NOT NULL | `now()` |  |

**Primary key:** `PRIMARY KEY (id)`

**Foreign keys:** `FOREIGN KEY (business_id, conversation_id) REFERENCES conversations(business_id, id)`

**Unique:** `UNIQUE (business_id, id)`; `UNIQUE (business_id, whatsapp_message_id)`

**Checks:** `CHECK ((direction = ANY (ARRAY['inbound'::text, 'outbound'::text])))`; `CHECK ((message_type = ANY (ARRAY['text'::text, 'audio'::text, 'image'::text, 'document'::text, 'other'::text])))`

**Other indexes:** `messages (business_id, conversation_id, sent_at)`

### invoice_drafts

Editable and possibly incomplete. Not a financial record.

| Column | Type | Null | Default | Note |
|---|---|---|---|---|
| `id` | uuid | NOT NULL | `gen_random_uuid()` |  |
| `business_id` | uuid | NOT NULL |  |  |
| `external_ref` | text | NULL |  |  |
| `customer_id` | uuid | NULL |  |  |
| `conversation_id` | uuid | NULL |  |  |
| `status` | text | NOT NULL | `'open'::text` |  |
| `version` | integer | NOT NULL | `1` | Optimistic lock for replace() |
| `created_at` | timestamp with time zone | NOT NULL | `now()` |  |
| `updated_at` | timestamp with time zone | NOT NULL | `now()` |  |

**Primary key:** `PRIMARY KEY (id)`

**Foreign keys:** `FOREIGN KEY (business_id, conversation_id) REFERENCES conversations(business_id, id)`; `FOREIGN KEY (business_id, customer_id) REFERENCES customers(business_id, id)`; `FOREIGN KEY (business_id) REFERENCES businesses(id) ON DELETE RESTRICT`

**Unique:** `UNIQUE (business_id, external_ref)`; `UNIQUE (business_id, id)`

**Checks:** `CHECK ((status = ANY (ARRAY['open'::text, 'confirmed'::text, 'discarded'::text])))`; `CHECK ((version > 0))`

**Other indexes:** `invoice_drafts (business_id, updated_at DESC) WHERE (status = 'open'::text)`; `invoice_drafts (business_id, customer_id)`

### invoice_draft_items

| Column | Type | Null | Default | Note |
|---|---|---|---|---|
| `id` | uuid | NOT NULL | `gen_random_uuid()` |  |
| `business_id` | uuid | NOT NULL |  |  |
| `draft_id` | uuid | NOT NULL |  |  |
| `line_no` | integer | NOT NULL |  |  |
| `product_id` | uuid | NULL |  |  |
| `description` | text | NULL |  |  |
| `quantity` | numeric(14,3) | NULL |  |  |
| `unit` | text | NULL |  |  |
| `unit_price` | numeric(14,2) | NULL |  |  |
| `tax_rate` | numeric(5,2) | NULL |  |  |

**Primary key:** `PRIMARY KEY (id)`

**Foreign keys:** `FOREIGN KEY (business_id, draft_id) REFERENCES invoice_drafts(business_id, id) ON DELETE CASCADE`; `FOREIGN KEY (business_id, product_id) REFERENCES products(business_id, id)`

**Unique:** `UNIQUE (business_id, draft_id, line_no)`

**Checks:** `CHECK ((line_no > 0))`; `CHECK ((quantity > (0)::numeric))`; `CHECK (((tax_rate >= (0)::numeric) AND (tax_rate <= (100)::numeric)))`; `CHECK ((unit_price >= (0)::numeric))`

**Other indexes:** `invoice_draft_items (business_id, product_id)`

### invoices

Issued documents. Financial fields are immutable; correct by cancelling and reissuing.

| Column | Type | Null | Default | Note |
|---|---|---|---|---|
| `id` | uuid | NOT NULL | `gen_random_uuid()` |  |
| `business_id` | uuid | NOT NULL |  |  |
| `customer_id` | uuid | NOT NULL |  |  |
| `draft_id` | uuid | NULL |  | Unique, so one draft cannot become two invoices |
| `invoice_number` | text | NOT NULL |  |  |
| `customer_name` | text | NOT NULL |  |  |
| `status` | text | NOT NULL | `'issued'::text` |  |
| `currency` | character(3) | NOT NULL | `'INR'::bpchar` |  |
| `issue_date` | date | NOT NULL | `((now() AT TIME ZONE 'Asia/Kolkata'::text))::date` |  |
| `due_date` | date | NULL |  |  |
| `subtotal` | numeric(14,2) | NOT NULL |  |  |
| `tax_total` | numeric(14,2) | NOT NULL |  |  |
| `total` | numeric(14,2) | NOT NULL |  |  |
| `item_count` | integer | NOT NULL |  |  |
| `cancelled_at` | timestamp with time zone | NULL |  |  |
| `cancellation_reason` | text | NULL |  |  |
| `created_at` | timestamp with time zone | NOT NULL | `now()` |  |
| `updated_at` | timestamp with time zone | NOT NULL | `now()` |  |

**Primary key:** `PRIMARY KEY (id)`

**Foreign keys:** `FOREIGN KEY (business_id, customer_id) REFERENCES customers(business_id, id)`; `FOREIGN KEY (business_id, draft_id) REFERENCES invoice_drafts(business_id, id)`; `FOREIGN KEY (business_id) REFERENCES businesses(id) ON DELETE RESTRICT`

**Unique:** `UNIQUE (business_id, draft_id)`; `UNIQUE (business_id, id)`; `UNIQUE (business_id, invoice_number)`

**Checks:** `CHECK ((total = (subtotal + tax_total)))`; `CHECK ((due_date >= issue_date))`; `CHECK (((status = 'cancelled'::text) = (cancelled_at IS NOT NULL)))`; `CHECK ((currency = 'INR'::bpchar))`; `CHECK ((item_count > 0))`; `CHECK ((status = ANY (ARRAY['issued'::text, 'cancelled'::text])))`; `CHECK ((subtotal >= (0)::numeric))`; `CHECK ((tax_total >= (0)::numeric))`; `CHECK ((total >= (0)::numeric))`

**Other indexes:** `invoices (business_id, customer_id, issue_date DESC)`; `invoices (business_id, issue_date DESC)`

### invoice_items

Historical snapshot of each line. Never updated or deleted.

| Column | Type | Null | Default | Note |
|---|---|---|---|---|
| `id` | uuid | NOT NULL | `gen_random_uuid()` |  |
| `business_id` | uuid | NOT NULL |  |  |
| `invoice_id` | uuid | NOT NULL |  |  |
| `line_no` | integer | NOT NULL |  |  |
| `product_id` | uuid | NULL |  |  |
| `description` | text | NOT NULL |  |  |
| `quantity` | numeric(14,3) | NOT NULL |  |  |
| `unit` | text | NOT NULL |  |  |
| `unit_price` | numeric(14,2) | NOT NULL |  |  |
| `tax_rate` | numeric(5,2) | NOT NULL |  |  |
| `line_subtotal` | numeric(14,2) | NOT NULL |  |  |
| `tax_amount` | numeric(14,2) | NOT NULL |  |  |
| `line_total` | numeric(14,2) | NOT NULL |  |  |

**Primary key:** `PRIMARY KEY (id)`

**Foreign keys:** `FOREIGN KEY (business_id, invoice_id) REFERENCES invoices(business_id, id)`; `FOREIGN KEY (business_id, product_id) REFERENCES products(business_id, id)`

**Unique:** `UNIQUE (business_id, invoice_id, line_no)`

**Checks:** `CHECK ((line_subtotal = round((quantity * unit_price), 2)))`; `CHECK ((tax_amount = round(((line_subtotal * tax_rate) / (100)::numeric), 2)))`; `CHECK ((line_total = (line_subtotal + tax_amount)))`; `CHECK ((line_no > 0))`; `CHECK ((quantity > (0)::numeric))`; `CHECK (((tax_rate >= (0)::numeric) AND (tax_rate <= (100)::numeric)))`; `CHECK ((unit_price >= (0)::numeric))`

**Other indexes:** `invoice_items (business_id, product_id)`

### payments

Append-only ledger. A mistake is voided, never deleted.

| Column | Type | Null | Default | Note |
|---|---|---|---|---|
| `id` | uuid | NOT NULL | `gen_random_uuid()` |  |
| `business_id` | uuid | NOT NULL |  |  |
| `invoice_id` | uuid | NOT NULL |  |  |
| `amount` | numeric(14,2) | NOT NULL |  |  |
| `method` | text | NOT NULL |  |  |
| `reference` | text | NULL |  |  |
| `idempotency_key` | text | NOT NULL |  |  |
| `status` | text | NOT NULL | `'recorded'::text` |  |
| `paid_at` | timestamp with time zone | NOT NULL |  |  |
| `voided_at` | timestamp with time zone | NULL |  |  |
| `void_reason` | text | NULL |  |  |
| `created_at` | timestamp with time zone | NOT NULL | `now()` |  |

**Primary key:** `PRIMARY KEY (id)`

**Foreign keys:** `FOREIGN KEY (business_id, invoice_id) REFERENCES invoices(business_id, id)`

**Unique:** `UNIQUE (business_id, idempotency_key)`

**Checks:** `CHECK ((amount > (0)::numeric))`; `CHECK (((status = 'voided'::text) = (voided_at IS NOT NULL)))`; `CHECK ((method = ANY (ARRAY['cash'::text, 'upi'::text, 'bank_transfer'::text, 'cheque'::text, 'other'::text])))`; `CHECK ((status = ANY (ARRAY['recorded'::text, 'voided'::text])))`

**Other indexes:** `payments (business_id, invoice_id)`

### invoice_deliveries

One row per send attempt.

| Column | Type | Null | Default | Note |
|---|---|---|---|---|
| `id` | uuid | NOT NULL | `gen_random_uuid()` |  |
| `business_id` | uuid | NOT NULL |  |  |
| `invoice_id` | uuid | NOT NULL |  |  |
| `channel` | text | NOT NULL | `'whatsapp'::text` |  |
| `recipient` | text | NOT NULL |  |  |
| `status` | text | NOT NULL | `'pending'::text` |  |
| `provider_message_id` | text | NULL |  |  |
| `error_detail` | text | NULL |  |  |
| `created_at` | timestamp with time zone | NOT NULL | `now()` |  |
| `updated_at` | timestamp with time zone | NOT NULL | `now()` |  |

**Primary key:** `PRIMARY KEY (id)`

**Foreign keys:** `FOREIGN KEY (business_id, invoice_id) REFERENCES invoices(business_id, id)`

**Unique:** `UNIQUE (business_id, provider_message_id)`

**Checks:** `CHECK ((channel = ANY (ARRAY['whatsapp'::text, 'email'::text])))`; `CHECK ((status = ANY (ARRAY['pending'::text, 'sent'::text, 'delivered'::text, 'read'::text, 'failed'::text])))`

**Other indexes:** `invoice_deliveries (business_id, invoice_id)`; `invoice_deliveries (created_at) WHERE (status = 'pending'::text)`

### ai_extraction_records

Audit of AI output. Never a source for invoice totals without deterministic validation.

| Column | Type | Null | Default | Note |
|---|---|---|---|---|
| `id` | uuid | NOT NULL | `gen_random_uuid()` |  |
| `business_id` | uuid | NOT NULL |  |  |
| `message_id` | uuid | NOT NULL |  |  |
| `draft_id` | uuid | NULL |  |  |
| `model_name` | text | NOT NULL |  |  |
| `schema_version` | text | NOT NULL |  |  |
| `extracted_data` | jsonb | NOT NULL |  |  |
| `confidence` | numeric(5,4) | NULL |  |  |
| `validation_status` | text | NOT NULL | `'pending'::text` |  |
| `validation_errors` | jsonb | NULL |  |  |
| `created_at` | timestamp with time zone | NOT NULL | `now()` |  |

**Primary key:** `PRIMARY KEY (id)`

**Foreign keys:** `FOREIGN KEY (business_id, draft_id) REFERENCES invoice_drafts(business_id, id) ON DELETE RESTRICT`; `FOREIGN KEY (business_id, message_id) REFERENCES messages(business_id, id)`

**Checks:** `CHECK (((confidence >= (0)::numeric) AND (confidence <= (1)::numeric)))`; `CHECK ((jsonb_typeof(extracted_data) = 'object'::text))`; `CHECK ((validation_status = ANY (ARRAY['pending'::text, 'passed'::text, 'failed'::text])))`

**Other indexes:** `ai_extraction_records (business_id, message_id)`; `ai_extraction_records (business_id, draft_id)`

## 7. Relationships

- **Ownership:** every table except `businesses` carries `business_id`.
- **Tenant boundary:** child tables reference parents on `(business_id, id)`, so a row cannot point into another business.
- **One-to-many:** customer → invoices, invoice → items, payments and deliveries, conversation → messages, draft → draft items, message → extraction records.
- **One-to-one (optional):** draft → invoice. A draft becomes at most one invoice.
- **Optional links:** a conversation or draft may not yet have a known customer, and a free-text line may have no product.

## 8. ER diagram

Keys only; section 6 has all columns. Tables without a direct line to `businesses` belong to it through their parent's composite key.

```mermaid
erDiagram
    businesses ||--o{ customers : owns
    businesses ||--o{ products : owns
    businesses ||--o{ conversations : owns
    businesses ||--o{ invoice_drafts : owns
    businesses ||--o{ invoices : owns
    customers |o--o{ conversations : "takes part in"
    customers |o--o{ invoice_drafts : "drafted for"
    customers ||--o{ invoices : "billed by"
    conversations ||--o{ messages : contains
    conversations |o--o{ invoice_drafts : "gives rise to"
    invoice_drafts ||--o{ invoice_draft_items : contains
    invoice_drafts |o--o| invoices : "confirmed as"
    products |o--o{ invoice_draft_items : "referenced by"
    invoices ||--|{ invoice_items : contains
    products |o--o{ invoice_items : "referenced by"
    invoices ||--o{ payments : receives
    invoices ||--o{ invoice_deliveries : "sent through"
    messages ||--o{ ai_extraction_records : "analysed in"
    invoice_drafts |o--o{ ai_extraction_records : informs
    businesses { uuid id PK }
    customers { uuid id PK
        uuid business_id FK }
    products { uuid id PK
        uuid business_id FK }
    conversations { uuid id PK
        uuid business_id FK
        uuid customer_id FK }
    messages { uuid id PK
        uuid conversation_id FK }
    invoice_drafts { uuid id PK
        uuid customer_id FK
        uuid conversation_id FK }
    invoice_draft_items { uuid id PK
        uuid draft_id FK
        uuid product_id FK }
    invoices { uuid id PK
        uuid customer_id FK
        uuid draft_id FK }
    invoice_items { uuid id PK
        uuid invoice_id FK
        uuid product_id FK }
    payments { uuid id PK
        uuid invoice_id FK }
    invoice_deliveries { uuid id PK
        uuid invoice_id FK }
    ai_extraction_records { uuid id PK
        uuid message_id FK
        uuid draft_id FK }
```

## 9. SQL implementation

| File | Contents |
|---|---|
| `sql/001_schema.sql` | Tables, constraints, indexes, triggers, balance view |
| `sql/002_row_level_security.sql` | Optional tenant policies |
| `sql/003_tests.sql` | Rolled-back checks, for a scratch database only |

Requires PostgreSQL 15+; tested on 16. These are initial-setup scripts, not repeatable migrations.

## 10. Indexing and performance

Indexes follow expected queries: customer and product lookup by name, message threads by time, invoices by customer and date, open drafts and pending deliveries. Unique constraints cover webhook and payment retries. The lower-case name indexes help exact and prefix-style matching only if queries are written to suit them (prefix search may need `text_pattern_ops`); fuzzy multilingual matching would need separate work, such as `pg_trgm`. No GIN index is added on `extracted_data` because no query needs it yet. Check real query plans before adding more.

## 11. Data integrity and security

**The database enforces:** tenant-consistent references, per-line arithmetic, header totals and line count at commit, immutable issued items and amounts, no overpayment (including concurrent payments), append-only payments, and no cancellation while payments are recorded.

**The application must still:** calculate with `Decimal` and `ROUND_HALF_UP` (Python's default is half-even, which would fail the checks on some values), create the invoice and its items in one transaction, require user confirmation before issuing, and set `validation_status` from deterministic code.

**AI path:** extraction → draft → deterministic validation → confirmation → invoice. Take prices and tax rates from the catalogue or an explicit user override, never silently from model output.

**Deletion:** businesses, customers and products are archived with `deleted_at`. Invoices and payments cannot be deleted. Only draft items cascade.

**Operations:** use a non-owner application role without `TRUNCATE`, TLS, encrypted and restore-tested backups, and keep phone numbers and message text out of logs. Retention periods need legal or accounting advice.

## 12. Multi-tenancy

A shared schema with three layers: authorization decides which business the caller may act for, every query filters on `business_id`, and row-level security catches a missed filter. Take the business from the authenticated user or a verified WhatsApp number mapping, never from a request body or AI output. The number mapping is not modelled yet. Superusers bypass row-level security.

## 13. Integration with the existing architecture

Add PostgreSQL implementations of the two interfaces and choose between mock and database by configuration. The AI module keeps calling the interfaces.

Suggested stack, **not to be installed without approval**: SQLAlchemy 2.x (database access), psycopg 3 (driver) and Alembic (migrations).

Illustrative only, since the real method signatures were not seen:

```python
class PostgresCatalogueRepository:  # implements CatalogueRepository
    def __init__(self, session_factory, business_id):
        self._sessions = session_factory
        self._business_id = business_id

    def get_product(self, product_id):
        with self._sessions.begin() as s:
            s.execute(text("SELECT set_config('app.business_id', :b, true)"),
                      {"b": str(self._business_id)})
            row = s.scalar(select(ProductRow).where(
                ProductRow.business_id == self._business_id,
                ProductRow.id == product_id,
                ProductRow.deleted_at.is_(None)))
            return to_schema(row) if row else None
```

Binding the tenant in the constructor avoids changing method signatures. `replace()` should update the draft only where `version` matches, then rewrite its items in the same transaction.

Before writing the adapter, check: ID types, whether methods are sync or async, the existing draft fields and statuses (the draft tables may need columns added), units, rounding, and not-found behaviour. Run the same contract tests against mock and PostgreSQL, keeping the existing tests unchanged.

Invoices, payments, messages and deliveries have no repository interface yet. Those would be new, approved work.

## 14. Future scalability

Add as needed: users and roles, GST detail, credit notes and refunds, per-business invoice number sequences, a delivery job queue, read replicas, and time partitioning of messages and extraction records.
