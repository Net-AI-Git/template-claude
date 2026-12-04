from dataclasses import dataclass
from typing import TypedDict


class ExampleAgentState(TypedDict):
    conversation_id: str
    question: str
    found_item_ids: list[str]
    answer: str | None
    failed_node: str | None
    attempt: int


@dataclass(frozen=True)
class ExampleAgentContext:
    max_items: int
