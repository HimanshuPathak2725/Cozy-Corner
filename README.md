# Cozy Corner

> **A local-first AI research workspace for conversations, documents, tools, and long-running AI tasks.**

Cozy Corner is an AI-native desktop research environment designed around a simple principle:

> **The research workspace is the product not the prompt box.**

The system is being built with explicit boundaries between the desktop UI, application state, persistence, document ingestion and retrieval, context management, AI providers, tool execution, and background workers.

The focus is not on wrapping an LLM API in a chat interface. The focus is on building a **predictable, inspectable, and recoverable AI application** where context selection, workspace isolation, task execution, and persistence are treated as core engineering problems.

---

## Why Cozy Corner?

Research workflows quickly become difficult when conversations, documents, notes, model calls, and long-running jobs are handled as unrelated UI features.

Cozy Corner models them as one isolated **workspace**.

Each workspace owns its own:

- conversations and messages
- imported documents
- notes
- AI provider/model configuration
- background tasks
- task results
- activity history

A workspace should remain independent from every other workspace, and changing the current UI view must never implicitly terminate or corrupt work happening elsewhere.

---

## Core Engineering Principles

| Principle | Design response |
|---|---|
| **Workspace isolation** | Every workspace-owned operation carries an explicit `workspace_id` and is enforced at application, persistence, retrieval, and tool boundaries. |
| **Provider independence** | AI vendors are accessed through a normalized provider interface and replaceable adapters. |
| **Deliberate context** | Model requests are assembled through a dedicated context subsystem with explicit priorities, token budgets, degradation rules, and provenance. |
| **Responsive execution** | Streaming generations and background jobs execute outside the renderer lifecycle. |
| **Durable local state** | SQLite is the local source of truth for application state, task state, results, and recovery metadata. |
| **Safe tools** | Tools are independently defined, schema-validated, permission-scoped, and provider-neutral. |
| **Predictable recovery** | Startup explicitly detects stale work and applies a documented recovery policy instead of silently losing or duplicating tasks. |
| **Honest boundaries** | Frameworks are infrastructure; business rules remain independent of React, FastAPI, provider SDKs, and desktop-shell internals. |

---

## Current Scope

The repository is currently in the **architecture and implementation foundation stage**.

The architectural contracts are defined first so the implementation does not gradually collapse into framework-specific logic.

### Documentation

- [`ARCHITECTURE.md`](./ARCHITECTURE.md) — system boundaries, dependency direction, workspace isolation, request flows, concurrency, cancellation, persistence, recovery, and security.
- [`TECH_STACK.md`](./TECH_STACK.md) — technology choices and trade-offs, including Next.js, FastAPI, Electron, SQLite, local workers, latency, and resilience.
- [`CONTEXT_STRATEGY.md`](./CONTEXT_STRATEGY.md) — context selection, token budgeting, prioritization, degradation, provenance, and scaling strategy.

The implementation is expected to follow these contracts rather than allowing framework APIs to define the architecture accidentally.

---

## High-Level Architecture

```mermaid
flowchart TB

    subgraph Desktop["Desktop Application"]
        Renderer["Next.js + React Renderer"]
        State["UI State / Query Cache"]
        Bridge["Controlled Desktop Bridge"]
        Main["Electron Main Process"]
    end

    subgraph Backend["Local Python Service"]
        API["FastAPI"]
        App["Application / Use Cases"]
        Context["Context Engine"]
        Retrieval["Document Retrieval"]
        Tools["Tool Registry"]
        Tasks["Task Manager + Workers"]
        Providers["AI Provider Adapters"]
    end

    subgraph Data["Local Data"]
        DB[("SQLite")]
        Files[("Workspace File Store")]
        Secrets["OS Secret Store"]
    end

    Renderer --> State
    State --> Bridge
    Bridge --> Main
    Main --> API

    API --> App
    App --> Context
    App --> Retrieval
    App --> Tools
    App --> Tasks
    App --> Providers

    Context --> Retrieval
    Tasks --> Context
    Tasks --> Retrieval
    Tasks --> Providers

    Tools --> Retrieval
    Tools --> DB

    Retrieval --> DB
    Retrieval --> Files

    Tasks --> DB
    App --> DB

    Providers --> Secrets
````

### Boundary rule

The renderer must **not** directly know about:

* SQL or database drivers
* AI provider SDKs
* document parsers
* worker internals
* operating-system secret APIs
* provider-specific tool-calling formats

Likewise:

* provider adapters do not decide which context is relevant;
* tools do not contain provider-specific execution logic;
* workers do not own UI state;
* HTTP routes do not contain raw persistence/orchestration logic;
* imported document text is treated as untrusted data.

---

# Primary User Workflow

The intended workflow is:

```text
Create / Open Workspace
        │
        ▼
