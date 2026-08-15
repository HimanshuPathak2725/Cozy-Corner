# Architecture — AI Research Workspace

## 1. Architectural Objective

The architecture is designed around explicit boundaries rather than framework boundaries. The core question is not “where does the code live?” but “which component is allowed to know what?”

The required boundaries are:

- Desktop UI
- State/application layer
- Domain/use cases
- Persistence
- AI provider interface + adapters
- Context assembly
- Document ingestion/retrieval
- Tool registry/execution
- Background task queue/workers
- Security/secret boundary

The assignment explicitly expects these concerns to be visible and justified. fileciteturn0file0L204-L222

## 2. Dependency Rule

Dependency direction is inward:

```text
UI
  -> Application / Use Cases
      -> Domain Contracts
          <- adapters: persistence / providers / retrieval / tools / queue
```

The renderer never imports:

- an LLM SDK
- a database driver
- a document parser
- worker internals
- operating-system secret APIs

Likewise, a provider adapter never imports React state or database repositories.

## 3. Logical System Diagram

```mermaid
flowchart TB
    subgraph Desktop[Desktop Process]
        Renderer[Next.js Renderer]
        UIState[UI State + Query Cache]
        IPC[Controlled IPC Client]
        Main[Electron Main Process]
    end

    subgraph Service[Local Python Service]
        API[FastAPI Transport]
        UC[Application / Use Cases]
        Domain[Domain Contracts]
        Context[Context Orchestrator]
        Retrieval[Retrieval Service]
        Ingest[Document Ingestion]
        Tools[Tool Registry / Executors]
        Tasks[Task Manager]
        Providers[Provider Gateway]
    end

    subgraph Storage[Durable Storage]
        SQLite[(SQLite)]
        Files[(Workspace File Store)]
        Secrets[OS Secret Store]
    end

    Renderer --> UIState --> IPC --> Main --> API
    API --> UC --> Domain
    UC --> Context
    UC --> Retrieval
    UC --> Tools
    UC --> Tasks
    UC --> Providers
    Ingest --> Files
    Ingest --> SQLite
    Retrieval --> SQLite
    Retrieval --> Files
    Context --> Retrieval
    Providers --> Secrets
    Providers --> SQLite
    Tasks --> SQLite
    Tasks --> Ingest
    Tasks --> Context
    Tools --> Retrieval
    Tools --> SQLite
    UC --> SQLite
```

## 4. Boundary Definitions

### 4.1 Desktop UI boundary

Responsible for:

- rendering workspace/conversation/task views
- displaying streaming events
- collecting user commands
- showing task status and errors
- local UI state and cache invalidation

Not responsible for:

- model invocation
- token counting
- SQL
- document parsing
- queue execution
- permission enforcement

### 4.2 Application state / use-case boundary

This is the command/query layer between UI intent and infrastructure.

Examples:

```text
CreateWorkspace
ImportDocument
SendMessage
CancelGeneration
RetryGeneration
StartBackgroundTask
CancelBackgroundTask
RetryTask
InvokeTool
OpenConversation
```

Use cases own orchestration and transaction intent. They do not own transport details.

### 4.3 Domain boundary

Domain entities encode invariants:

- Workspace
- Conversation
- Message
- Document
- DocumentChunk
- Note
- ProviderConfig
- Task
- TaskAttempt
- ToolInvocation
- ActivityEvent

Examples of domain invariants:

- a task belongs to exactly one workspace;
- a conversation belongs to exactly one workspace;
- a document chunk belongs to exactly one document;
- a tool invocation cannot execute without an active workspace scope;
- a terminal task cannot transition back to `Running` without a new attempt.

### 4.4 Persistence boundary

Repositories expose semantic operations, not arbitrary SQL to the rest of the application.

Example contracts:

```text
WorkspaceRepository
ConversationRepository
MessageRepository
DocumentRepository
TaskRepository
ActivityRepository
```

The persistence adapter owns SQLite details, indexes, transactions, and migrations.

### 4.5 AI-provider boundary

Internal provider contract:

```text
NormalizedGenerationRequest
NormalizedGenerationEvent
NormalizedProviderError
ProviderCapabilities
```

Adapters translate external provider APIs into those normalized structures.

A provider adapter cannot read documents or decide which context to select. That decision is upstream.

### 4.6 Context boundary

The context subsystem receives structured candidate material and produces a deterministic `ContextPackage`:

```text
ContextPackage
  system_blocks[]
  user_request
  selected_context[]
  omitted_context[]
  token_budget
  estimated_input_tokens
  reserved_output_tokens
  provenance[]
```

This is important because the exact context sent to a provider must be inspectable without knowing the provider implementation.

### 4.7 Document boundary

The document subsystem owns:

- file validation
- content hashing
- parser selection
- text normalization
- chunking
- metadata extraction
- indexing
- retrieval

It treats imported text as untrusted.

Instruction-like strings from documents are represented as document content, never as application-level system instructions. fileciteturn0file0L138-L148

### 4.8 Tool boundary

Each tool declares:

- stable name/version
- JSON input schema
- output schema
- permission scope
- execution timeout
- idempotency semantics
- executor

Provider-specific function-calling wire formats end at the provider adapter.

### 4.9 Task boundary

The task manager owns lifecycle and concurrency. It does not own the UI.

```text
Queued -> Running -> Completed
                 -> Failed
                 -> Cancelled
```

Task state is durable; worker runtime state is ephemeral.

## 5. Workspace Isolation Model

Workspace isolation is enforced at three levels:

### Database level

Every workspace-owned row carries `workspace_id` or an immutable path to a workspace-owned parent. Composite indexes include workspace scope where needed.

### Application level

