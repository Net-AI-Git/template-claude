import logging
import sys

from opentelemetry import trace

from ..conts import TELEMETRY_FAILURE_MESSAGE
from .logging_repository import LoggingRepository
from .tracing_repository import TracingRepository

LOGGER = logging.getLogger(__name__)


class ObservabilityRepository:

    trace = staticmethod(TracingRepository.trace)
    set_attributes = staticmethod(TracingRepository.set_attributes)
    conversation = staticmethod(TracingRepository.conversation)
    inject_trace_context = staticmethod(TracingRepository.inject_trace_context)
    continue_trace = staticmethod(TracingRepository.continue_trace)
    subprocess_env = staticmethod(TracingRepository.subprocess_env)
    submit_with_context = staticmethod(TracingRepository.submit_with_context)
    instrument_app = staticmethod(TracingRepository.instrument_app)
    record_agent_io = staticmethod(TracingRepository.record_agent_io)
    record_agent_outcome = staticmethod(TracingRepository.record_agent_outcome)
    record_attempt_failure = staticmethod(TracingRepository.record_attempt_failure)
    record_tool_status = staticmethod(TracingRepository.record_tool_status)

    @staticmethod
    def record_error(err: BaseException) -> None:
        caller_frame = sys._getframe(1)
        function_name = f"{caller_frame.f_globals['__name__']}.{caller_frame.f_code.co_qualname}"
        try:
            TracingRepository.mark_span_error(trace.get_current_span(), err)
            LoggingRepository.log_error(err, function_name)
        except Exception:
            LOGGER.warning(TELEMETRY_FAILURE_MESSAGE, exc_info=True)