Import Document
        │
        ▼
Validate → Parse → Normalize → Chunk → Index
        │
        ▼
Start Conversation
        │
        ▼
Retrieve Relevant Workspace Context
        │
        ▼
Rank → Budget → Attach Provenance
        │
        ▼
Provider Adapter
        │
        ▼
Streaming Response
        │
        ▼
Persist Final Result
        │
        ├───────────────┐
        ▼               ▼
   Continue Chat    Start Background Task
                        │
                        ▼
                 Queued → Running
                        │
              ┌─────────┼─────────┐
              ▼         ▼         ▼
          Completed   Failed   Cancelled
```

The UI should remain usable throughout this process.

Switching conversations, opening another workspace, or minimizing the application must not implicitly destroy active work.

---

# Context Management

Context management is one of the central architectural concerns of Cozy Corner.

The system must **not** blindly concatenate the entire conversation, all notes, every document chunk, and every available metadata record into every model request.

Instead, before each model call, the application constructs an explicit `ContextPackage`.

Conceptually:

```text
Candidate Context
       │
       ▼
Workspace Scope Filter
       │
       ▼
Priority / Relevance Scoring
       │
       ▼
Token Budget Allocation
       │
       ▼
De-duplication
       │
       ▼
ContextPackage
       │
       ▼
Provider Adapter
```

### Inputs considered

The context subsystem may consider:

1. system instructions
2. workspace instructions
3. conversation-specific instructions
4. the current user request
5. explicitly pinned or selected information
6. recent conversation messages
7. earlier conversation summaries
8. user notes
9. relevant document excerpts
10. model context limits
11. reserved output budget
12. a safety margin

### Budget invariant

The basic budget model is:

```text
input_budget =
    model_context_limit
    - reserved_output_budget
    - safety_margin
```

The implementation should never silently consume the reserved output budget with input context.

### Priority

Higher-value context is preferred over lower-value context.

A candidate can be scored using signals such as:

```text
priority =
    source_class_weight
  + explicit_selection_bonus
  + recency_score
  + retrieval_relevance
  + pin_bonus
  - redundancy_penalty
  - size_penalty
```

The individual score components should remain inspectable so it is possible to answer:

> Why was this context selected while another piece was excluded?

### Degradation

When the budget is exceeded, the system should degrade lower-value context first.

Typical order:

```text
1. remove unnecessary metadata
2. remove redundant retrieval hits
3. remove low-priority notes
4. replace old conversation ranges with summaries
5. trim long retrieved excerpts
6. trim low-priority conversation history
7. fail closed if mandatory content cannot fit
```

System instructions, the current user request, and critical explicitly selected context must not be silently altered simply to make a prompt fit.

### Provenance

Every selected context block carries provenance information such as:

```text
source_type
source_id
workspace_id
document_id
chunk_id
conversation_id
message_id / message_range
note_id
page_or_offset
retrieval_score
selection_score
selection_reason
```

This means grounding is not just a UI feature.

Provenance is part of the internal data model and remains available to downstream workflows.

For the complete strategy and worked example, see [`CONTEXT_STRATEGY.md`](./CONTEXT_STRATEGY.md).

---

# Background Task Architecture

Long-running AI work is represented as a durable task rather than as a component-local UI state.

## Lifecycle

```text
Queued
  │
  ▼
Running
  ├──────────► Completed
  ├──────────► Failed
  └──────────► Cancelled
```

Each execution is associated with durable task state and an execution attempt.

This enables:

* status visibility
* cancellation
* retry
* failure inspection
* independent UI navigation
* startup recovery
* duplicate-execution protection

## Restart semantics

Cozy Corner does **not** claim transparent continuation of an in-flight model request after the entire application process exits.

Instead, startup deliberately evaluates persisted task state.

Conceptually:

```text
Application Launch
       │
       ▼
Start Local Backend
       │
       ▼
Health Check
       │
       ▼
Run Migrations
       │
       ▼
Recovery Scan
       │
       ▼
Classify Non-terminal Tasks
       │
       ├──────────────┬───────────────────┐
       ▼              ▼                   ▼
     Requeue      Mark Interrupted   Leave Terminal State
