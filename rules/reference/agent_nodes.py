from langgraph.runtime import Runtime

from ..repositories.db_repository import DbRepository
from ..repositories.llm_repository import LlmRepository
from ..repositories.observability_repository import ObservabilityRepository
from ..schemas.agent_states import ExampleAgentContext, ExampleAgentState
from ..schemas.llm_responses import ExampleAnswer


@ObservabilityRepository.trace
def find_items(state: ExampleAgentState, runtime: Runtime[ExampleAgentContext]) -> dict:
    update = {"failed_node": "find_items", "attempt": state["attempt"] + 1}
    try:
        found_item_ids = DbRepository.search_items(state)
        if found_item_ids is not None:
            update = {"found_item_ids": found_item_ids[:runtime.context.max_items], "failed_node": None, "attempt": 0}
            ObservabilityRepository.set_attributes({"result.count": len(update["found_item_ids"])})
        if update["failed_node"] is not None:
            ObservabilityRepository.record_attempt_failure()
    except Exception as err:
        ObservabilityRepository.record_error(err)
    return update


@ObservabilityRepository.trace
def answer_question(state: ExampleAgentState, runtime: Runtime[ExampleAgentContext]) -> dict:
    update = {"failed_node": "answer_question", "attempt": state["attempt"] + 1}
    try:
        user_content = [
            {"type": "text", "text": f"<question>\n{state['question']}\n</question>"},
            {"type": "text", "text": f"<item_ids>\n{state['found_item_ids']}\n</item_ids>"},
        ]
        example_answer = LlmRepository.run_prompt("example_agent_answer", user_content, ExampleAnswer, state)
        if example_answer is not None:
            update = {"answer": example_answer.answer, "failed_node": None, "attempt": 0}
        if update["failed_node"] is not None:
            ObservabilityRepository.record_attempt_failure()
    except Exception as err:
        ObservabilityRepository.record_error(err)
    return update
