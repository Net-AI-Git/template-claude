import os
from collections.abc import Awaitable, Callable

import yaml
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import ModelRequest, ModelResponse, ToolCallLimitMiddleware, ToolCallRequest, wrap_model_call, wrap_tool_call
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool
from langchain_openai import ChatOpenAI
from langgraph.types import Command
from pydantic import BaseModel

from ..conts import LLM_SEED, LLM_TEMPERATURE, PROMPTS_DIR
from .observability_repository import ObservabilityRepository

load_dotenv()


class LlmRepository:

    chat_model = ChatOpenAI(base_url=os.getenv("LITELLM_API_BASE_URL"), api_key=os.getenv("LITELLM_API_KEY"), model=os.getenv("LLM_MODEL_NAME"),
                            temperature=LLM_TEMPERATURE, seed=LLM_SEED)

    @staticmethod
    async def record_model_step(request: ModelRequest, handler: Callable[[ModelRequest], Awaitable[ModelResponse]]) -> ModelResponse:
        ObservabilityRepository.set_attributes({"agent.step": len([message for message in request.messages if message.type == "ai"]) + 1})
        return await handler(request)

    @staticmethod
    async def record_tool_step(request: ToolCallRequest, handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command]]) -> ToolMessage | Command:
        ObservabilityRepository.set_attributes({"agent.step": len([message for message in request.state["messages"] if message.type == "ai"])})
        tool_result = await handler(request)
        ObservabilityRepository.record_tool_status(tool_result.status)
        return tool_result

    @staticmethod
    @ObservabilityRepository.trace
    def run_prompt(feature_name: str, user_content: list[dict], response_model: type[BaseModel], state: dict) -> BaseModel | None:
        prompt_response = None
        try:
            system_prompt = yaml.safe_load((PROMPTS_DIR / f"{feature_name}.yaml").read_text(encoding="utf-8"))["system_prompt"]
            messages = [{"role": "system", "content": [{"type": "text", "text": system_prompt}]}, {"role": "user", "content": user_content}]
            prompt_response = LlmRepository.chat_model.with_structured_output(response_model).invoke(messages)
        except Exception as err:
            ObservabilityRepository.record_error(err)
        return prompt_response

    @staticmethod
    @ObservabilityRepository.trace
    async def run_agent(feature_name: str, user_content: list[dict], tools: list[BaseTool], max_tool_calls: int, response_model: type[BaseModel], state: dict
                        ) -> BaseModel | None:
        agent_response = None
        try:
            system_prompt = yaml.safe_load((PROMPTS_DIR / f"{feature_name}.yaml").read_text(encoding="utf-8"))["system_prompt"]
            agent_middleware = [wrap_model_call(LlmRepository.record_model_step), wrap_tool_call(LlmRepository.record_tool_step),
                                ToolCallLimitMiddleware(run_limit=max_tool_calls, exit_behavior="error")]
            agent = create_agent(LlmRepository.chat_model, tools, system_prompt=system_prompt, response_format=response_model, middleware=agent_middleware)
            agent_input = {"messages": [{"role": "user", "content": user_content}]}
            agent_response = (await agent.ainvoke(agent_input, config={"run_name": feature_name}))["structured_response"]
        except Exception as err:
            ObservabilityRepository.record_error(err)
        return agent_response