```

Retry-safe work may be requeued as a new attempt.

Work that may have produced non-idempotent side effects should be marked interrupted instead of being blindly executed again.

The goal is not to pretend exactly-once execution exists. The goal is to make task state **truthful and recoverable**.

---

# AI Provider Architecture

AI providers are infrastructure adapters, not domain logic.

Conceptually:

```text
Application
    │
    ▼
Normalized Generation Request
    │
    ▼
Provider Interface
    ├── OpenAI Adapter
    ├── Mock / Deterministic Adapter
    └── Future Provider Adapters
```

The provider boundary is responsible for:

* translating normalized requests into provider-specific requests
* handling provider-specific streaming
* translating provider events into normalized events
* normalizing provider failures
* exposing provider capabilities

The provider boundary is **not** responsible for:

* document retrieval
* context selection
* workspace authorization
* application persistence
* task lifecycle ownership
* tool implementation

A provider can therefore be replaced without rewriting the application layer.

---

# Mock Provider

A deterministic mock provider is part of the architecture so reviewers can run and test the main workflow without requiring paid credentials.

The mock adapter should behave like a real provider from the application's perspective.

It should support controlled simulation of:

* incremental streaming
* deterministic responses
* configurable latency
* cancellation checkpoints
* provider failures
* deterministic tool-call requests
* stable usage metadata

The important property is that mock mode is **another provider adapter**, not a special frontend code path.

---

# Tool Architecture

Tools are treated as independent capabilities rather than as provider-specific functions.

The tool registry owns metadata such as:

* stable tool name/version
* JSON input schema
* result schema
* workspace permission scope
* timeout
* idempotency expectations
* executor

Initial target tools include:

* **Calculator**
* **File Search**
* **JSON Formatter / structured utility tool**

The execution flow is conceptually:

```text
Model Requests Tool
        │
        ▼
Provider Adapter Normalizes Call
        │
        ▼
Tool Registry
        │
        ▼
Schema Validation
        │
        ▼
Workspace / Capability Check
        │
        ▼
Tool Executor
        │
        ▼
Normalized Tool Result
        │
        ▼
Provider / Agent Workflow
```

A provider-specific function-calling format must end at the provider adapter.

Adding a new tool should not require editing the provider implementations.

### Security rule

Tools must never provide unrestricted arbitrary filesystem or command execution.

For example, File Search should only operate against documents belonging to the active workspace.

---

# Persistence

SQLite is the local durable source of truth for application state.

Persisted state includes, at minimum:

* workspaces
* conversations
* messages
* documents
* document processing metadata
* notes
* provider/model selections without exposing raw secrets
* background task records
* task results
* activity history

## Transaction boundary

Database transactions should remain short.

Long-running work such as:

* network requests
* model generation
* document parsing
* tool execution

must not hold an open database transaction.

This prevents slow external work from becoming a database-lock problem.

## Schema evolution

Database schema changes should use explicit, ordered migrations.

Migrations should be:

* deterministic
* versioned
* tested
* safely applied
* forward-moving

The application should fail safely rather than operate against an unknown schema version.

---

# Security & Privacy

Cozy Corner is local-first, but local applications are not automatically secure.

## Secrets

Provider API keys must never be committed to Git.

The intended secret boundary is:

```text
Credential Input
      │
      ▼
Desktop / Secret-store Adapter
      │
      ▼
Operating System Credential Store
```

The normal application database should store configuration or secret references rather than raw credentials wherever possible.

## Logging

Structured logs should provide useful diagnostics without exposing sensitive information.

Sensitive values that require redaction include:

* API keys
* authorization headers
* provider credentials
* unnecessary document contents
* private payloads
* sensitive prompt content where not required for debugging

Errors shown to users should contain a safe message and, where useful, a correlation ID rather than raw provider exceptions or secret-bearing payloads.

## Workspace isolation

Workspace security is enforced at multiple layers:

```text
UI Command
    │
    ▼
Application Workspace Scope
    │
    ▼
Repository / Retrieval Scope
    │
    ▼
