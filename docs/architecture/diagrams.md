# Architecture diagrams

> Phase 2A reconciliation: these Mermaid sources describe historical proposals, not a complete approved identity/profile architecture. Google-only identity edges and entity relationships omit the approved mobile verification and public-age requirements. Refer to the [decision register](../governance/decision-register.md); do not implement affected flows until reviewed replacements exist.

Mermaid sources are embedded here for review; a compatible Markdown renderer is needed to render them.

## System context

```mermaid
flowchart LR
    person[Host or companion] --> android[Day Android app]
    android -->|HTTPS JSON and Day access token| api[Day FastAPI service]
    android -->|Credential Manager sign-in| google[Google Identity]
    api -->|Verify signed ID token and cached public keys| google
    api -->|Transactions| postgres[(PostgreSQL)]
    curator[Future authorized catalog operator] -.->|Curated reference data process TBD| postgres
```

## Containers and trust boundaries

```mermaid
flowchart TB
    subgraph device[Untrusted client device]
        compose[Compose and ViewModels]
        usecases[Domain use cases]
        adapters[Repository and credential adapters]
        cache[(Public local cache)]
        compose --> usecases --> adapters
        adapters --> cache
    end
    subgraph edge[Public edge]
        tls[TLS ingress and rate limits]
    end
    subgraph private[Private service network]
        api[FastAPI transport]
        app[Application use cases and policies]
        ports[Domain and repository ports]
        dbadapter[PostgreSQL adapters and unit of work]
        db[(Managed PostgreSQL)]
        api --> app --> ports
        dbadapter -.implements.-> ports
        app --> dbadapter --> db
    end
    adapters -->|HTTPS| tls --> api
```

## Android dependency direction

```mermaid
flowchart LR
    root[App composition root] --> presentation[Compose presentation and ViewModel]
    root --> data[Data repository implementations]
    presentation --> domain[Framework-free domain and repository ports]
    data --> domain
    data --> network[HTTP and Credential Manager adapters]
    data --> room[Public Room cache]
```

## Historical Google sign-in proposal — incomplete

This sequence is retained for Phase 1 traceability. Its direct Google-exchange-to-session result must not be implemented as full-access onboarding: mandatory mobile verification applies to Google users, and adult eligibility assurance is unresolved (D-020–D-022). A replacement diagram awaits reviewed identity design; this document does not invent new OTP endpoints or verification steps.

```mermaid
sequenceDiagram
    actor User
    participant Android
    participant Google
    participant API
    participant DB as PostgreSQL
    Android->>API: POST /v1/auth/challenges
    API->>DB: Store nonce digest and five-minute expiry
    API-->>Android: challenge_id and nonce
    User->>Android: Choose Google account
    Android->>Google: Credential Manager request with nonce
    Google-->>Android: Signed Google ID token
    Android->>API: POST /v1/auth/google (token, challenge_id)
    API->>Google: Fetch or reuse trusted Google public keys
    API->>API: Verify signature, issuer, audience, expiry, nonce
    API->>DB: Lock challenge; find/create identity; create session atomically
    DB-->>API: Commit
    API-->>Android: Day access and refresh credentials
```

## Competing approvals

```mermaid
sequenceDiagram
    participant HostA as Host request A
    participant HostB as Host request B
    participant API
    participant DB as PostgreSQL
    HostA->>API: Approve pending guest A
    HostB->>API: Approve pending guest B
    API->>DB: A locks plan, then request A
    API->>DB: B waits for same plan lock
    API->>DB: A sees one space, approves, commits
    API-->>HostA: 200 approved
    API->>DB: B acquires lock, checks current time and count
    DB-->>API: Zero spaces remain
    API-->>HostB: 409 PLAN_FULL
```

## Request lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending: Guest submits
    pending --> approved: Host approves with capacity
    pending --> declined: Host declines
    pending --> withdrawn: Guest withdraws
    approved --> withdrawn: Guest withdraws
    declined --> [*]
    withdrawn --> [*]
    note right of approved
      Approved counts as one companion.
      Cancellation or start freezes transitions.
    end note
```

## Data relationships

```mermaid
erDiagram
    USERS ||--o{ GOOGLE_IDENTITIES : authenticates
    USERS ||--o{ SESSIONS : owns
    SESSIONS ||--o{ REFRESH_CREDENTIALS : rotates
    USERS ||--o{ PLANS : hosts
    MOVIES ||--o{ PLANS : selects
    THEATRES ||--o{ PLANS : locates
    PLANS ||--o{ JOIN_REQUESTS : receives
    USERS ||--o{ JOIN_REQUESTS : submits
    PLANS ||--o{ MESSAGES : contains
    USERS ||--o{ MESSAGES : authors
    USERS ||--o{ IDEMPOTENCY_RECORDS : scopes
    USERS ||--o{ AUDIT_EVENTS : acts
```
