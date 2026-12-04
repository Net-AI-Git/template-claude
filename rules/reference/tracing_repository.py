import contextvars
import functools
import importlib
import importlib.util
import inspect
import json
import logging
import os
import sys
from collections.abc import Callable, Generator
from concurrent.futures import Executor, Future
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from opentelemetry import baggage, context, metrics, propagate, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.utils import unwrap
from opentelemetry.processor.baggage import BaggageSpanProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import ConsoleMetricExporter, MetricsData, PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ALWAYS_ON
from opentelemetry.trace import Span, Status, StatusCode
from pydantic import BaseModel

from ..config import SERVICE_NAME
from ..conts import (AGENT_ATTEMPTS_ATTRIBUTE, AGENT_ERROR_TYPE_ATTRIBUTE, AGENT_FAILED_NODE_ATTRIBUTE, AGENT_MIDDLEWARE_CLASS_PATH, AGENT_MIDDLEWARE_HOOKS,
                     AGENT_ROUTES, AGENT_STOP_REASON_ATTRIBUTE, AGENT_STOP_REASON_COMPLETED, AGENT_STOP_REASON_ERROR, AGENT_TOOL_ERRORS_ATTRIBUTE, APP_PREFIX,
                     CONVERSATION_ID_KEY, CREATE_AGENT_PATHS, ERROR_TYPE_ATTRIBUTE, FUNCTION_NAME_ATTRIBUTE, GEN_AI_AGENT_NAME_ATTRIBUTE,
                     GEN_AI_INPUT_MESSAGES_ATTRIBUTE, GEN_AI_OPERATION_NAME_ATTRIBUTE, GEN_AI_OUTPUT_MESSAGES_ATTRIBUTE, HTTP_RESPONSE_START_EVENT,
                     IGNORED_ARGUMENTS, INPUT_ATTRIBUTE, INSTRUMENTED_LIBRARIES, INVOKE_AGENT_OPERATION, METRIC_NAME_FIELD, METRIC_TYPE_FIELD,
                     METRIC_UNIT_FIELD, METRIC_VALUE_FIELDS, NANOSECONDS_PER_SECOND, OUTPUT_ATTRIBUTE, REPOSITORY_FAILED_ERROR_TYPE, SERVICE_NAME_ATTRIBUTE,
                     TELEMETRY_FAILURE_MESSAGE, TIMESTAMP_FIELD, TOOL_ERROR_STATUS, TOOL_ERROR_TYPE, TRACE_CONTEXT_FIELD)

LOGGER = logging.getLogger(__name__)
AGENT_ROOT_SPAN: contextvars.ContextVar[Span] = contextvars.ContextVar("agent_root_span")
AGENT_RUN_FACTS: contextvars.ContextVar[dict[str, Any]] = contextvars.ContextVar("agent_run_facts")


