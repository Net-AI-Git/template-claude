import logging

APP_PREFIX = "ai_service"
INPUT_ATTRIBUTE = f"{APP_PREFIX}.input"
OUTPUT_ATTRIBUTE = f"{APP_PREFIX}.output"
SERVICE_NAME_ATTRIBUTE = "service.name"
FUNCTION_NAME_ATTRIBUTE = "code.function.name"
ERROR_TYPE_ATTRIBUTE = "error.type"
CONVERSATION_ID_KEY = "gen_ai.conversation.id"
GEN_AI_OPERATION_NAME_ATTRIBUTE = "gen_ai.operation.name"
GEN_AI_AGENT_NAME_ATTRIBUTE = "gen_ai.agent.name"
GEN_AI_INPUT_MESSAGES_ATTRIBUTE = "gen_ai.input.messages"
GEN_AI_OUTPUT_MESSAGES_ATTRIBUTE = "gen_ai.output.messages"
INVOKE_AGENT_OPERATION = "invoke_agent"
AGENT_ROUTES = {"/api/example-agent/run": "example_agent"}
AGENT_STOP_REASON_ATTRIBUTE = f"{APP_PREFIX}.agent.stop_reason"
AGENT_FAILED_NODE_ATTRIBUTE = f"{APP_PREFIX}.agent.failed_node"
AGENT_ATTEMPTS_ATTRIBUTE = f"{APP_PREFIX}.agent.attempts"
AGENT_STOP_REASON_COMPLETED = "completed"
AGENT_STOP_REASON_ERROR = "error"
REPOSITORY_FAILED_ERROR_TYPE = "repository_failed"
AGENT_ERROR_TYPE_ATTRIBUTE = f"{APP_PREFIX}.agent.error_type"
AGENT_TOOL_ERRORS_ATTRIBUTE = f"{APP_PREFIX}.agent.tool_errors"
TOOL_ERROR_STATUS = "error"
TOOL_ERROR_TYPE = "tool_error"
HTTP_RESPONSE_START_EVENT = "http.response.start"
TRACE_CONTEXT_FIELD = "trace_context"
IGNORED_ARGUMENTS = ("self", "cls")
INSTRUMENTED_LIBRARIES = {"httpx": ("opentelemetry.instrumentation.httpx", "HTTPXClientInstrumentor"),
                          "httpx2": ("opentelemetry.instrumentation.httpx", "HTTPX2ClientInstrumentor"),
                          "requests": ("opentelemetry.instrumentation.requests", "RequestsInstrumentor"),
                          "aiohttp": ("opentelemetry.instrumentation.aiohttp_client", "AioHttpClientInstrumentor"),
                          "redis": ("opentelemetry.instrumentation.redis", "RedisInstrumentor"),
                          "openai": ("opentelemetry.instrumentation.openai", "OpenAIInstrumentor"),
                          "langchain_core": ("opentelemetry.instrumentation.langchain", "LangchainInstrumentor")}
AGENT_MIDDLEWARE_CLASS_PATH = "langchain.agents.middleware.types.AgentMiddleware"
AGENT_MIDDLEWARE_HOOKS = ("before_agent", "abefore_agent", "before_model", "abefore_model", "after_model", "aafter_model", "after_agent", "aafter_agent")
CREATE_AGENT_PATHS = (("langchain.agents.factory", "create_agent"), ("langchain.agents", "create_agent"))

TIMESTAMP_FIELD = "timestamp"
SEVERITY_FIELD = "severity_text"
BODY_FIELD = "body"
TRACE_ID_FIELD = "trace_id"
SPAN_ID_FIELD = "span_id"
EXCEPTION_TYPE_FIELD = "exception.type"
EXCEPTION_MESSAGE_FIELD = "exception.message"
EXCEPTION_STACKTRACE_FIELD = "exception.stacktrace"
METRIC_NAME_FIELD = "metric.name"
METRIC_UNIT_FIELD = "metric.unit"
METRIC_TYPE_FIELD = "metric.type"
METRIC_VALUE_FIELDS = ("value", "count", "sum", "min", "max")
NANOSECONDS_PER_SECOND = 1_000_000_000

APP_LOGGER_NAME = APP_PREFIX
APP_LOGGER_LEVEL = logging.INFO
LIBRARY_MIN_LEVEL = logging.WARNING
UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")
TELEMETRY_FAILURE_MESSAGE = "telemetry recording failed"

SERVICE_NAME_ENV_VAR = "OTEL_SERVICE_NAME"
CONTENT_CAPTURE_ENV_VAR = "TRACELOOP_TRACE_CONTENT"
