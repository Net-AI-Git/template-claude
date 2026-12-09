---
paths:
  - "**/src/agents/**/*"
---

# agents/ — LangGraph Agent Standards

> An agent is a LangGraph `StateGraph` inside a service, entered like a service: routes and tools call its `run_<agent>(state)`.
> **Scope:** the graph, its nodes, its state, routing, failures and checkpoints. Canonical shape: [`reference/agent_graph.py`](reference/agent_graph.py) · [`reference/agent_nodes.py`](reference/agent_nodes.py) · [`reference/agent_states.py`](reference/agent_states.py).
> Run and attribute calls are [`06-observability.md`](06-observability.md); prompt text is [`16-prompts.md`](16-prompts.md).

## SECTION 1: FILES AND ENTRY POINT

> Why: graph assembly and step logic change for different reasons. Two files per agent keep its blast radius readable from the tree.

- Each agent has two files in `agents/`: `<agent>_graph.py` (assembly, routing, entry point) and `<agent>_nodes.py` (one function per node).
- Its state is a `TypedDict` named `<Agent>State`, and its runtime context a dataclass named `<Agent>Context`, both in `schemas/agent_states.py`.
- The entry point is `run_<agent>(state)`, the last function in `<agent>_graph.py`. It opens `ObservabilityRepository.conversation(state["conversation_id"])`
  and invokes the graph with `{"configurable": {"thread_id": state["conversation_id"]}, "recursion_limit": <AGENT>_MAX_STEPS}`.
  `<AGENT>_MAX_STEPS` is `<AGENT>_NODE_COUNT * MAX_NODE_ATTEMPTS + GRAPH_FINAL_STEP` (`GRAPH_FINAL_STEP = 1`).
- The orchestration is a `StateGraph`. A step where the model picks its own tools is one node that calls `LlmRepository.run_agent` ([`12-repositories.md`](12-repositories.md) Section B)
  with `<agent>_<node_name>` as `feature_name` — the name of its prompt and of the agent it runs.

## SECTION 2: THE GRAPH FILE — ASSEMBLY ONLY

> Why: reading the graph file must give the whole flow — which steps exist, in what order, and what decides each branch — without opening a single step.

- The graph file holds `add_node`, `add_edge`, `add_conditional_edges`, routing functions, `compile` and the entry point — nothing else.
- A node is registered under its function's name: `builder.add_node("<node_name>", <node_name>)`.
- Branching is a conditional edge. A routing function `route_after_<node_name>(state) -> str` reads only `state` and returns the next node's name.
- `Command` only when one node must both update state and choose the next node. `Send` only to run one node per item of a list known at runtime.
- Every loop ends on a condition in `state`. `recursion_limit` is the backstop, not the exit.
- The graph is compiled once, at module level in `<agent>_graph.py`, with `name=<AGENT>_NAME` from `conts.py` and
  `CheckpointRepository.saver` ([`12-repositories.md`](12-repositories.md) Section G). `main.py`'s lifespan calls its `setup()` once.

## SECTION 3: A NODE — ONE STEP

> Why: every node boundary is a checkpoint and every node is a run. One step per node means a resume redoes the least work and the trace reads as the flow.

- A node does one thing: one LLM call, one tool round, one lookup or one decision.
- Signature: `<node_name>(state: <Agent>State, runtime: Runtime[<Agent>Context]) -> dict`, named `<verb>_<object>`.
- Every node carries `@ObservabilityRepository.trace` ([`06-observability.md`](06-observability.md) Section 2).
- It returns only the keys it changed and never mutates `state` in place.
- It calls services and repositories — `LlmRepository`, `McpRepository`, `DbRepository` — passing the whole `state`. It never calls another node.

## SECTION 4: STATE

> Why: state is saved at every checkpoint and stored in every run. Whatever is in it is persisted, repeated and read by every later step.

- State holds only what a later step reads. A value derivable from other keys is computed when needed, not stored.
- State holds raw data — never formatted prompt text. A node builds the LLM user content from raw `state` inside itself.
- A key written by more than one node in the same step has a reducer: `Annotated[list[...], operator.add]`, or `add_messages` for messages.
- Clients, settings and other dependencies travel in the runtime context, never in `state`.
- State carries `conversation_id`.

## SECTION 5: A FAILING NODE

> Why: every failed attempt must show as `ERROR`, and the graph — not a silent empty result — must decide what happens next.

- A node keeps its single `try/except` ([`05-error-and-logging.md`](05-error-and-logging.md) Section 1). The failure update is assigned before the `try`:
  `{"failed_node": "<node_name>", "attempt": state["attempt"] + 1}`. The `except` is `record_error(err)` ([`06-observability.md`](06-observability.md) Section 3).
- A repository that returns `None` has already recorded its failure; the node treats `None` as a failure and keeps the failure update. At the end of its
  `try` it calls `ObservabilityRepository.record_attempt_failure()` when `update["failed_node"]` is set.
- On success the node returns its keys with `"failed_node": None` and `"attempt": 0`.
- The routing function after a node sends a failure back to the same node while `attempt < MAX_NODE_ATTEMPTS`, and to `END` after that.
  Each retry is a new call of the node — its own run ([`06-observability.md`](06-observability.md) Section 4).
- A failed run ends with `failed_node` and `attempt` set. `run_<agent>` returns `<Agent>Result` — the answer, `stop_reason`, `failed_node`, `attempts`
  ([`14-schemas.md`](14-schemas.md)) — and writes the same outcome with `record_agent_outcome` inside its `conversation` block ([`06-observability.md`](06-observability.md) Section 5):
  `stop_reason` is `error` when `failed_node` is set, `completed` otherwise.

## SECTION 6: HUMAN APPROVAL

> Why: a node that pauses re-runs from its first line when resumed. Anything it did before pausing happens twice.

- Approval is its own node that calls `interrupt(...)`. The run resumes with `Command(resume=...)` on the same `conversation_id`.
- Everything in that node before `interrupt(...)` is safe to run twice.

## Forbidden in this directory

- No `deepagents`. No `create_agent` as the whole orchestration, and no `create_agent` outside `LlmRepository.run_agent`.
- No LLM call, repository call other than `ObservabilityRepository`, or business logic in the graph file.
- No node that mutates `state`, calls another node, or reads a client from `state`.
- No `RetryPolicy` or `error_handler` — a node never raises.
- No `handle_failure` node and no free-text failure message.
- No `InMemorySaver`.
- No formatted prompt text in `state`.
- No loop whose only exit is `recursion_limit`.

## REVIEW CHECKLIST

- [ ] Two files per agent; state and context in `schemas/agent_states.py`; `run_<agent>(state)` last in the graph file; a `run_agent` node passes `<agent>_<node_name>` (Section 1)
- [ ] Graph file is assembly and routing only; nodes registered under their function names (Section 2)
- [ ] Routing in conditional edges; `Command` and `Send` only for their cases; every loop exits on state (Section 2)
- [ ] Compiled once at module level with `name=<AGENT>_NAME` and `CheckpointRepository.saver`; `setup()` in `main.py`'s lifespan (Section 2)
- [ ] One step per node, decorated, returns only changed keys, never mutates `state` (Section 3)
- [ ] State: raw, minimal, reducers on keys written in the same step, no dependencies, carries `conversation_id` (Section 4)
- [ ] Failure update before `try`; routing retries up to `MAX_NODE_ATTEMPTS`, then `END`; `run_<agent>` returns `<Agent>Result` and calls `record_agent_outcome` (Section 5)
- [ ] Work before `interrupt(...)` is safe to repeat (Section 6)
