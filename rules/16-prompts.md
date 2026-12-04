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
- Wrap the entire prompt in `[INSTRUCTIONS]...[/INSTRUCTIONS]`.
- Section headers MUST appear in this exact order, exact casing, exact wording:
  1. `[DEFINITIONS]...[/DEFINITIONS]` — domain terms (see Section 4).
  2. `ROLE:` — one sentence.
  3. `TASK:` — what to do.
  4. `RULES:` — numbered or bulleted strict rules.
  5. `[EXAMPLE 01]...[/EXAMPLE_01]` — concrete input/output (see Section 3).
- Do NOT use variations like `STRICT RULES:`, `CRITICAL RULE:`, `ANSWER FORMAT:`, `RESPONSE:`.
- A prompt never names or describes an MCP tool — everything about a tool lives in its description ([`19-tools.md`](19-tools.md) Section 3).
- The system prompt is plain text in the YAML file — no placeholders. Only the user message uses an f-string for variable injection.
- The prompt's own indentation inside the YAML block scalar is part of the text the model reads. Never reflow, dedent or re-wrap it to satisfy a code-formatting rule.

## SECTION 3: EXAMPLES
- Use `[EXAMPLE 01]...[/EXAMPLE_01]` (two-digit numbered).
- Include at least one empty / edge-case example (e.g. `Answer: []`).
- Examples are illustrative, written for the prompt. They MUST NOT be taken from any evaluation or test set the prompt is measured on.

## SECTION 4: DEFINITIONS
- When the prompt uses domain-specific terms the LLM cannot infer, include a `[DEFINITIONS]` block at the top of `[INSTRUCTIONS]`.
- Domain terms appear in **UPPERCASE** throughout the prompt (definitions, rules, task, examples).
- Only define terms specific to this domain — not common English words. Terms not in the definitions list MUST NOT be uppercased.

## SECTION 5: RESPONSE FORMAT
- The output shape and the meaning of each field live only in `<ResponseModel>` (`Field(description=...)`), enforced through structured output. The prompt does not restate keys, types or the output format.
