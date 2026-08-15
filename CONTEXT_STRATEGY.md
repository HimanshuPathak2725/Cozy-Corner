# Context Strategy — Token Budgeting, Selection, and Provenance

## 1. Objective

The context subsystem exists to answer one question before every model request:

> What is the smallest, highest-value, traceable set of information required to answer this request correctly?

The system explicitly avoids the anti-pattern of concatenating every available message, note, document, and metadata record into a prompt.

The assignment identifies context management as the primary focus and requires deliberate selection, budget enforcement, degradation behavior, provenance, and a test/reproducible example. fileciteturn0file0L92-L113

## 2. Inputs Considered

For a chat request, candidate context comes from:

1. System safety/instruction contract
2. Workspace instructions
3. Conversation-specific system instructions
4. Current user request
5. Explicitly pinned/selected workspace information
6. Recent conversation messages
7. Earlier conversation summary
8. User notes
9. Relevant document chunks
10. Limited metadata required to explain citations/tool scope

These categories correspond directly to the assignment's suggested context sources: system/workspace instructions, recent messages, earlier summaries, notes, relevant excerpts, pinned information, and model/output limits. fileciteturn0file0L95-L102

## 3. Hard Invariants

The context builder must guarantee:

- maximum input budget is never exceeded;
- reserved output budget is not consumed by input context;
- every retrieved source has provenance;
- workspace scope is preserved;
- higher-priority material is preferred over lower-priority material;
- document content cannot override system instructions;
- a failed retrieval source cannot silently become an unscoped fallback;
- the exact final context package is reproducible from persisted candidate metadata and model configuration.

## 4. Budget Model

Let:

```text
C = provider/model context limit
O = reserved output budget
M = safety margin
I = max input budget
```

Then:

```text
I = C - O - M
```

Example:

```text
Model context:          32,000 tokens
Reserved output:         6,000 tokens
Safety margin:             500 tokens
-------------------------------------
Max input budget:       25,500 tokens
```

The exact tokenizer depends on the provider/model. The internal budgeter should use the model-specific tokenizer when available; otherwise it uses a conservative estimator and records that estimate in diagnostics.

## 5. Budget Tiers

The input budget is allocated by class before individual candidates compete.

A representative policy:

| Context class | Initial allocation | Rule |
|---|---:|---|
| System + workspace instructions | 15% | Protected; not discarded except invalid configuration |
| Current request + explicit selection | 15% | Protected/high priority |
| Recent conversation | 25% | Sliding window |
| Retrieved documents | 30% | Relevance-ranked |
| Conversation summary | 10% | Compressed history |
| Notes + auxiliary metadata | 5% | Lowest priority |

These percentages are policy defaults, not hard protocol guarantees. The allocator can reclaim unused budget from one tier into another while preserving the system/output reservations.

## 6. Candidate Scoring

Each candidate receives a deterministic priority score:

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

The implementation should store the individual components for debugging. A reviewer should be able to understand why chunk A was selected and chunk B was excluded.

## 7. Selection Procedure

```text
1. Reserve output budget.
2. Add non-negotiable system/workspace instructions.
3. Add current user request.
4. Add explicit pinned/selected context.
5. Add recent messages until the recent-message allowance is reached.
6. Retrieve document candidates using workspace-scoped retrieval.
7. Rank candidates.
8. De-duplicate overlapping chunks.
9. Add highest-value chunks while budget remains.
10. Add conversation summary if it fits.
11. Add low-priority notes/metadata only if capacity remains.
12. Emit included + omitted candidates with reasons.
```

The goal is not maximum context. It is maximum useful context under a strict budget.

## 8. What Gets Truncated vs. Summarized

### Never silently truncate

- system instructions
- explicit workspace instructions
- current user request
- explicit user-selected/pinned content when feasible

If mandatory content cannot fit, the request should fail with a diagnostic instead of silently changing semantics.

### Truncate

- long retrieved excerpts
- older low-priority message text
- verbose metadata

Truncation occurs on semantic boundaries when possible, such as paragraph or chunk boundaries.

### Summarize

Conversation history is the primary candidate for summary compression.

The summary should be a persisted artifact with its own version and provenance:

```text
summary_id
conversation_id
source_message_range
summary_version
created_at
model_metadata
content_hash
```

This makes conversation compression explicit instead of silently deleting history.

## 9. Graceful Degradation Order

When context exceeds the budget:

```text
1. Remove auxiliary metadata.
2. Remove redundant retrieval hits.
3. Drop low-score notes.
4. Replace old message ranges with summary.
5. Trim long retrieved excerpts.
6. Trim low-priority conversation history.
7. If mandatory content still cannot fit -> fail closed.
```

The system should never “just reduce everything” proportionally because that can damage high-value instructions while preserving low-value noise.

## 10. Provenance Model

Every selected context block carries:

```text
ContextRef
  source_type
  source_id
  workspace_id
  document_id (optional)
  chunk_id (optional)
  conversation_id (optional)
  message_id / message_range (optional)
  note_id (optional)
  page_or_offset (optional)
  retrieval_score (optional)
  selection_score
  selection_reason
```