Tool Permission Scope
```

A tool must not gain access to another workspace simply because an incorrect identifier was supplied by the UI.

## Imported documents are untrusted

A document can contain text that looks like instructions.

That does **not** make it a system instruction.

Imported content remains data and must retain its provenance throughout retrieval and context assembly.

---

# Testing Strategy

The most valuable tests are around the places where AI applications can become nondeterministic or unsafe.

## High-risk automated coverage

The implementation should include tests for:

* context selection
* hard token-budget enforcement
* priority-based degradation
* provenance retention
* workspace isolation
* task lifecycle transitions
* startup recovery
* provider streaming
* provider cancellation
* provider failures through the mock adapter
* tool argument validation
* tool workspace permissions
* retry/idempotency behavior

## Manual end-to-end verification

A reviewer should eventually be able to demonstrate:

1. launch the desktop application;
2. create two workspaces;
3. show that workspace data is isolated;
4. import a supported document;
5. start a grounded conversation;
6. receive a streaming response;
7. cancel or retry a generation;
8. invoke an AI tool;
9. start a background document task;
10. navigate elsewhere while the task continues;
11. inspect the result or error;
12. restart the application;
13. observe restored state and deliberate task recovery.

---

# Repository Structure

The implementation is intended to converge toward a structure similar to:

```text
cozy-corner/
│
├── app/                           # Next.js / React renderer
│
├── desktop/                       # Electron main process + bridge
│
├── backend/                       # FastAPI application
│   ├── domain/                    # Entities and invariants
│   ├── application/              # Use cases / orchestration
│   ├── infrastructure/           # SQLite, file store, secret adapters
│   ├── ai/                        # Provider interface + adapters
│   ├── context/                   # Budgeting + provenance
│   ├── documents/                 # Parsing, normalization, chunking
│   ├── retrieval/                 # Search / ranking
│   ├── tools/                     # Registry + executors
│   └── tasks/                     # Queue + workers + recovery
│
├── tests/                         # High-risk domain/integration tests
│
├── ARCHITECTURE.md
├── TECH_STACK.md
├── CONTEXT_STRATEGY.md
└── README.md
```

This is a **target boundary map**, not a claim that every directory is already implemented.

---

# Local Development

## Current repository state

The repository is currently in the **architecture/documentation and implementation foundation stage**.

The implementation commands below will become authoritative as the corresponding application, backend, and desktop packages are committed.

## Planned prerequisites

* Node.js 20+
* Python 3.11+
* npm

The desktop build may additionally require platform-specific Electron tooling and any native dependencies introduced by the implementation.

## Configuration

A future `.env.example` should document non-secret configuration.

Real credentials must remain local and must never be committed.

Example principle:

```text
.env.example
    ├── public/non-secret configuration
    └── mock-mode defaults

OS Secret Store
    └── real provider credentials
```

The exact startup commands will be documented here once the implementation surface is stable.

---

# Key Engineering Decisions

## Electron over Tauri

Electron is currently the selected desktop wrapper.

The main reason is **integration risk**.

The core product needs a desktop shell that can coordinate:

* a React/Next.js renderer
* a local FastAPI process
* local persistence
* controlled startup
* process health
* clean shutdown
* recovery after application restart

Electron provides a familiar process model for this integration.

This is not a claim that Electron is universally better than Tauri.

Tauri remains a strong future option when reducing runtime footprint and increasing native integration become more important than minimizing implementation complexity.

The architecture therefore keeps the desktop bridge isolated so a future wrapper change does not require rewriting domain logic.

See [`TECH_STACK.md`](./TECH_STACK.md) for the full comparison and trade-off analysis.

---

## FastAPI for the Local Service

Python is used for the local application service because the AI/document workload benefits from Python's ecosystem for:

* model integrations
* document parsing
* retrieval
* tokenization
* evaluation
* background computation

FastAPI provides the transport boundary while the application/domain layers remain independent from HTTP.

Routes should remain thin.

They should not become a dumping ground for:

* SQL
* provider-specific prompts
* tool execution
* task state machines
* business rules

---

## SQLite for Local Persistence

SQLite is a natural fit for the local-first product because it provides:

* transactional durability
* zero external database service
* simple deployment
* straightforward inspection and backup
* mature migration mechanisms

The application does not require a distributed database for the initial desktop scope.

---

## Local Durable Task State over Redis/RabbitMQ

The initial system intentionally avoids an external broker.

Instead:

```text
SQLite task state = durable execution intent + durable status

Worker pool = ephemeral execution
```

This avoids introducing another daemon, another startup dependency, and another operational failure mode into a single-user desktop application.

It is **not** intended to claim distributed exactly-once processing.

Instead, the design uses:

* explicit task attempts
* idempotency keys where applicable
* deliberate recovery semantics
* user-visible failure states

---

# Latency Model

Interactive and background workloads are treated differently.

## Interactive generation

Important timing points include:

```text
request accepted
      ↓
