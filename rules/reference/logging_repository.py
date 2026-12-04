import logging
import sys
import traceback
from datetime import datetime, timezone
from typing import Any

import structlog
from opentelemetry import trace

from ..config import SERVICE_NAME
from ..conts import (APP_LOGGER_LEVEL, APP_LOGGER_NAME, BODY_FIELD, EXCEPTION_MESSAGE_FIELD, EXCEPTION_STACKTRACE_FIELD, EXCEPTION_TYPE_FIELD,
                     FUNCTION_NAME_ATTRIBUTE, LIBRARY_MIN_LEVEL, SERVICE_NAME_ATTRIBUTE, SEVERITY_FIELD, SPAN_ID_FIELD, TIMESTAMP_FIELD, TRACE_ID_FIELD,
                     UVICORN_LOGGERS)
from .tracing_repository import TracingRepository


class AppOrLibraryWarningFilter(logging.Filter):

    def filter(self, record: logging.LogRecord) -> bool:
        return record.name.startswith(APP_LOGGER_NAME) or record.levelno >= LIBRARY_MIN_LEVEL


class LoggingRepository:

    @staticmethod
    def build_log_record(logger: Any, method_name: str, event_dict: dict[str, Any]) -> dict[str, Any]:
        record = event_dict["_record"]
        log_record = {TIMESTAMP_FIELD: datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(timespec="milliseconds"),
                      SEVERITY_FIELD: record.levelname, BODY_FIELD: event_dict["event"], SERVICE_NAME_ATTRIBUTE: SERVICE_NAME,
                      FUNCTION_NAME_ATTRIBUTE: event_dict.get(FUNCTION_NAME_ATTRIBUTE, f"{record.name}.{record.funcName}")}
        span_context = trace.get_current_span().get_span_context()
        if span_context.is_valid:
            log_record[TRACE_ID_FIELD] = format(span_context.trace_id, "032x")
            log_record[SPAN_ID_FIELD] = format(span_context.span_id, "016x")
        exc_info = event_dict.get("exc_info") or record.exc_info
        if exc_info is True:
            exc_info = sys.exc_info()
        if exc_info and exc_info[0]:
            exception_class, exception, exception_traceback = exc_info
            log_record[EXCEPTION_TYPE_FIELD] = TracingRepository.exception_type_name(exception_class)
            log_record[EXCEPTION_MESSAGE_FIELD] = str(exception)
            log_record[EXCEPTION_STACKTRACE_FIELD] = "".join(traceback.format_exception(exception_class, exception, exception_traceback))
        return log_record

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(structlog.stdlib.ProcessorFormatter(processors=[build_log_record, structlog.processors.JSONRenderer(ensure_ascii=False, default=str)]))
    handler.addFilter(AppOrLibraryWarningFilter())
    logging.getLogger().handlers = [handler]
    logging.getLogger().setLevel(LIBRARY_MIN_LEVEL)
    for uvicorn_logger_name in UVICORN_LOGGERS:
        logging.getLogger(uvicorn_logger_name).handlers = []
        logging.getLogger(uvicorn_logger_name).propagate = True
    logging.getLogger(APP_LOGGER_NAME).setLevel(APP_LOGGER_LEVEL)
    structlog.configure(processors=[structlog.stdlib.ProcessorFormatter.wrap_for_formatter], logger_factory=structlog.stdlib.LoggerFactory(),
                        wrapper_class=structlog.stdlib.BoundLogger, cache_logger_on_first_use=True)
    app_logger = structlog.get_logger(APP_LOGGER_NAME)

    @staticmethod
    def log_error(err: BaseException, function_name: str) -> None:
        LoggingRepository.app_logger.error(f"{function_name} failed", exc_info=(type(err), err, err.__traceback__), **{FUNCTION_NAME_ATTRIBUTE: function_name})
