import contextvars
import logging
import traceback
from collections.abc import Callable, Generator
from concurrent.futures import Executor, Future
from contextlib import contextmanager
from typing import Any

from langsmith import Client
from langsmith.middleware import TracingMiddleware
from langsmith.run_helpers import get_current_run_tree, traceable, tracing_context
from langsmith.run_trees import RunTree, configure

from ..config import IS_TRACING_ENABLED, PROJECT_NAME
from ..conts import (AGENT_ATTEMPTS_KEY, AGENT_ERROR_TYPE_KEY, AGENT_FAILED_NODE_KEY, AGENT_STOP_REASON_COMPLETED, AGENT_STOP_REASON_ERROR,
                     AGENT_STOP_REASON_KEY, AGENT_TOOL_ERRORS_KEY, APP_PREFIX, ERROR_TYPE_KEY, REPOSITORY_FAILED_ERROR_TYPE, TELEMETRY_FAILURE_MESSAGE,
                     THREAD_ID_KEY, TOOL_ERROR_STATUS, TOOL_ERROR_TYPE, TRACE_CONTEXT_FIELD)

LOGGER = logging.getLogger(__name__)
AGENT_RUN_FACTS: contextvars.ContextVar[dict[str, Any]] = contextvars.ContextVar("agent_run_facts")


class TracingRepository:

    client = Client(tracing_sampling_rate=1.0, hide_inputs=False, hide_outputs=False, hide_metadata=False)
    configure(client=client, enabled=IS_TRACING_ENABLED, project_name=PROJECT_NAME)

    @staticmethod
    def trace(function: Callable) -> Callable:
        return traceable(name=function.__qualname__)(function)

    @staticmethod
    def record_error(err: BaseException) -> None:
        try:
            error_type = TracingRepository.exception_type_name(type(err))
            TracingRepository.mark_run_error(get_current_run_tree(), error_type, "".join(traceback.format_exception(err)))
        except Exception:
            LOGGER.warning(TELEMETRY_FAILURE_MESSAGE, exc_info=True)

    @staticmethod
    def mark_run_error(run: RunTree | None, error_type: str, error_text: str) -> None:
        if run:
            run.error = error_text
            run.add_metadata({ERROR_TYPE_KEY: error_type})
        AGENT_RUN_FACTS.get({})[AGENT_ERROR_TYPE_KEY] = error_type

    @staticmethod
    def exception_type_name(exception_class: type[BaseException]) -> str:
        if exception_class.__module__ == "builtins":
            return exception_class.__qualname__
        return f"{exception_class.__module__}.{exception_class.__qualname__}"

    @staticmethod
    def set_attributes(attributes: dict[str, Any]) -> None:
        try:
            current_run = get_current_run_tree()
            if current_run:
                current_run.add_metadata({f"{APP_PREFIX}.{key}": value for key, value in attributes.items()})
        except Exception:
            LOGGER.warning(TELEMETRY_FAILURE_MESSAGE, exc_info=True)

    @staticmethod
    @contextmanager
    def conversation(conversation_id: str) -> Generator[None]:
        agent_run = get_current_run_tree()
        if agent_run:
            agent_run.add_metadata({THREAD_ID_KEY: conversation_id})
        token = AGENT_RUN_FACTS.set({AGENT_STOP_REASON_KEY: AGENT_STOP_REASON_ERROR, AGENT_TOOL_ERRORS_KEY: 0})
        try:
            with tracing_context(metadata={THREAD_ID_KEY: conversation_id}):
                yield
        finally:
            if agent_run:
                TracingRepository.write_agent_outcome(agent_run)
            AGENT_RUN_FACTS.reset(token)

    @staticmethod
    def record_agent_outcome(stop_reason: str, failed_node: str | None, attempts: int) -> None:
        try:
            agent_run_facts = AGENT_RUN_FACTS.get()
            agent_run_facts[AGENT_STOP_REASON_KEY] = stop_reason
            if stop_reason != AGENT_STOP_REASON_COMPLETED:
                agent_run_facts.update({AGENT_FAILED_NODE_KEY: failed_node, AGENT_ATTEMPTS_KEY: attempts})
        except Exception:
            LOGGER.warning(TELEMETRY_FAILURE_MESSAGE, exc_info=True)

    @staticmethod
    def write_agent_outcome(agent_run: RunTree) -> None:
        try:
            agent_run_facts = AGENT_RUN_FACTS.get()
            if agent_run_facts[AGENT_STOP_REASON_KEY] == AGENT_STOP_REASON_COMPLETED:
                agent_run.add_metadata({AGENT_STOP_REASON_KEY: AGENT_STOP_REASON_COMPLETED, AGENT_TOOL_ERRORS_KEY: agent_run_facts[AGENT_TOOL_ERRORS_KEY]})
            else:
                agent_run.add_metadata(agent_run_facts)
                agent_run.error = agent_run.error or agent_run_facts[AGENT_STOP_REASON_KEY]
        except Exception:
            LOGGER.warning(TELEMETRY_FAILURE_MESSAGE, exc_info=True)

    @staticmethod
    def record_tool_status(tool_status: str) -> None:
        try:
            if tool_status == TOOL_ERROR_STATUS:
                TracingRepository.mark_run_error(get_current_run_tree(), TOOL_ERROR_TYPE, TOOL_ERROR_TYPE)
                AGENT_RUN_FACTS.get()[AGENT_TOOL_ERRORS_KEY] += 1
        except Exception:
            LOGGER.warning(TELEMETRY_FAILURE_MESSAGE, exc_info=True)

    @staticmethod
    def record_attempt_failure() -> None:
        try:
            TracingRepository.mark_run_error(get_current_run_tree(), REPOSITORY_FAILED_ERROR_TYPE, REPOSITORY_FAILED_ERROR_TYPE)
        except Exception:
            LOGGER.warning(TELEMETRY_FAILURE_MESSAGE, exc_info=True)

    @staticmethod
    def trace_headers() -> dict[str, str]:
        current_run = get_current_run_tree()
        return current_run.to_headers() if current_run else {}

    @staticmethod
    def inject_trace_context(message: dict[str, Any]) -> dict[str, Any]:
        return {**message, TRACE_CONTEXT_FIELD: TracingRepository.trace_headers()}

    @staticmethod
    @contextmanager
    def continue_trace(message: dict[str, Any]) -> Generator[None]:
        with tracing_context(parent=message[TRACE_CONTEXT_FIELD]):
            yield

    @staticmethod
    def submit_with_context(executor: Executor, function: Callable, *args: Any, **kwargs: Any) -> Future:
        return executor.submit(contextvars.copy_context().run, function, *args, **kwargs)

    @staticmethod
    def instrument_app(app: Any) -> None:
        app.add_middleware(TracingMiddleware)