context prepared
      ↓
provider request sent
      ↓
first token/delta received
      ↓
streaming continues
      ↓
generation complete
```

The UI should receive incremental events rather than waiting for a completed response.

## Background tasks

Background tasks expose separate concepts for:

```text
queue wait time
execution duration
provider latency
```

This makes it possible to distinguish:

> "The task has not started yet"

from:

> "The task is running but the provider is slow."

---

# Failure Handling

Errors should be normalized at application boundaries.

Representative internal categories include:

```text
validation_error
not_found
workspace_forbidden
document_processing_error
retrieval_error
provider_auth_error
provider_rate_limit
provider_timeout
provider_unavailable
tool_validation_error
tool_execution_error
task_cancelled
task_interrupted
persistence_error
migration_error
```

User-facing errors should be safe and understandable.

Detailed diagnostics should remain in structured logs.

Provider SDK exception types should not leak into the domain layer.

---

# Known Limitations

This section is intentionally honest.

Cozy Corner is being developed within a constrained take-home scope, so the project distinguishes clearly between:

* architecture already defined
* implementation currently in progress
* mocked functionality
* future production evolution

Expected early limitations include:

* limited initial provider coverage
* local-first single-user execution
* deliberately simple local retrieval before larger-scale hybrid retrieval
* no promise of transparent continuation after complete process termination
* limited cross-platform packaging scope
* no distributed worker fleet in the initial architecture
* no unrestricted arbitrary command/tool execution

These are conscious scope decisions, not hidden omissions.

---

# Future Evolution

The architecture is intentionally designed so the system can grow without changing its core boundaries.

## Retrieval

A future retrieval stack can evolve from:

```text
lexical retrieval
      ↓
hybrid lexical + embedding retrieval
      ↓
reranking
      ↓
diversity-aware selection
      ↓
context budgeting
```

The provider interface does not need to change.

## Providers

New model providers should be added as adapters rather than by modifying application use cases.

## Tools

New tools should be added through the registry and their own executor/schema boundary rather than provider-specific branches.

## Background execution

The local task abstraction can later map to a remote queue and worker fleet without changing the application-level task lifecycle.

## Multi-agent workflows

The durable task layer can later support richer workflows such as:

```text
Planner
   ↓
Research / Evidence Agent
   ↓
Analyst
   ↓
Verifier
   ↓
Composer
```

These agents remain logical workflow participants.

The underlying execution system continues to own:

* task lifecycle
* persistence
* cancellation
* retry
* provenance
* observability

This prevents a multi-agent system from becoming an untraceable collection of autonomous loops.

---

# Documentation Map

| Document                                       | Purpose                                                                                                                                      |
| ---------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| [`ARCHITECTURE.md`](./ARCHITECTURE.md)         | System boundaries, dependency direction, workspace isolation, request flows, concurrency, cancellation, persistence, recovery, and security. |
| [`TECH_STACK.md`](./TECH_STACK.md)             | Technology choices, trade-offs, latency model, startup recovery, and resilience decisions.                                                   |
| [`CONTEXT_STRATEGY.md`](./CONTEXT_STRATEGY.md) | Context inputs, prioritization, token budgeting, degradation rules, provenance, testing, and scaling strategy.                               |

---

# Assignment Alignment

The project is intentionally optimized around the engineering concerns that matter most for the evaluation:

* **Context management and grounding**
* **Architecture and extensibility**
* **Background execution and resilience**
* **Desktop state management**
* **AI provider integration**
* **Tool validation and isolation**
* **Persistence and recovery**
* **Focused automated tests**
* **Honest trade-offs and limitations**

The implementation should explicitly identify what is:

* complete
* partial
* mocked
* deferred

rather than presenting an incomplete take-home as production-complete.

---

# Development Notes

AI coding assistants, external documentation, and open-source libraries may be used during development.

However:

> **Generated code is not considered correct merely because it compiles.**

Important logic should be manually reviewed, tested, and explainable during technical discussion.

The repository should make it possible to trace a request from the UI to persistence/provider execution and back, explain the exact context supplied to a model, reason about cancellation/recovery, and identify production risks.

---

# Status

**Product:** Cozy Corner

**Architecture:** Defined

**Implementation:** In progress

**Primary focus:** AI-native desktop architecture, context management, durable local execution, and extensibility

---

**Author:** Himanshu Pathak
