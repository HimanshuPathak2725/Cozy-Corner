# Tech Stack and Engineering Trade-offs

## 1. Decision Summary

| Layer | Choice | Primary reason |
|---|---|---|
| Desktop shell | Electron | Lowest integration risk for Next.js + Python in a two-day delivery window |
| UI | Next.js + React | Strong React ecosystem, routing, component structure, and testability |
| Local service | FastAPI | Async Python, typed request models, clear transport boundary, native fit for AI/document workloads |
| Persistence | SQLite | Durable, zero-service local database with mature migration story |
| Retrieval | SQLite-backed metadata + local index/vector capability | Explainable local-first retrieval without distributed infrastructure |
| Queue | Durable SQLite task records + bounded local workers | Restart-safe task truth without operationally heavy distributed queues |
| AI | Provider interface + adapters | Vendor independence and deterministic mock mode |
| Tools | Registry + schemas + executors | Provider-neutral tool capability model |

The assignment explicitly allows multiple desktop frameworks and does not prescribe a backend architecture. It evaluates the strength of the boundaries and trade-offs instead. fileciteturn0file0L45-L50

## 2. Why Next.js + React

Next.js is used primarily as a structured React application framework rather than as a hosted web backend.

### Benefits

- Mature component and routing model
- Good TypeScript integration
- Large ecosystem for state, forms, testing, and accessibility
- Clear separation between view components and application hooks
- Easy to package as a renderer inside Electron

### Important constraint

The application is a desktop product. Therefore, Next.js server-side rendering is **not** the source of truth for AI execution or persistence. The desktop shell loads the local renderer; the local Python service owns AI/backend workflows.

This prevents a common architecture mistake: embedding backend responsibilities into a UI framework simply because the framework can technically host them.

## 3. Why Electron

### Decision

Electron is the chosen desktop wrapper for the take-home implementation.

### Why it fits this assignment

The biggest integration requirement is not the web renderer; it is the bridge between:

- a React/Next.js renderer,
- a Python FastAPI process,
- local persistence,
- controlled process lifecycle,
- and desktop startup/restart behavior.

Electron's main process is well suited to supervise that local service.

A simple process topology is:

```text
Electron Main
  ├── renderer window
  └── Python FastAPI child process
        ├── task workers
        ├── SQLite
        └── local document processing
```

The desktop shell can:

- start FastAPI on an ephemeral/known loopback port;
- wait for a health endpoint;
- refuse to expose the renderer's backend controls until the service is ready;
- terminate the service cleanly on shutdown;
- detect child-process failure and surface a recoverable application error.

### Tauri comparison

Tauri is an excellent production option when runtime footprint and tighter native integration are more important than delivery speed.

However, introducing Tauri adds a Rust application layer that must own process lifecycle and IPC while the actual AI/document implementation remains Python. For this take-home, that means another language/runtime boundary for the candidate to build, test, and explain.

The assignment recommends approximately 18–24 active development hours and explicitly rewards reliable scope over broad completeness. fileciteturn0file0L16-L21

Therefore:

> Electron wins here not because it is universally superior, but because it minimizes architectural risk under the assignment's constraints.

### Future Tauri migration path

The renderer/application contracts should remain desktop-shell agnostic:

```text
Renderer -> DesktopBridge interface -> local service
```

If the product later migrates to Tauri, only the bridge/process orchestration layer needs to change materially.

## 4. Why FastAPI

FastAPI is the local application service boundary.

### Why Python belongs here

The heavy AI and document work benefits from Python's ecosystem:

- model/provider clients
- document parsing
- retrieval libraries
- tokenization
- evaluation tooling
- background computation

The local FastAPI service exposes stable application endpoints while those implementation details remain internal.

### What FastAPI must not become

It should not become a giant “AI controller” containing:

- raw SQL in route handlers
- provider-specific prompt logic
- tool execution logic
- React-specific concerns
- worker state machines

Routes should be thin and delegate to application use cases.

## 5. Why SQLite

SQLite is the correct default for this desktop-first product because the assignment requires durable local state and does not require cloud sync or distributed deployment.

Benefits:

- zero external database service
- transactional semantics
- local durability
- easy backup/inspection
- simple migration story
- works across desktop environments

The assignment explicitly requires restoration of workspaces, messages, documents, notes, provider selections, tasks/results, and activity history after restart. fileciteturn0file0L149-L159

## 6. Queue Strategy

A separate enterprise broker is deliberately avoided in v1.

Instead:

```text
SQLite task table = durable intent + state
Worker pool       = ephemeral execution
```

The queue manager atomically claims a queued task and moves it to `Running`. Workers then execute the workflow.

### Why this is enough

The product is single-user/local-first. Introducing Redis or RabbitMQ would add another daemon, another startup failure mode, and additional reviewer setup for a requirement that can be satisfied locally.

