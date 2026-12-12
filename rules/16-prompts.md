---
paths:
  - "**/src/prompts/**/*"
---

# prompts/ — Prompt Standards

> This file carries only what a prompt file contains.

## SECTION 1: THE PROMPT FILE
- Each prompt lives in `prompts/<feature_name>.yaml` with two keys: `inputs` — the `state` keys it reads, each with type and an example value; `system_prompt` — the prompt text as a block scalar (`|`).
- No JSON / Jinja2 / `string.Template`, no `PromptManager`.

## SECTION 2: SYSTEM PROMPT TEXT FORMAT

> Why: Anthropic's prompting best practices separate a prompt's parts with XML tags by content type, and mark fixed
> ROLE / TASK / RULES boilerplate and long rule lists as written for older models: a list flattens priority and cuts
> each instruction from its reason. The model generalises from a reason, and reads a bare instruction literally.

- Divide the prompt with XML tags, in this order, leaving out a tag with nothing in it:
  1. `<role>` — one sentence.
  2. `<context>` — who the users are, what the product needs from the answer and why, and what an input tag holds when its name does not say it.
  3. `<instructions>` — what to do.
  4. `<examples>` — see Section 3.
- Write `<instructions>` as short paragraphs, one per topic, each instruction with its reason. A numbered list only where the order decides the outcome.
- Say what to do and why, at normal volume — no capitalised `MUST`, `NEVER`, `CRITICAL`.
- A prohibition only against a failure seen on the model the service runs, with its reason.
- State the scope of each instruction explicitly: the model applies it only where the text says.
- A prompt never names or describes an MCP tool — everything about a tool lives in its description ([`19-tools.md`](19-tools.md) Section 3).
- The system prompt is plain text in the YAML file — no placeholders. Only the user message uses an f-string for variable injection.
- The prompt's own indentation inside the YAML block scalar is part of the text the model reads. Never reflow, dedent or re-wrap it to satisfy a code-formatting rule.

## SECTION 3: EXAMPLES
- 3 to 5 examples, each in `<example>` inside `<examples>`, labeled as illustrative, varied so that no pattern repeats across all of them.
- Include at least one edge case (e.g. an empty input).
- Examples are illustrative, written for the prompt. They MUST NOT be taken from any evaluation or test set the prompt is measured on.

## SECTION 4: INPUTS
- The code wraps every input in its own XML tag in the user message, named for what it holds: `f"<question>\n{state['question']}\n</question>"`.
- The prompt refers to an input by its tag name — no uppercase domain terms, no definitions block.

## SECTION 5: RESPONSE FORMAT
- The output shape and the meaning of each field live only in `<ResponseModel>` (`Field(description=...)`), enforced through structured output. The prompt does not restate keys, types or the output format.
