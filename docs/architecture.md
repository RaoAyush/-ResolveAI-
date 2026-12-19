# Architecture

~~~mermaid
flowchart TD
  UI[React and TanStack Query] --> API[FastAPI]
  API --> Auth[JWT session and role checks]
  Auth --> Graph[LangGraph classifier]
  Graph --> Read[Owned orders and tickets]
  Graph --> Policy[Published policy retrieval]
  Graph --> Proposal[Typed intent and proposal]
  Graph --> Review[Human review or clarification]
  Policy --> PG[(PostgreSQL and pgvector)]
  Read --> PG
  Proposal --> Rules[Deterministic checks]
  Rules --> PG
  Review --> PG
  API --> Jobs[Redis and Celery]
  Jobs --> PG
~~~

The modular monolith uses SQLAlchemy sessions and parameterized SQL. Server sessions resolve tenant, role and account status. The UI holds a short-lived JWT in memory. The scoped refresh cookie rotates on use. Reuse invalidates its family. Separate browser profiles avoid demo users sharing a refresh cookie.

## Routing and data ownership

The chat service checks the owner and human lock before planning, looks up repeated message IDs, releases the database transaction and runs the graph. Risk patterns override model suggestions. The model cannot run SQL, invoke an arbitrary operation or set the customer ID. One graph branch serves a request. Ambiguous requests are clarified, and mixed sensitive requests go to review. A short read-only follow-up can use a single unambiguous recent reference. The conversation row is locked again before saving both messages, the response receipt and audit events. Concurrent requests can repeat planning but only one turn is stored for a given client ID.

Policy ingestion runs synchronously with a bounded parser subprocess. The upload is stored privately under a generated key. Drafts become searchable only after publication. SQL filters the tenant, visibility, active version, model configuration and vector dimensions. Matching uses English full-text search, title matches and cosine distance. Source snapshots survive later retirement. Current live generation is extractive and requires the model to return a quote present in the selected chunk. Matching a quote cannot prove that it answers the question.

~~~mermaid
sequenceDiagram
  participant C as Customer
  participant S as Service
  participant D as Database
  participant A as Assigned agent
  C->>S: Request a change
  S->>D: Validate ownership and save immutable proposal
  alt Safe change
    C->>S: Confirm exact payload hash
  else Human review
    A->>S: Claim case and approve with reason
    A->>S: Execute simulation explicitly
  end
  S->>D: Lock and recheck facts, rules, identity and expiry
  D-->>S: Atomic result and audit receipt
  S-->>C: Status through authenticated polling
~~~

## Data relationships

~~~mermaid
erDiagram
  TENANTS ||--o{ USERS : contains
  USERS ||--o{ ORDERS : owns
  USERS ||--o{ CONVERSATIONS : starts
  CONVERSATIONS ||--o{ MESSAGES : stores
  CONVERSATIONS ||--o{ TICKETS : escalates
  CONVERSATIONS ||--o{ ACTIONS : proposes
  TICKETS o|--o{ ACTIONS : reviews
  ACTIONS ||--o{ APPROVAL_EVENTS : records
  TICKETS ||--o{ FEEDBACK : receives
  TENANTS ||--o{ DOCUMENTS : controls
  DOCUMENTS ||--o{ DOCUMENT_VERSIONS : versions
  DOCUMENT_VERSIONS ||--o{ DOCUMENT_CHUNKS : indexes
  MESSAGES ||--o{ MESSAGE_CITATIONS : cites
~~~

Business data lives in PostgreSQL. Redis provides rate windows, the provider request budget and the Celery broker. Evaluation runs and individual results are persisted, including failures. The browser polls authorized REST endpoints. No open WebSocket channel exists.
