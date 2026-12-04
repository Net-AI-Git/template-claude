from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from ..conts import (AGENT_STOP_REASON_COMPLETED, AGENT_STOP_REASON_ERROR, EXAMPLE_AGENT_MAX_ITEMS, EXAMPLE_AGENT_MAX_STEPS, EXAMPLE_AGENT_NAME,
                     MAX_NODE_ATTEMPTS)
from ..repositories.checkpoint_repository import CheckpointRepository
from ..repositories.observability_repository import ObservabilityRepository
from ..schemas.agent_states import ExampleAgentContext, ExampleAgentState
from ..schemas.api import ExampleAgentResult
from .example_agent_nodes import answer_question, find_items


def route_after_find_items(state: ExampleAgentState) -> str:
    next_node = END
    if state["failed_node"] is None:
        next_node = "answer_question"
    elif state["attempt"] < MAX_NODE_ATTEMPTS:
        next_node = "find_items"
    ObservabilityRepository.set_attributes({"agent.route": next_node})
    return next_node


def route_after_answer_question(state: ExampleAgentState) -> str:
    next_node = END
    if state["failed_node"] is not None and state["attempt"] < MAX_NODE_ATTEMPTS:
        next_node = "answer_question"
    ObservabilityRepository.set_attributes({"agent.route": next_node})
    return next_node


def build_example_agent_graph() -> CompiledStateGraph:
    builder = StateGraph(ExampleAgentState, context_schema=ExampleAgentContext)
    builder.add_node("find_items", find_items)
    builder.add_node("answer_question", answer_question)
    builder.add_edge(START, "find_items")
    builder.add_conditional_edges("find_items", route_after_find_items)
    builder.add_conditional_edges("answer_question", route_after_answer_question)
    return builder.compile(name=EXAMPLE_AGENT_NAME, checkpointer=CheckpointRepository.saver)


EXAMPLE_AGENT_GRAPH = build_example_agent_graph()


@ObservabilityRepository.trace
def run_example_agent(state: ExampleAgentState) -> ExampleAgentResult:
    agent_result = ExampleAgentResult(answer=None, stop_reason=AGENT_STOP_REASON_ERROR, failed_node=None, attempts=None)
    try:
        config = {"configurable": {"thread_id": state["conversation_id"]}, "recursion_limit": EXAMPLE_AGENT_MAX_STEPS}
        with ObservabilityRepository.conversation(state["conversation_id"]):
            final_state = EXAMPLE_AGENT_GRAPH.invoke(state, config=config, context=ExampleAgentContext(max_items=EXAMPLE_AGENT_MAX_ITEMS))
        stop_reason = AGENT_STOP_REASON_ERROR if final_state["failed_node"] else AGENT_STOP_REASON_COMPLETED
        agent_result = ExampleAgentResult(answer=final_state["answer"], stop_reason=stop_reason, failed_node=final_state["failed_node"],
                                          attempts=final_state["attempt"] or None)
        ObservabilityRepository.record_agent_outcome(stop_reason, final_state["failed_node"], final_state["attempt"])
        ObservabilityRepository.record_agent_io(state["question"], agent_result.model_dump_json())
    except Exception as err:
        ObservabilityRepository.record_error(err)
    return agent_result