### What this does not claim

It is not a distributed exactly-once queue. Exactly-once execution is not realistic once provider side effects and process crashes are involved. The implementation therefore uses explicit attempts and idempotency semantics instead of pretending to provide impossible guarantees.

## 7. Startup and Recovery Semantics

The startup sequence is intentionally explicit:

```text
Electron starts
 -> FastAPI starts
 -> health check passes
 -> migrations complete
 -> recovery scan runs
 -> stale task state is classified
 -> UI becomes ready
```

The application does not render a “ready” state before persistence and task recovery checks finish.

### Recovery classes

| Previous state | Restart behavior |
|---|---|
| Queued | Requeue |
| Running + retry-safe | Requeue as a new attempt |
| Running + non-idempotent side effects | Mark interrupted; require user-visible retry |
| Completed | Leave unchanged |
| Failed | Leave failed; allow retry |
| Cancelled | Leave cancelled; allow explicit retry |

This is aligned with the assignment's requirement to detect non-terminal work and deliberately resume, requeue, or mark it interrupted. fileciteturn0file0L132-L137

## 8. Latency Engineering

### UI latency

React remains responsive because:

- AI streaming happens outside the renderer's synchronous call stack;
- the renderer consumes normalized events;
- background tasks live outside the UI lifecycle;
- long database/network operations are not executed inside UI callbacks.

### First-token latency

The most meaningful interactive latency is often “time to first useful token”. The system therefore measures separately:

```text
request accepted
context prepared
provider request sent
first delta received
complete
```

Context preparation must remain bounded. Retrieval should rank locally before sending data to the provider.

### Background latency

Batch tasks expose queue wait separately from execution duration. This makes slow-provider behavior diagnosable instead of appearing as frozen UI.

## 9. Resilience Against Provider Failures

Provider errors are normalized into internal categories, for example:

```text
AUTHENTICATION
RATE_LIMITED
TIMEOUT
UNAVAILABLE
INVALID_REQUEST
CANCELLED
UNKNOWN
```

The UI then makes a deterministic decision:

- auth errors -> configuration action
- rate limit -> retry guidance
- timeout -> retryable failure
- cancellation -> cancelled state
- invalid request -> developer/user-facing diagnostic

Provider SDK exception classes do not escape into domain code.

## 10. Mock Provider as Architecture Verification

The mock provider is important because it proves the abstraction is real.

A bad abstraction typically has a “mock provider” implemented as a special frontend path. A correct abstraction makes mock mode another adapter of the same interface.

Mock mode should support:

- deterministic text streaming
- deterministic tool-call requests
- controlled delays
- configurable failure injection
- cancellation checkpoints
- stable usage metadata

This lets tests validate application behavior without external APIs.

The assignment specifically recommends a deterministic mock path so reviewers can run the core flows without paid credentials. fileciteturn0file0L71-L79

## 11. Token and Context Stack

The context subsystem is deliberately independent from the provider adapter.

```text
Candidates
 -> priority scoring
 -> budget allocator
 -> provenance attachment
 -> ContextPackage
 -> provider adapter
```

This means a provider change does not require rewriting retrieval or budgeting.

The assignment puts context management at the center of evaluation and requires inputs, priority, budget, degradation, provenance, and future scaling to be documented. fileciteturn0file0L92-L113

## 12. Security Considerations

Desktop apps are not “secure by default” simply because they are local.

The design therefore uses:

- loopback-only FastAPI binding;
- controlled Electron IPC;
- secret-store references instead of raw key persistence;
- structured log redaction;
- workspace capability checks;
- no arbitrary command execution in tools;
- untrusted treatment of imported documents.

The assignment explicitly requires secret redaction and restrictions around tool scope. fileciteturn0file0L81-L84 fileciteturn0file0L170-L174

## 13. Where the Stack Can Evolve

### Larger document collections

Move from a simple local index toward hybrid retrieval:

```text
BM25 / lexical retrieval
        +
embedding retrieval
        -> reranking
        -> context budget
```

The context boundary remains unchanged.

### More providers

Add adapters without modifying use cases.

### More tools

Add a tool definition, schema, executor, and registry entry without editing provider implementations.

### Distributed execution

The task boundary can later map to a remote queue and workers while preserving the same domain task lifecycle.

### Desktop shell migration

The desktop bridge abstraction can support Tauri later without requiring a rewrite of the Python service or UI state model.

## 14. Decision Principle

Every framework decision follows the same rule:

> Use the simplest architecture that preserves explicit boundaries, deterministic recovery, and explainable AI behavior.

The assignment itself says that a smaller dependable implementation with explicit trade-offs is stronger than a broad fragile one. fileciteturn0file0L313-L317