Every use case receives a `WorkspaceContext` containing:

```text
workspace_id
actor/session_id
capabilities
```

Repository calls require that scope.

### Tool level

Tools receive a scoped execution context and cannot resolve arbitrary global paths or records. A `file_search` invocation, for example, can only search the active workspace's indexed documents.

A second workspace is not “hidden by UI”; it is inaccessible to a repository query unless its ID is explicitly part of the request.

The assignment specifically requires data from one workspace not to accidentally appear in another and asks the candidate to explain where that boundary is enforced. fileciteturn0file0L51-L61

## 6. Request Flows

### 6.1 Chat generation

```text
UI
 -> SendMessage use case
 -> persist user message
 -> retrieve candidate context
 -> rank + budget context
 -> create provider request
 -> provider adapter
 -> normalized stream
 -> UI streaming events
 -> persist final assistant result
```

The user message is persisted before generation so a restart does not erase user intent.

### 6.2 Document import

```text
UI
 -> ImportDocument
 -> validate size/format
 -> hash input
 -> persist Document(status=processing)
 -> parse + normalize
 -> chunk
 -> index
 -> Document(status=ready)
```

Failures are persisted as explicit document errors.

### 6.3 Background task

```text
UI
 -> create Task(Queued)
 -> queue
 -> worker claim
 -> Task(Running)
 -> build frozen input snapshot
 -> execute workflow
 -> persist result
 -> Task(Completed|Failed|Cancelled)
```

The queue is the source of execution intent, while SQLite is the source of durable task truth.

## 7. Streaming State Ownership

There are two distinct states:

1. **ephemeral generation state** — current stream buffer, active cancellation handle, socket/process state;
2. **durable conversation state** — messages and completed results.

This separation is critical. The renderer can unsubscribe from a conversation view while the generation continues because task/generation ownership lives outside the page component.

The assignment explicitly requires switching conversations without corrupting a response already being generated elsewhere. fileciteturn0file0L62-L70

## 8. Cancellation Ownership

Cancellation starts at the UI but is owned by the execution layer.

```text
UI Cancel
  -> application command
  -> execution controller
  -> provider/tool cancellation token
  -> normalized cancellation event
  -> state transition
```

No UI component may directly cancel an SDK promise or worker thread.

## 9. Concurrency Model

### Chat generations

Multiple generations may run concurrently, including across conversations. Each execution has a unique request ID.

### Background tasks

Worker concurrency is capped to protect CPU, memory, local I/O, and provider rate limits. Queue fairness is preferable to unbounded parallelism.

### SQLite

The database layer uses short-lived transactions. Long network/model work must never hold an open transaction.

This prevents a slow provider from becoming a database lock problem.

## 10. Task Idempotency

A task is identified by:

```text
task_id
attempt_id
input_snapshot_hash
```

A retry creates a new attempt. Side effects are written with idempotency keys where possible.

For example, a task that stores a generated report can write:

```text
report:{task_id}:{attempt_id}
```

rather than blindly append a second result.

## 11. Startup Recovery

The application startup sequence is:

```text
Desktop launch
 -> start local Python service
 -> health check
 -> run DB migrations
 -> load task recovery candidates
 -> classify stale tasks
 -> requeue only retry-safe work
 -> mark unsafe work interrupted
 -> expose recovered state to UI
```

The assignment requires deliberate handling of tasks left non-terminal at restart. It does not require background jobs to survive process exit, so v1 does not pretend to provide transparent checkpointed continuation. fileciteturn0file0L132-L137

## 12. Latency Budget

The system separates interactive latency from batch latency.

### Interactive generation

Targets are conceptual rather than hard SLA guarantees:

- local command acknowledgement: <100 ms where practical
- context selection: bounded by local index and deterministic ranking
- first model token: provider-dependent
- UI event rendering: incremental, never waiting for complete response

### Background jobs

Queue wait and execution time are surfaced separately so the user can distinguish “waiting to start” from “provider is slow”.

### Why this separation matters

A document comparison task should never block the UI event loop or a separate chat generation. Background execution is deliberately isolated from interactive rendering.

## 13. Failure Taxonomy

Errors should be normalized into categories:

- validation_error
- not_found
- workspace_forbidden
- document_processing_error
- retrieval_error
- provider_auth_error
- provider_rate_limit
- provider_timeout
- provider_unavailable
- tool_validation_error
- tool_execution_error
- task_cancelled
- task_interrupted
- persistence_error
- migration_error

User-facing UI receives a safe message plus a correlation ID. Detailed diagnostics stay in structured logs.

## 14. Persistence and Migration Strategy

SQLite is durable application state. Migrations are ordered and forward-only.

A migration should be:

- deterministic
- transactional when supported
- versioned
- tested against a representative prior schema

The app should fail startup rather than operate against an unknown schema version.

## 15. Security Boundary

The secret boundary is:

```text
UI credential form
 -> local command
 -> secret store adapter
```

The raw secret should not enter ordinary domain events, logs, or analytics.

The backend remains loopback-only by default and tools are capability-scoped.

## 16. Why This Architecture Is Reviewable

A reviewer can answer the important questions without tracing framework internals:

- Where is workspace isolation enforced? Repository + use-case + tool scope.
- Where is context selected? Context subsystem.
- Where are provider differences handled? Adapter boundary.
- Where are tools validated? Tool registry.
- Where does long-running work live? Queue/worker subsystem.
- What survives restart? SQLite state and task records.
- What happens after process death? Startup recovery policy.
- Can a provider SDK leak into domain code? Dependency rule prevents it.

This is intentionally the architecture that makes the assignment's requested follow-up discussion tractable. fileciteturn0file0L302-L317