Example:

```text
source_type=document_chunk
workspace_id=W42
document_id=D7
chunk_id=C19
page_or_offset=12
retrieval_score=0.91
selection_score=1.37
selection_reason="explicitly relevant to current question"
```

The assignment explicitly requires source provenance to be retained. fileciteturn0file0L105-L113

## 11. Document Chunking

For the first implementation, chunking should prefer semantic/structural boundaries over arbitrary fixed-size slices.

Conceptually:

```text
Document
 -> pages/sections
 -> paragraphs
 -> normalized chunks
 -> overlap where useful
```

Each chunk stores offsets or page references so that the application can later explain where a retrieved statement came from.

## 12. Retrieval Policy

Retrieval is scoped strictly to the active workspace.

A simple, explainable ranking strategy is preferred for the assignment:

```text
lexical / semantic candidate generation
 -> workspace filter
 -> score
 -> duplicate removal
 -> token-aware selection
```

A sophisticated RAG system is not necessary if the simpler approach is clear and bounded; the assignment explicitly allows this. fileciteturn0file0L103-L104

## 13. Context Package Shape

A provider receives a normalized context package resembling:

```text
ContextPackage {
  workspace_id
  system_instructions[]
  workspace_instructions[]
  conversation_summary?
  recent_messages[]
  selected_sources[]
  user_request
  token_budget {
    context_limit
    reserved_output
    safety_margin
    input_limit
    estimated_input
  }
  provenance[]
}
```

Provider adapters should serialize this package according to the target API, but they should not decide its contents.

## 14. Worked Example

Assume:

```text
Context limit = 8,000 tokens
Reserved output = 1,500
Safety margin = 200
Input budget = 6,300
```

Candidate material:

| Candidate | Tokens | Priority |
|---|---:|---:|
| System contract | 400 | mandatory |
| Workspace instructions | 300 | mandatory |
| Current request | 150 | mandatory |
| Pinned document excerpt | 900 | very high |
| Recent messages | 1,800 | high |
| Relevant chunk A | 1,100 | high |
| Relevant chunk B | 900 | medium |
| Relevant chunk C | 1,400 | medium |
| Old conversation | 1,500 | low |

Mandatory + pinned material consumes:

```text
400 + 300 + 150 + 900 = 1,750
```

Remaining:

```text
6,300 - 1,750 = 4,550
```

Select recent messages (1,800), chunk A (1,100), chunk B (900):

```text
1,800 + 1,100 + 900 = 3,800
```

Remaining:

```text
4,550 - 3,800 = 750
```

Chunk C requires 1,400 tokens, so it is not included in full. Rather than displacing the higher-priority recent messages, it is omitted or reduced to a semantically safe 750-token excerpt if the implementation supports that mode.

The old conversation is not selected because it is lower priority and would not fit without violating the allocation policy.

Final estimated input:

```text
1,750 + 3,800 + 750 = 6,300
```

The allocator therefore satisfies the hard budget exactly while preferring higher-priority material.

## 15. Reproducible Budget Test

A unit test should construct synthetic candidates with known token sizes and assert:

```text
estimated_input <= input_budget
mandatory candidates are always selected
high-priority candidate beats low-priority candidate when space is scarce
omitted candidates contain exclusion reasons
provenance exists for every selected source
```

This directly covers the assignment's required example/test around budget enforcement and priority. fileciteturn0file0L112-L113

## 16. Context Inspection

A useful optional developer feature is a context inspector that displays:

```text
Context limit
Reserved output
Actual input estimate
Selected sources
Excluded sources
Selection score
Provenance
```

This is not required for the core path, but it materially improves reviewability because the assignment may ask for the exact context used in a sample prompt. fileciteturn0file0L302-L310

## 17. Scaling Strategy

For larger workspaces, the architecture evolves without changing the provider boundary:

### Stage 1

Local lexical retrieval + deterministic ranking.

### Stage 2

Hybrid lexical + embedding retrieval.

### Stage 3

Reranking and diversity-aware selection.

### Stage 4

Persistent summaries and hierarchical document representations.

### Stage 5

Context caching, incremental indexing, and model-specific budget policies.

The enduring contract remains:

```text
Candidates -> Explainable selection -> Budgeted ContextPackage -> Provider
```

## 18. Anti-Patterns Explicitly Rejected

### Dump the whole workspace into the prompt

Rejected because it destroys token predictability, increases latency/cost, and makes grounding opaque.

### Use the provider's context window as the allocator

Rejected because provider limits do not explain which application data should win.

### Summarize everything automatically

Rejected because summaries can erase exact source details that are necessary for research correctness.

### Hide provenance in a UI-only citation layer

Rejected because provenance must be part of the context model and remain available to downstream workflows.

### Allow document text to become system instructions

Rejected because imported content is untrusted data. fileciteturn0file0L146-L148

## 19. Design Principle

The context manager should be deterministic enough that a reviewer can answer:

> “Why did this piece of information reach the model, and why did that other piece not?”

That is the standard the assignment's context-management evaluation implies. fileciteturn0file0L245-L254
