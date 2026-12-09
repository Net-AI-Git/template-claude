from .tracing_repository import TracingRepository


class ObservabilityRepository:

    trace = staticmethod(TracingRepository.trace)
    record_error = staticmethod(TracingRepository.record_error)
    set_attributes = staticmethod(TracingRepository.set_attributes)
    conversation = staticmethod(TracingRepository.conversation)
    trace_headers = staticmethod(TracingRepository.trace_headers)
    inject_trace_context = staticmethod(TracingRepository.inject_trace_context)
    continue_trace = staticmethod(TracingRepository.continue_trace)
    submit_with_context = staticmethod(TracingRepository.submit_with_context)
    instrument_app = staticmethod(TracingRepository.instrument_app)
    record_agent_outcome = staticmethod(TracingRepository.record_agent_outcome)
    record_attempt_failure = staticmethod(TracingRepository.record_attempt_failure)
    record_tool_status = staticmethod(TracingRepository.record_tool_status)
