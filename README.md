# Cozy Corner: AI Research Workspace

## Product Summary & Implemented Scope

**Cozy Corner** is an AI-native desktop research environment built for deterministic state management, rigorous context budgeting, and asynchronous task execution. Designed to handle long-running AI workflows without blocking the user interface, it provides a strictly isolated environment for managing documents, conversations, and autonomous tasks.

**Key Implemented Features:**

* **Workspace Isolation:** Complete logical separation of conversations, documents, AI tasks, and settings across independent research projects.


* **Asynchronous Background Tasks:** Local Python workers handle document summarization and insight extraction in the background, persisting state even if the UI navigates away.


* **Configurable Providers & Streaming:** Real-time generation via a configurable AI provider adapter (OpenAI & Mock), supporting cancellation, retry logic, and partial output rendering.


* **Extensible Tool Registry:** A scalable Model Context Protocol (MCP) tool design featuring isolated `Calculator`, `File Search`, and `Date/Time` tools.


* **Durable Persistence & Recovery:** SQLite-backed state that guarantees the restoration of workspaces, notes, and the deliberate handling of unfinished tasks upon application restart.



---

## Architecture Overview

This application utilizes a strict **Sidecar Architecture** to ensure zero blocking of the main thread and robust memory management:

* **Presentation Layer:** Tauri (Rust) packaging a Next.js static export with Zustand for atomic state management.


* **Core Application & Workers:** A Python FastAPI sidecar orchestrating WebSockets for streaming and `asyncio` for background task queues.


* **Data & Persistence Layer:** Local SQLite (via SQLAlchemy) for relational metadata and a local vector database for document embeddings.



*A detailed architectural diagram and boundary explanation can be found in `ARCHITECTURE.md`.*

---

## Setup & Run Instructions

### Prerequisites

* Node.js (v20+)
* Python (3.11+)
* Rust/Cargo (for Tauri build pipeline)

### Installation

1. Clone the repository and install dependencies:
```bash
git clone <repository-url> cozy-corner
cd cozy-corner
npm install
pip install -r backend/requirements.txt

```


2. Configure Environment Variables:
Copy the example file to create your local environment state.
```bash
cp .env.example .env.local

```



### Running in Mock Mode (Recommended for Reviewers)

To evaluate the end-to-end flow without requiring paid API credentials or incurring costs, launch the application using the deterministic mock adapter:

```bash
MOCK_MODE=true npm run dev

```

*This boots the Tauri UI and Python sidecar. The Mock Provider simulates streaming latencies, tool calls, and budget enforcements perfectly.*

---

## Context Management Strategy

Context management is handled via a **Dynamic Knapsack Token Allocation** algorithm. Rather than blindly injecting all available data, Cozy Corner constructs a deliberate context package.

1. **Inputs Considered:** The system evaluates system instructions, user notes, recent conversational history, and retrieved document chunks.


2. **Allocation & Priority:**
* System instructions and explicitly pinned notes receive Tier 1 priority (never truncated).


* A mandatory 20% token buffer is reserved exclusively for model output generation.




3. **Truncation & Summarization:** When the token budget is exceeded, the lowest-scoring document chunks are excluded. If conversation history exceeds its allocated threshold, older message pairs are asynchronously summarized and compressed.


4. **Source Provenance:** Retrieved document text is injected with exact metadata markers (e.g., `[Source: spec.pdf, Chunk ID: 12]`) to ensure citations remain accurate.


5. **Scale Evolution:** For future iterations with massive datasets, this strategy would evolve to include an Agentic Router to query vector stores or SQL metadata dynamically, bypassing static context stuffing entirely.



---

## Persistence & Task Recovery Semantics

Data integrity is maintained locally via SQLite using Write-Ahead Logging (WAL) for safe concurrent reads/writes by the background workers.

* **Task Recovery:** Upon initialization, the application audits the `tasks` table. Any job left in a non-terminal `Running` state during an abrupt shutdown is deliberately transitioned to `Failed (Interrupted)`. This ensures the user is aware of the interruption and prevents duplicate, overlapping background executions. `Queued` tasks seamlessly resume execution.


* **State Restoration:** Workspaces, pinned conversations, parsed document metadata, and active task statuses are reliably restored upon restarting the application.



---

## Security & Privacy Considerations

* **Secret Management:** API keys are **never** committed to disk in plain text. Cozy Corner integrates with the host operating system's native Keychain (e.g., macOS Keychain, Windows Credential Manager) via Tauri to securely store provider credentials.


* **Logging & Telemetry:** All internal logs redact sensitive payloads. Model instructions, imported document text, and secret references are completely sanitized from error messages and crash reports.


* **Workspace Authorization:** Extensible AI tools (such as file search) are strictly permission-scoped to the active `workspace_id`. An AI agent cannot access or search documents imported into a different workspace.



---

## Testing & Verification

Automated tests are provided for the highest-risk backend logic.

```bash
# Run the Python test suite
pytest backend/tests/

```

**Test Coverage Includes:**

* Context budget enforcement and truncation accuracy.


* Task state recovery transitions on mock startup.


* Tool argument validation and isolation.



---

## Key Trade-offs & Limitations

* **Desktop Framework:** Tauri was selected over Electron to drastically reduce binary size and memory overhead, reserving system RAM for local AI operations. The trade-off is relying on the OS-native webview, which required a stricter, standardized CSS implementation to ensure visual consistency across platforms.
* **Vector Search:** Currently utilizes a flat, in-memory local vector index for document chunk retrieval. While performant for the current scope, a production deployment handling hundreds of heavy PDFs would necessitate migrating to LanceDB or an HNSW index.
* **Simplified PDF Parsing:** Standard text extraction is implemented. Complex layouts (multi-column, heavy tables) may experience minor chunking fragmentation.

---

**Author:** Himanshu Pathak
**Approximate Time Spent:** 22 Hours
**Operating System Used for Development:** macOS / Windows (Specify your exact OS here)