class TracingRepository:

    provider = TracerProvider(resource=Resource.create({SERVICE_NAME_ATTRIBUTE: SERVICE_NAME}), sampler=ALWAYS_ON)
    provider.add_span_processor(BaggageSpanProcessor(lambda baggage_key: baggage_key == CONVERSATION_ID_KEY))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    tracer = trace.get_tracer(__name__)
    metric_exporter = ConsoleMetricExporter(out=sys.stdout, formatter=lambda metrics_data: TracingRepository.metrics_to_json_lines(metrics_data))
    meter_provider = MeterProvider(resource=Resource.create({SERVICE_NAME_ATTRIBUTE: SERVICE_NAME}),
                                   metric_readers=[PeriodicExportingMetricReader(metric_exporter)])
    metrics.set_meter_provider(meter_provider)
    instrumentors = [getattr(importlib.import_module(module_name), class_name)() for library_name, (module_name, class_name) in INSTRUMENTED_LIBRARIES.items()
                     if importlib.util.find_spec(library_name) is not None]
    for instrumentor in instrumentors:
        instrumentor.instrument()
    for hook_name in AGENT_MIDDLEWARE_HOOKS:
        unwrap(AGENT_MIDDLEWARE_CLASS_PATH, hook_name)
    for module_path, function_name in CREATE_AGENT_PATHS:
        unwrap(module_path, function_name)

    @staticmethod
    def trace(function: Callable) -> Callable:
        span_name = function.__qualname__
        function_name = f"{function.__module__}.{function.__qualname__}"
        signature = inspect.signature(function)
        if inspect.iscoroutinefunction(function):
            @functools.wraps(function)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                with TracingRepository.function_span(span_name, function_name, signature, args, kwargs) as span:
                    result = await function(*args, **kwargs)
                    TracingRepository.record_output(span, result)
                    return result
            return async_wrapper

        @functools.wraps(function)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            with TracingRepository.function_span(span_name, function_name, signature, args, kwargs) as span:
                result = function(*args, **kwargs)
                TracingRepository.record_output(span, result)
                return result
        return wrapper

    @staticmethod
    @contextmanager
    def function_span(span_name: str, function_name: str, signature: inspect.Signature, args: tuple, kwargs: dict) -> Generator[Span]:
        with TracingRepository.tracer.start_as_current_span(span_name, record_exception=False, set_status_on_exception=False) as span:
            span.set_attribute(FUNCTION_NAME_ATTRIBUTE, function_name)
            TracingRepository.record_input(span, signature, args, kwargs)
            try:
                yield span
            except Exception as err:
                TracingRepository.mark_span_error(span, err)
                raise

    @staticmethod
    def record_input(span: Span, signature: inspect.Signature, args: tuple, kwargs: dict) -> None:
        try:
            bound_arguments = signature.bind(*args, **kwargs).arguments
            function_input = {name: value for name, value in bound_arguments.items() if name not in IGNORED_ARGUMENTS}
            span.set_attribute(INPUT_ATTRIBUTE, TracingRepository.serialize(function_input))
        except Exception:
            LOGGER.warning(TELEMETRY_FAILURE_MESSAGE, exc_info=True)

    @staticmethod
    def record_output(span: Span, result: Any) -> None:
        try:
            span.set_attribute(OUTPUT_ATTRIBUTE, TracingRepository.serialize(result))
        except Exception:
            LOGGER.warning(TELEMETRY_FAILURE_MESSAGE, exc_info=True)

    @staticmethod
    def serialize(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, default=TracingRepository.to_jsonable)

    @staticmethod
    def to_jsonable(value: Any) -> Any:
        if isinstance(value, BaseModel):
            return value.model_dump(mode="json", fallback=str)
        if isinstance(value, (set, frozenset)):
            return list(value)
        return str(value)

    @staticmethod
    def metrics_to_json_lines(metrics_data: MetricsData) -> str:
        metric_lines = []
        for resource_metrics in metrics_data.resource_metrics:
            for scope_metrics in resource_metrics.scope_metrics:
                for metric in scope_metrics.metrics:
                    for data_point in metric.data.data_points:
                        point_time = datetime.fromtimestamp(data_point.time_unix_nano / NANOSECONDS_PER_SECOND, tz=timezone.utc)
                        metric_record = {TIMESTAMP_FIELD: point_time.isoformat(timespec="milliseconds"), SERVICE_NAME_ATTRIBUTE: SERVICE_NAME,
                                         METRIC_NAME_FIELD: metric.name, METRIC_UNIT_FIELD: metric.unit, METRIC_TYPE_FIELD: type(metric.data).__name__,
                                         **dict(data_point.attributes)}
                        for value_field in METRIC_VALUE_FIELDS:
                            if hasattr(data_point, value_field):
                                metric_record[value_field] = getattr(data_point, value_field)
                        metric_lines.append(json.dumps(metric_record, ensure_ascii=False, default=str) + "\n")
        return "".join(metric_lines)

    @staticmethod
    def mark_span_error(span: Span, err: BaseException) -> None:
        error_type = TracingRepository.exception_type_name(type(err))
        span.set_status(Status(StatusCode.ERROR, str(err)))
        span.set_attribute(ERROR_TYPE_ATTRIBUTE, error_type)
        AGENT_RUN_FACTS.get({})[AGENT_ERROR_TYPE_ATTRIBUTE] = error_type

    @staticmethod
    def exception_type_name(exception_class: type[BaseException]) -> str:
        if exception_class.__module__ == "builtins":
            return exception_class.__qualname__
        return f"{exception_class.__module__}.{exception_class.__qualname__}"

    @staticmethod
    def set_attributes(attributes: dict[str, Any]) -> None:
        try:
            span = trace.get_current_span()
            for key, value in attributes.items():
                attribute_value = value if isinstance(value, (str, bool, int, float)) else TracingRepository.serialize(value)
                span.set_attribute(f"{APP_PREFIX}.{key}", attribute_value)
        except Exception:
            LOGGER.warning(TELEMETRY_FAILURE_MESSAGE, exc_info=True)

    @staticmethod
    @contextmanager
    def conversation(conversation_id: str) -> Generator[None]:
        token = context.attach(baggage.set_baggage(CONVERSATION_ID_KEY, conversation_id))
        try:
            yield
        finally:
            context.detach(token)

    @staticmethod
    def inject_trace_context(message: dict[str, Any]) -> dict[str, Any]:
        carrier: dict[str, str] = {}
        propagate.inject(carrier)
        return {**message, TRACE_CONTEXT_FIELD: carrier}

    @staticmethod
    @contextmanager
    def continue_trace(message: dict[str, Any]) -> Generator[None]:
        token = context.attach(propagate.extract(message[TRACE_CONTEXT_FIELD]))
        try:
            yield
        finally:
            context.detach(token)

    @staticmethod
    def subprocess_env() -> dict[str, str]:
        carrier: dict[str, str] = {}
        propagate.inject(carrier)
        return {**os.environ, **{key.upper(): value for key, value in carrier.items()}}

    @staticmethod
    def submit_with_context(executor: Executor, function: Callable, *args: Any, **kwargs: Any) -> Future:
        return executor.submit(contextvars.copy_context().run, function, *args, **kwargs)

    @staticmethod
    def instrument_app(app: Any) -> None:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        FastAPIInstrumentor.instrument_app(app, server_request_hook=TracingRepository.mark_agent_root,
                                           client_response_hook=TracingRepository.write_agent_outcome)

    @staticmethod
    def mark_agent_root(span: Span, scope: dict[str, Any]) -> None:
        try:
            agent_name = AGENT_ROUTES.get(scope["path"])
            if agent_name is not None:
                span.set_attribute(GEN_AI_OPERATION_NAME_ATTRIBUTE, INVOKE_AGENT_OPERATION)
                span.set_attribute(GEN_AI_AGENT_NAME_ATTRIBUTE, agent_name)
                AGENT_ROOT_SPAN.set(span)
                AGENT_RUN_FACTS.set({AGENT_STOP_REASON_ATTRIBUTE: AGENT_STOP_REASON_ERROR, AGENT_TOOL_ERRORS_ATTRIBUTE: 0})
        except Exception:
            LOGGER.warning(TELEMETRY_FAILURE_MESSAGE, exc_info=True)

    @staticmethod
    def record_agent_io(agent_input: str, agent_output: str) -> None:
        try:
            input_messages = [{"role": "user", "parts": [{"type": "text", "content": agent_input}]}]
            output_messages = [{"role": "assistant", "parts": [{"type": "text", "content": agent_output}], "finish_reason": "stop"}]
            AGENT_ROOT_SPAN.get().set_attribute(GEN_AI_INPUT_MESSAGES_ATTRIBUTE, json.dumps(input_messages, ensure_ascii=False))
            AGENT_ROOT_SPAN.get().set_attribute(GEN_AI_OUTPUT_MESSAGES_ATTRIBUTE, json.dumps(output_messages, ensure_ascii=False))
        except Exception:
            LOGGER.warning(TELEMETRY_FAILURE_MESSAGE, exc_info=True)

    @staticmethod
    def record_agent_outcome(stop_reason: str, failed_node: str | None, attempts: int) -> None:
        try:
            agent_run_facts = AGENT_RUN_FACTS.get()
            agent_run_facts[AGENT_STOP_REASON_ATTRIBUTE] = stop_reason
            if stop_reason != AGENT_STOP_REASON_COMPLETED:
                agent_run_facts.update({AGENT_FAILED_NODE_ATTRIBUTE: failed_node, AGENT_ATTEMPTS_ATTRIBUTE: attempts})
                trace.get_current_span().set_status(Status(StatusCode.ERROR, stop_reason))
        except Exception:
            LOGGER.warning(TELEMETRY_FAILURE_MESSAGE, exc_info=True)

    @staticmethod
    def write_agent_outcome(span: Span, scope: dict[str, Any], message: dict[str, Any]) -> None:
        try:
            agent_run_facts = AGENT_RUN_FACTS.get(None)
            if agent_run_facts is not None and message["type"] == HTTP_RESPONSE_START_EVENT:
                root_span = AGENT_ROOT_SPAN.get()
                stop_reason = agent_run_facts[AGENT_STOP_REASON_ATTRIBUTE]
                if stop_reason == AGENT_STOP_REASON_COMPLETED:
                    root_span.set_attributes({AGENT_STOP_REASON_ATTRIBUTE: stop_reason,
                                              AGENT_TOOL_ERRORS_ATTRIBUTE: agent_run_facts[AGENT_TOOL_ERRORS_ATTRIBUTE]})
                else:
                    root_span.set_attributes(agent_run_facts)
                    root_span.set_status(Status(StatusCode.ERROR, stop_reason))
        except Exception:
            LOGGER.warning(TELEMETRY_FAILURE_MESSAGE, exc_info=True)

    @staticmethod
    def record_tool_status(tool_status: str) -> None:
        try:
            if tool_status == TOOL_ERROR_STATUS:
                span = trace.get_current_span()
                span.set_status(Status(StatusCode.ERROR, TOOL_ERROR_TYPE))
                span.set_attribute(ERROR_TYPE_ATTRIBUTE, TOOL_ERROR_TYPE)
                AGENT_RUN_FACTS.get()[AGENT_TOOL_ERRORS_ATTRIBUTE] += 1
        except Exception:
            LOGGER.warning(TELEMETRY_FAILURE_MESSAGE, exc_info=True)

    @staticmethod
    def record_attempt_failure() -> None:
        try:
            span = trace.get_current_span()
            span.set_status(Status(StatusCode.ERROR, REPOSITORY_FAILED_ERROR_TYPE))
            span.set_attribute(ERROR_TYPE_ATTRIBUTE, REPOSITORY_FAILED_ERROR_TYPE)
        except Exception:
            LOGGER.warning(TELEMETRY_FAILURE_MESSAGE, exc_info=True)
