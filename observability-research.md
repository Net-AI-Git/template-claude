<div dir="rtl" align="right">

# מחקר Observability למערכות סוכנים — חומר גלם לחוקים

> מסמך זה הוא חומר עבודה, ואינו חוק. ממנו נבחר מה נכנס ל-`rules/05-error-and-logging.md`, ל-`rules/12-repositories.md` סעיף E ולחוק הסוכנים העתידי (LangGraph / MCP). כאשר נסיים לגזור ממנו חוקים, נמחק אותו או נעביר אותו.
>
> מבנה: סעיפים 1–10 מתארים רק את מה שהמקורות (סעיף 13) מגדירים או ממליצים. סעיף 11 הוא היחיד שמתאר את החוקים והקוד הקיימים ומשווה אותם להמלצות. סעיף 12 מרכז את ההחלטות.
>
> סימונים: 💡 סינתזה שלי, שאין מקור שמגדיר אותה ישירות · 🟡 דורש החלטה · 🔬 דורש אימות ב-POC מול OpenSearch.
>
> נבדק מול המקורות ב-2026-11-14. מוסכמות GenAI של OTel עדיין בסטטוס Development ומשתנות, ולכן כל שם attribute מאומת מחדש לפני שהוא נכנס לחוק.

---

## 1. מונחים

| מונח | הסבר |
|---|---|
| Log record | רשומה בודדת על אירוע. לפי מודל הנתונים של OTel יש לה `Timestamp`, `SeverityText`, `Body`, `Attributes`, `TraceId`, `SpanId` ו-`Resource`. |
| Structured log | לוג שהוא אובייקט JSON עם שדות קבועים, במקום שורת טקסט חופשית. אפשר לסנן ולספור לפי שדה. |
| Trace | כל מה שקרה בטיפול בבקשה אחת, מקצה לקצה, כעץ. מזוהה ב-`trace_id`. |
| Span | צומת אחד בעץ: פעולה עם התחלה, סוף, שם, סטטוס ו-attributes. מזוהה ב-`span_id` ומצביע על ההורה ב-`parent_span_id`. |
| Root span | ה-span הראשון ב-trace, בלי הורה. בסוכן הוא מייצג תור אחד של משתמש. |
| Span kind | סוג ה-span: `SERVER` (קיבלתי בקשה), `CLIENT` (שלחתי בקשה החוצה), `INTERNAL` (עבודה פנימית). |
| Span status | אחד מ-`UNSET` / `OK` / `ERROR`. לפי OTel, פעולה שהסתיימה בלי שגיאה נשארת `UNSET`, ופעולה שנכשלה מקבלת `ERROR`. |
| `error.type` | attribute יציב (Stable) ב-OTel שמסווג את סוג השגיאה, למשל שם המחלקה של ה-exception. |
| Attributes | זוגות key/value על span או על log record. כאן נשמרים IDs, שם מודל, טוקנים ושם כלי. |
| Resource attributes | שדות שמתארים את התהליך כולו ולא אירוע בודד: `service.name`, `deployment.environment.name`. |
| Span event | נקודת זמן בתוך span, למשל ניסיון חוזר, בלי לפתוח span חדש. |
| Span link | קישור בין spans שאינם הורה וילד, למשל job שמעבד הודעה מתור. |
| Context | ה-span הפעיל כרגע. ב-Python הוא מוחזק ב-`contextvars`, וממנו span חדש יודע מי ההורה שלו. |
| Context propagation | העברת ה-context בין threads, תהליכים ושירותים, כך שה-trace לא נשבר לכמה עצים. |
| `traceparent` | כותרת W3C שנושאת את ה-context ב-HTTP: `00-<trace_id 32 hex>-<span_id 16 hex>-<flags>`. |
| Baggage | זוגות key/value שעוברים עם ה-context לכל השירותים בהמשך (כותרת `baggage`). |
| Session / Conversation | אוסף traces של אותה שיחה רב-תורית. ב-OTel השדה הוא `gen_ai.conversation.id`. |
| Correlation ID | מזהה שמחבר אירועים של אותה בקשה. ב-OTel את התפקיד הזה ממלא `trace_id`. |
| Semantic conventions | שמות attributes מוסכמים ב-OTel (`gen_ai.*`, `http.*`, `exception.*`), כדי שכלים יבינו את הנתונים בלי קונפיגורציה. |
| Instrumentor | ספרייה שעוטפת ספרייה אחרת (OpenAI, LangChain, httpx) ומייצרת spans אוטומטית. |
| OTLP | הפרוטוקול שבו ה-SDK שולח spans, logs ו-metrics. |
| Collector | תהליך ביניים שמקבל OTLP, מסנן ומפזר לכמה backends. |
| Data Prepper | שכבת ה-ingest של OpenSearch. המעבד `otel_trace_raw` כותב spans לאינדקס `otel-v1-apm-span-*`. |
| Sampling | החלטה אילו traces לשמור. Head מחליט בתחילת ה-trace; Tail מחליט בסופו, ולכן יכול לשמור את כל השגיאות. |
| Cardinality | מספר הערכים השונים בשדה. שם span שמכיל ID יוצר cardinality אינסופית ושובר אגרגציות. |
| `flat_object` | סוג שדה ב-OpenSearch ששומר אובייקט JSON שלם כשדה אחד, בלי לפתוח mapping לכל מפתח. |

---

## 2. איך הכל מתחבר — היררכיית המזהים

<div dir="ltr" align="left">

```
session   gen_ai.conversation.id            many turns
 └─ trace   trace_id                        one turn / one request
     └─ root span   invoke_agent <agent>    main agent
         ├─ span    chat <model>            LLM call
         ├─ span    execute_tool <tool>     tool call (gen_ai.tool.call.id)
         │   └─ span invoke_agent <sub>     sub-agent nests under the tool that spawned it
         └─ log record (trace_id, span_id)  points at the span it was written in
```

</div>

| מזהה | מי יוצר | איפה נשמר | איך עובר | למה |
|---|---|---|---|---|
| `gen_ai.conversation.id` | הלקוח בתור הראשון; חוזר בכל בקשה 💡 | attribute על spans של סוכן וכלי | בגוף הבקשה, ומשם ב-baggage | קיבוץ ל-Sessions ב-OpenSearch Agent Traces |
| `trace_id` | ה-SDK, כשנפתח root span | כל span; כל log record | אוטומטית ב-context; בין שירותים ב-`traceparent` | עץ אחד לבקשה |
| `span_id` / `parent_span_id` | ה-SDK, בכל span | span; log record | אוטומטית | מיקום בעץ |
| `gen_ai.tool.call.id` | המודל, בתשובת tool call | span ה-execute_tool | instrumentor 🔬 | מחבר בין "המודל ביקש" ל-"הכלי רץ" |
| `gen_ai.agent.name` | הקוד | spans של invoke_agent ו-execute_tool | instrumentor או קוד 🔬 | איזה סוכן החליט |
| `service.name` | משתנה `OTEL_SERVICE_NAME` | resource של כל span ו-log | אוטומטית | איזה שירות כתב את ה-span או הלוג |

- **מזהה משימה נוסף** (למשל `<app>.task.id`) 💡 מוצדק רק כשמשימה חוצה כמה traces: תור בלי `traceparent` בהודעה, resume מ-checkpoint, או ריצה חוזרת של cron. הוא מוצדק גם כשהמזהה נשמר מחוץ לטלמטריה, ב-DB או בתשובה ללקוח. בכל מקרה אחר הוא כפילות של `trace_id`. גם כשהוא מוצדק, הוא עובר ב-baggage או בהודעה, ולא כפרמטר בכל פונקציה.

---

## 3. עטיפת פונקציה

**לפי תיעוד OTel Python**, span נפתח בדרך כלל כ-span הנוכחי, עם `start_as_current_span`, בתור context manager או decorator. בצורת `with` ה-span נסגר אוטומטית כשהבלוק נגמר, בכל דרך יציאה: return, exception או סוף הפונקציה.

**לפי מוסכמת recording-errors של OTel**, כשפעולה נכשלת:

- **הסטטוס:** ה-span מקבל `ERROR`, ותיאור הסטטוס הוא הודעת ה-exception. לא מומלץ לשכפל לתיאור את קוד הסטטוס או את `error.type`.
- **הסוג:** על ה-span נכתב `error.type`, שהוא שם המחלקה של ה-exception.
- **ה-exception עצמו** נרשם כ-log record, ולא כ-event על ה-span: מוסכמת ה-exception כ-span event הוצאה משימוש (deprecated). לא מומלץ לרשום את אותו exception יותר מפעם אחת.
- **שגיאה שטופלה או ש-retry תיקן** לא נרשמת על ה-span של הפעולה הכוללת. ה-span של הניסיון שנכשל עצמו כן מסומן `ERROR` (סעיף 5.2).

<div dir="ltr" align="left">

```python
import logging

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

tracer = trace.get_tracer(__name__)
logger = logging.getLogger(__name__)


def run_feature(task_data):
    with tracer.start_as_current_span("run_feature", record_exception=False) as span:   # closes on every exit path
        feature_result = None
        try:
            rows = fetch_rows(task_data)
            span.set_attribute("myapp.result.count", len(rows))
            feature_result = build_result(rows)
        except Exception as err:
            span.set_status(Status(StatusCode.ERROR, str(err)))                       # description = exception message
            span.set_attribute("error.type", f"{type(err).__module__}.{type(err).__qualname__}")
            logger.exception("run_feature failed")                                    # the exception, recorded once, as a log record
        return feature_result
```

</div>

- **`record_exception=False`:** ב-SDK של Python ברירת המחדל של `start_as_current_span` רושמת את ה-exception כ-span event. כיבוי שלה שומר על "פעם אחת, כ-log record".
- **שם ה-span** הוא שם הפעולה, ולא מכיל מזהה, מספר או קלט, כדי שה-cardinality תישאר נמוכה.
- **תוכן מלא** של קלט ופלט נכתב ב-attributes של התוכן שהמוסכמה מגדירה (`gen_ai.input.messages` וכו'), ולא ב-attribute משלנו. אצלנו הם דולקים תמיד (סעיף 14.3). ב-template ברירת המחדל של אינדקס ה-spans, string attribute נשמר כ-keyword עם `ignore_above: 256` 🔬, ולכן שדות שמסננים לפיהם (IDs, enums, ספירות) נכתבים בנוסף כ-attributes קצרים ונפרדים.

---

## 4. Structured log

**לפי OTel**, ל-log record יש מודל נתונים קבוע, ולפורמט JSON שאינו OTLP יש שמות מוגדרים לשדות ההקשר: `trace_id`, `span_id` ו-`trace_flags`, ברמת השורש של ה-JSON, ב-hex באותיות קטנות. שלושתם אופציונליים, ו-`trace_flags` לא נכתב אצלנו (סעיף 14). ה-exception נרשם בשדות `exception.type`, `exception.message` ו-`exception.stacktrace`.

<div dir="ltr" align="left">

```json
{"timestamp": "2026-11-14T10:32:05.123+00:00", "severity_text": "ERROR", "body": "run_feature failed", "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736", "span_id": "00f067aa0ba902b7", "service.name": "my-service", "code.function.name": "run_feature", "exception.type": "httpx.ReadTimeout", "exception.message": "read timed out", "exception.stacktrace": "Traceback (most recent call last): ..."}
```

</div>

<div dir="ltr" align="left">

```python
import json
import logging
import os
import traceback
from datetime import datetime, timezone

from opentelemetry import trace


class JsonFormatter(logging.Formatter):

    def format(self, record):
        span_context = trace.get_current_span().get_span_context()
        log_record = {"timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(timespec="milliseconds"),
                      "severity_text": record.levelname,
                      "body": record.getMessage(),
                      "service.name": os.getenv("OTEL_SERVICE_NAME"),
                      "code.function.name": record.funcName}
        if span_context.is_valid:
            log_record.update({"trace_id": format(span_context.trace_id, "032x"), "span_id": format(span_context.span_id, "016x")})
        if record.exc_info:
            log_record.update({"exception.type": f"{record.exc_info[0].__module__}.{record.exc_info[0].__qualname__}", "exception.message": str(record.exc_info[1]), "exception.stacktrace": "".join(traceback.format_exception(*record.exc_info))})
        return json.dumps(log_record, ensure_ascii=False, default=str)
```

</div>

**כללי כתיבה:**

1. **שדות ההקשר** נקראים `trace_id` ו-`span_id`, ברמת השורש (מפרט OTel לפורמטים שאינם OTLP). `trace_flags` לא נכתב (סעיף 14).
2. **ה-`timestamp`** הוא זמן האירוע במקור. לפי מודל הנתונים, `Timestamp` הוא "הזמן שבו האירוע קרה, לפי שעון המקור", ואילו `ObservedTimestamp` הוא הזמן שבו מערכת האיסוף קלטה אותו. זמן האיסוף אינו תחליף.
3. **ה-exception** נכתב בשדות `exception.type` (שם מחלקה מלא), `exception.message` ו-`exception.stacktrace`, ולא כמחרוזת אחת.
4. **שורה אחת היא אובייקט JSON אחד.** ה-stack trace נכתב בתוך `exception.stacktrace`, ואסור שיודפס כשורות נפרדות, אחרת ה-collector שובר אותו לכמה רשומות.
5. **לשם שדה יש תמיד אותו טיפוס.** ב-OpenSearch הערך הראשון שנכנס קובע את ה-mapping, ומסמך עם טיפוס אחר נדחה ב-`mapper_parsing_exception`, כלומר הלוג נעלם בשקט 🔬.
6. **מפתחות דינמיים מפוצצים את ה-mapping:** כל מפתח חדש הופך לשדה, עד `index.mapping.total_fields.limit` (ברירת מחדל 1000). אובייקט עם מפתחות משתנים נשמר כ-`flat_object` או כמחרוזת JSON.
7. **אסורים סודות:** API keys, סיסמאות ו-connection strings. על תוכן ועל PII אין הגבלה (סעיף 14.4). המפרט מזהיר ש-`exception.message` עלול להכיל URL עם token.
8. **שורה לא נשארת ב-buffer:** stdout בקונטיינר עובר buffering, ולכן ה-handler עושה flush אחרי כל שורה. `logging.StreamHandler` עושה זאת כברירת מחדל.

**הדרך מה-stdout לאינדקס:** stdout → collector (Fluent Bit או OTel Collector `filelog`) → פענוח JSON (למשל `parse_json` ב-Data Prepper) → אינדקס לוגים. שורה שאינה JSON תקין, למשל אזהרה של ספרייה, נכנסת כמחרוזת גולמית.

---

## 5. מה לתעד בסוכן

### 5.1 Spans לפי מוסכמות OTel GenAI

| פעולה | שם ה-span | Kind | Required | Conditionally / Recommended | Opt-In (תוכן) |
|---|---|---|---|---|---|
| `invoke_agent` | `invoke_agent {gen_ai.agent.name}` | INTERNAL | `gen_ai.operation.name` | `gen_ai.agent.name`, `gen_ai.conversation.id`, `error.type`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.response.finish_reasons` | `gen_ai.input.messages`, `gen_ai.output.messages`, `gen_ai.system_instructions`, `gen_ai.tool.definitions` |
| `chat` | `chat {gen_ai.request.model}` | CLIENT | `gen_ai.operation.name`, `gen_ai.provider.name` | `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.*`, `gen_ai.response.finish_reasons`, `error.type` | `gen_ai.input.messages`, `gen_ai.output.messages` |
| `execute_tool` | `execute_tool {gen_ai.tool.name}` | INTERNAL | `gen_ai.operation.name`, `gen_ai.tool.name` | `gen_ai.tool.call.id`, `gen_ai.agent.name`, `gen_ai.conversation.id`, `error.type`, `gen_ai.tool.type` | `gen_ai.tool.call.arguments`, `gen_ai.tool.call.result` |

- **ב-OpenSearch Agent Traces** חובה `gen_ai.operation.name` ו-`gen_ai.provider.name`, וערכי הפעולה המוכרים הם `chat`, `invoke_agent`, `execute_tool`, `create_agent`, `text_completion`, `embeddings`, `retrieval`.
- **מי מייצר אותם:** instrumentors שכותבים את מוסכמות `gen_ai.*`. 🔬 צריך לוודא ב-POC שה-instrumentor שנבחר כותב `gen_ai.operation.name` גם על spans של סוכן וכלי, ולא רק על קריאות LLM.

### 5.2 שדות שהמוסכמות לא מכסות

- **מרחב שמות (לפי מוסכמת השמות של OTel):** attribute פנימי מקבל קידומת של שם האפליקציה, בתנאי שהשם ייחודי בארגון ולא מתנגש ב-namespace קיים של OTel (למשל `myapp.agent.stop_reason`). attribute שעשוי לשמש גם מחוץ לארגון מקבל קידומת של reverse domain (`com.acme.…`). לא משתמשים ב-namespace קיים של OTel (`gen_ai.`, `otel.`) לשדות משלנו.
- **השדות עצמם** 💡 הם סינתזה שלי, על בסיס ההמלצה של Anthropic לנטר "decision patterns" (סעיף 10.1):

| attribute | על איזה span | למה |
|---|---|---|
| `<app>.agent.stop_reason` | root | ערך מתוך `completed` / `max_steps` / `error` / `guardrail` / `handoff`. הגעה ל-max steps נראית כמו הצלחה. |
| `<app>.agent.step` | chat / execute_tool | מספר הצעד בלולאה, כדי לזהות לולאות. |
| `<app>.agent.route` | router | איזה ענף או סוכן-משנה נבחר. |
| `<app>.result.count` | כלי / retrieval | הבחנה בין "ריק" ל-"נכשל". |

- **retry בקוד שלנו** הוא קריאה נוספת, עם span משלה. כל ניסיון שנכשל נרשם כ-span עם `ERROR` ושורת לוג, ולא כ-span event. זה תואם את OTel, שממליצים על span לכל ניסיון. retry פנימי של ספרייה או של שירות אחר אינו בתחום.

---

## 6. העברת מזהים

### 6.1 בתוך התהליך

- **קוד סינכרוני ו-asyncio:** ה-context של OTel Python יושב ב-`contextvars`, ו-`asyncio.create_task` מעתיק אותו לילד, כך שהעץ נשמר אוטומטית.
- **Threads** לא מעתיקים context. ב-`ThreadPoolExecutor` ה-span בתוך ה-thread הופך ל-root של trace חדש, והעץ נשבר. התיקון: עותק context נפרד לכל `submit`, כי Context אחד לא יכול לרוץ בשני threads במקביל (`RuntimeError`).

<div dir="ltr" align="left">

```python
import contextvars

futures = [executor.submit(contextvars.copy_context().run, process_item, item) for item in items]
```

</div>

- **חלופה:** החבילה `opentelemetry-instrumentation-threading`.

### 6.2 בין שירותים (HTTP)

- **אוטומטית:** `HTTPXClientInstrumentor` / `RequestsInstrumentor` בצד השולח מזריקים `traceparent`, ו-`FastAPIInstrumentor` בצד המקבל מחלץ אותו ופותח span מסוג SERVER.
- **ידנית**, למשל לתור או ל-gRPC בלי instrumentor:

<div dir="ltr" align="left">

```python
from opentelemetry.propagate import inject, extract

headers = {}
inject(headers)                                   # sender: adds traceparent (+ baggage)
httpx.post(url, json=payload, headers=headers)

parent_context = extract(request.headers)         # receiver
with tracer.start_as_current_span("handle_request", context=parent_context):
    ...
```

</div>

- **ברירת המחדל** של `OTEL_PROPAGATORS` היא `tracecontext,baggage`, כך שגם baggage עובר.

### 6.3 דרך תור

- **אותו מנגנון:** היצרן מריץ `inject` לתוך שדה בהודעה, והצרכן מריץ `extract` ופותח span נפרד לכל הודעה. ה-span של הצרכן הוא ילד של ההקשר שבהודעה או מחובר אליו ב-span link (לפי `Span link` בסעיף 1). לולאת צריכה אינסופית לא עטופה ב-span אחד, כי span נשלח רק כשהוא נסגר.

### 6.4 לתהליך-בן (subprocess, Claude Code, Agent SDK)

- **משתנה הסביבה** `TRACEPARENT` הוא הדרך. Claude Code קורא אותו בריצות `-p` וב-Agent SDK, ומעביר אותו לכל פקודת Bash שהוא מריץ.

<div dir="ltr" align="left">

```python
carrier = {}
inject(carrier)
subprocess.run(command, env={**os.environ, "TRACEPARENT": carrier["traceparent"]})

parent_context = extract({"traceparent": os.environ["TRACEPARENT"]})   # child side
```

</div>

### 6.5 MCP

- 🔬 **לאמת** שה-instrumentor של MCP מעביר context לשרת ה-MCP. אחרת, ה-spans של השרת יוצרים trace נפרד ולא מופיעים מתחת ל-`execute_tool`.

### 6.6 Session id על כל span

- **Baggage יחד עם BaggageSpanProcessor** מעתיק את ה-session id לכל span בתהליך ובכל השירותים בהמשך, בלי להעביר פרמטר נוסף בכל שכבה. החבילה: `opentelemetry-processor-baggage`.

<div dir="ltr" align="left">

```python
from opentelemetry import baggage, context
from opentelemetry.processor.baggage import BaggageSpanProcessor

provider.add_span_processor(BaggageSpanProcessor(lambda key: key == "gen_ai.conversation.id"))   # bootstrap

token = context.attach(baggage.set_baggage("gen_ai.conversation.id", conversation_id))         # request entry
...
context.detach(token)
```

</div>

- **אזהרה:** baggage נשלח בכותרת לכל קריאה יוצאת, כולל ספקים חיצוניים. לכן מותר להכניס אליו רק מזהה אטום (UUID), ולעולם לא PII.
- **סינון:** הפרדיקט מסנן מפתח אחד בלבד. `ALLOW_ALL_BAGGAGE_KEYS` היה מעתיק ל-spans כל baggage שלקוח חיצוני שולח.
- **חלופה:** Data Prepper ממפה `session.id` ל-`gen_ai.conversation.id` 🔬.

---

## 7. כשלים שקטים בסוכן 💡

> הטבלה היא סינתזה שלי. המקורות נותנים את השדות (`gen_ai.response.finish_reasons`, `gen_ai.response.model`, `error.type`) ואת העיקרון של Anthropic, לנטר דפוסי החלטה. הם לא נותנים רשימת מצבים.

| מצב | למה הוא שקט | מה לרשום |
|---|---|---|
| הלולאה הגיעה ל-max steps | הסוכן מחזיר תשובה חלקית שנראית תקינה | `<app>.agent.stop_reason="max_steps"` על ה-root |
| כלי החזיר ריק | המודל ממשיך וממציא | `<app>.result.count=0` על span הכלי |
| fallback בפענוח תשובת LLM | ערך ברירת מחדל נראה כמו תשובה | attribute שמסמן שה-fallback שומש, יחד עם הסיבה |
| `finish_reason` הוא `length` או `content_filter` | טקסט חתוך או ריק | `gen_ai.response.finish_reasons` |
| שגיאת כלי מוחזרת למודל כטקסט | ה-framework בולע את ה-exception וה-span ירוק | 🔬 לוודא ש-`error.type` נרשם גם כש-LangGraph `ToolNode` מחזיר את השגיאה כהודעה |
| retry בקוד שלנו שהצליח בסוף | התוצאה הסופית תקינה, והכשל הראשון נעלם | span לכל ניסיון; ניסיון שנכשל מסומן `ERROR` עם שורת לוג |
| היסטוריה קוצרה (context trimming) | הסוכן "שוכח" | `<app>.agent.context_truncated=true` |
| מודל גיבוי | האיכות ירדה בלי שגיאה | `gen_ai.response.model` שונה מ-`gen_ai.request.model` |
| guardrail חסם | תשובה כללית במקום תשובה | `<app>.agent.stop_reason="guardrail"` |

---

## 8. תוכן ופרטיות

- **ב-OTel GenAI** כל attribute שמכיל תוכן (`gen_ai.input.messages`, `gen_ai.output.messages`, `gen_ai.system_instructions`, `gen_ai.tool.call.arguments`, `gen_ai.tool.call.result`) מוגדר Opt-In, כלומר כבוי כברירת מחדל.
- **בררת המחדל אצל Anthropic** היא מבנה בלבד. ב-Claude Code התוכן מושחר (`<REDACTED>`) עד שמדליקים במפורש `OTEL_LOG_USER_PROMPTS`, `OTEL_LOG_TOOL_DETAILS` או `OTEL_LOG_TOOL_CONTENT`. במערכת ה-research הם מנטרים דפוסי החלטה בלי לנטר תוכן שיחות.
- **ההחלטה אצלנו (סעיפים 14.3, 14.4):** אין שום הגבלה על תוכן. זו מערכת פנימית, והכל נשלח ונשמר במלואו, בלי השחרה ובלי קיצוץ: IDs, שמות, ספירות, טוקנים, סטטוסים, prompts, תשובות, הוראות מערכת, וארגומנטים ותוצאות של כלים.
- **בלי קיצוץ:** `OTEL_ATTRIBUTE_VALUE_LENGTH_LIMIT` לא מוגדר. ב-OTel SDK ברירת המחדל היא ללא מגבלת אורך.
- **תמונות ו-base64** נשמרים במלואם, מחוץ ל-span, ועל ה-span נשמרת הפניה: המוסכמה מגדירה `gen_ai.input.messages_ref` ו-`gen_ai.output.messages_ref`. זה לא קיצוץ, כי התוכן כולו נשמר, רק במקום אחר, כדי שערך ענק לא יפיל batch שלם (הטבלה למטה).

**מגבלות טכניות שנשארות גם בלי מגבלת מדיניות.** משאבים לא מוגבלים לא מבטלים אותן, ולכן כל אחת מהן מטופלת:

| איפה | מה קורה | הטיפול |
|---|---|---|
| שדה keyword ב-OpenSearch | ערך מעל `ignore_above` (256 ב-template ברירת המחדל 🔬) נשמר אבל לא נמצא בחיפוש. keyword בלי `ignore_above` נדחה מעל 32,766 בייט (מגבלת Lucene), והמסמך כולו אובד | mapping מסוג `text` לשדות תוכן |
| בקשת OTLP ל-Collector / Data Prepper | יש מגבלת גודל לבקשה, ו-batch שחורג ממנה נדחה כולו, כולל spans קטנים שהיו בו 🔬 | ערכים ענקיים מחוץ ל-span (`_ref`), והגדלת המגבלה בתיאום עם DevOps |
| `http.max_content_length` של OpenSearch | 100MB לבקשה כברירת מחדל | אותו טיפול |

---

## 9. איך מפענחים — PPL

- **לפני כל שאילתה** בודקים את הנתיב האמיתי: `GET otel-v1-apm-span-*/_mapping`. ב-Data Prepper ה-attributes יושבים תחת `span.attributes.`, ונקודות בשם המפתח עשויות להפוך ל-`@`, למשל `span.attributes.gen_ai@operation@name` 🔬. השדות העליונים קבועים: `traceId`, `spanId`, `parentSpanId`, `name`, `serviceName`, `startTime`, `durationInNanos`, `status.code` (ב-Data Prepper הערך מספרי, ו-2 הוא ERROR 🔬).

<div dir="ltr" align="left">

```
# from an ERROR log record to its full trace
source = <logs-index> | where severity_text = 'ERROR' | fields trace_id, `exception.type`, `code.function.name`
source = otel-v1-apm-span-* | where traceId = '4bf92f3577b34da6a3ce929d0e0e4736' | sort startTime | fields spanId, parentSpanId, name, durationInNanos, `status.code`

# root agent spans (one row per agent run)
source = otel-v1-apm-span-* | where (parentSpanId = '' or isnull(parentSpanId)) and isnotnull(`span.attributes.gen_ai@operation@name`)

# failing tools, grouped by tool
source = otel-v1-apm-span-* | where `span.attributes.gen_ai@operation@name` = 'execute_tool' and `status.code` = 2 | stats count() by `span.attributes.gen_ai@tool@name`

# errors grouped by type
source = otel-v1-apm-span-* | where `status.code` = 2 | stats count() by `span.attributes.error@type`

# one session, turn by turn
source = otel-v1-apm-span-* | where `span.attributes.gen_ai@conversation@id` = '<id>' and (parentSpanId = '' or isnull(parentSpanId)) | sort startTime
```

</div>

---

## 10. איך Anthropic עושים את זה

### 10.1 מערכת ה-Research הרב-סוכנית (פורסם 13.6.2025)

- **הבעיה:** סוכנים אינם דטרמיניסטיים בין ריצות, גם עם אותו prompt. משתמשים דיווחו שהסוכן "לא מוצא מידע ברור", והצוות לא ראה למה.
- **הפתרון:** "full production tracing", שאפשר לאבחן למה סוכנים נכשלים ולתקן באופן שיטתי.
- **הדגש:** מעבר ל-observability רגיל, הם מנטרים decision patterns ו-interaction structures, בלי לנטר את תוכן השיחות, כדי לשמור על פרטיות.
- **התאוששות:** במקום restart, הם ממשיכים מהנקודה שבה קרתה השגיאה, עם retry ו-checkpoints קבועים.
- **פריסה:** rainbow deployments, כלומר גרסה ישנה וחדשה רצות במקביל והתעבורה עוברת בהדרגה.
- **הערכה:** התחילו מכ-20 שאילתות שמייצגות שימוש אמיתי, עם LLM judge שנותן ציון 0.0–1.0 ו-pass/fail לפי rubric, ובנוסף בדיקה ידנית שמוצאת מקרי קצה שה-evals מפספסים.

### 10.2 הטלמטריה של Claude Code (תיעוד רשמי)

<div dir="ltr" align="left">

```
claude_code.interaction                 root span per user prompt
├── claude_code.llm_request             one per API call (model, latency, tokens)
├── claude_code.hook
└── claude_code.tool
    ├── claude_code.tool.blocked_on_user    waiting for permission
    ├── claude_code.tool.execution          the work itself
    └── subagent llm_request / tool spans   sub-agent nests under the tool span
```

</div>

- **מזהים:** `session.id` על כל span ואירוע; `prompt.id` מחבר prompt לכל האירועים שאחריו; `tool_use_id` מחבר את span הכלי לאירועי `tool_result` / `tool_decision`.
- **סטטוס:** רק `llm_request`, `tool.execution` ו-`hook` מסומנים `ERROR` בכשל, ושאר ה-spans נשארים `UNSET`.
- **ניסיון חוזר** נרשם כ-span event בשם `gen_ai.request.attempt` עם `client_request_id`.
- **Propagation:** כותרת `traceparent` נשלחת לכל קריאה ל-API ולכל קריאת HTTP MCP. `TRACEPARENT` מועבר לכל תהליך Bash, ו-`TRACEPARENT` נכנס נקלט בריצות `-p` / SDK, כך שהסוכן מופיע בתוך ה-trace של האפליקציה שקוראת לו.
- **אירועים מחוברים ל-trace:** כל log event של Claude Code נושא `trace_id` ו-`span_id` של ה-span הפעיל.
- **פרטיות:** תוכן מושחר כברירת מחדל ומקוצץ ב-60KB עם סימן קיצוץ.
- **עמידות:** כשל ב-export שקט כברירת מחדל, כלומר הטלמטריה לעולם לא מפילה את הסוכן. נתונים נשלחים ב-batch; ביציאה נקייה מתבצע flush מוגבל בזמן, ותהליך שנהרג מאבד את מה שב-buffer.

### 10.3 העקרונות שעולים מזה

| הפרקטיקה של Anthropic | העיקרון לתכנון |
|---|---|
| root span לכל תור | trace אחד לכל בקשה או תור, וכל השאר ילדים שלו |
| סוכן-משנה מתחת ל-span הכלי שהפעיל אותו | delegation נראית כענף באותו עץ, ולא כ-trace נפרד |
| `session.id` על כל span | מזהה שיחה על כל span, כדי לקבץ תורות |
| `tool_use_id` כמפתח join | `gen_ai.tool.call.id` מחבר בין החלטת המודל לביצוע הכלי |
| תוכן opt-in, מבנה תמיד | לא מאמצים: אצלנו התוכן נשלח תמיד (סעיף 14.3) |
| `traceparent` בין תהליכים ושירותים | סעיף 6 |
| retry כ-span event | לא מאמצים: event בתוך span ירוק מסתיר את הכשל. אצלנו כל ניסיון הוא span, וניסיון שנכשל מסומן `ERROR` (סעיף 5.2) |
| `ERROR` רק על spans שבאמת נכשלו | span הורה לא נצבע אדום בגלל ילד שהשגיאה שלו טופלה |
| הפרדת זמן המתנה מזמן ביצוע | המתנה (אישור אנושי, תור) היא span נפרד מהעבודה |
| טלמטריה שלא מפילה את האפליקציה | כשל ב-export או בכתיבת לוג נבלע ולא מגיע לקוד העסקי |
| flush לפני יציאה | `TracerProvider` עושה shutdown ב-`atexit`; SIGTERM בלי handler הורג את Python בלי `atexit` 🔬 |
| ניטור דפוסי החלטה בלי תוכן | דפוסי החלטה לפי סעיף 5.2; אצלנו יחד עם התוכן המלא (סעיף 14.4) |

---

## 11. השוואה מול החוקים והקוד הקיימים

> נבדק מול `rules/04`, `rules/12` סעיף E, `rules/reference/*.py` והשירות היחיד שקיים היום. העותקים שלו של `observability_repository.py` ו-`tracing_repository.py` זהים ל-reference.

### 11.1 טבלת פערים

| נושא | חוקים / קוד היום | המקורות ממליצים | פער |
|---|---|---|---|
| פתיחה וסגירה של span | `log_event` STARTING / FINISHED ידני, מחסנית spans ב-`ContextVar` | `start_as_current_span`, שנסגר בכל דרך יציאה | ידני; span נשאר פתוח אם FINISHED מדולג (ממצאים 1, 7) |
| רישום שגיאה על span | `record_exception` (span event) + סטטוס ERROR עם `repr(err)` | סטטוס ERROR עם הודעת ה-exception + `error.type`; בלי span event | אין `error.type`; span event שהוצא משימוש; התיאור משכפל את הסוג (ממצא 9) |
| רישום ה-exception | גם span event וגם שורת לוג | פעם אחת, כ-log record | נרשם פעמיים (ממצא 9) |
| שדות ההקשר בלוג | `traceId`, `spanId` | `trace_id`, `span_id` (`trace_flags` לא נכתב, סעיף 14) | שמות שונים |
| Sampling | אין הגדרה; ברירת המחדל `parentbased_always_on` | `always_on` (סעיף 14) | trace שמגיע עם דגל `00` לא נשמר |
| זמן בלוג | `04` סעיף 7: בלי timestamp; הזמן מה-pipeline | `timestamp` של זמן האירוע במקור | חסר |
| חומרה | `level` | `severity_text` (מודל הנתונים) | שם שונה |
| שם הפונקציה | `process` | `code.function.name` | שם שונה |
| ה-exception בלוג | `content.error` = `repr(err)` | `exception.type`, `exception.message`, `exception.stacktrace` | מחרוזת אחת, בלי stack trace |
| תוכן ב-span | `content` = כל `task_data` כמחרוזת JSON | attributes ספציפיים, ותוכן ב-attributes של המוסכמה (דולקים תמיד, סעיף 14.3) | תוכן ב-attribute משלנו ולא בשמות התקניים (D10) |
| Correlation ID | `flow_id` בכל קריאה ל-`log_event` ובכל חתימת פונקציה; `uuid4` חדש בכל בקשה | `trace_id` | כפילות (ממצא 8) |
| Instrumentors | `12` E דורש אחד לכל ספרייה; בקוד אין אף אחד | instrumentor לכל ספרייה | סתירה בין חוק לקוד (ממצא 3) |
| Propagation בין שירותים | אין; ה-route לא מחלץ `traceparent` | `traceparent` | חסר |
| Propagation דרך תור | `push_to_queue` שולח רק payload | `inject` בהודעה, span לכל הודעה | חסר (ממצאים 1–2) |
| attributes ייעודיים | אין דרך לכתוב attribute מהקוד | `span.set_attribute` | חסר (D1) |
| ריק מול כשל | `04` סעיף 3: ספירה ב-`content` | attribute ייעודי | סתירה פנימית (ממצא 4) |
| שמות attributes משלנו | `flow_id`, `content` בלי קידומת | קידומת אפליקציה | חסר |
| קיצוץ | `OTEL_ATTRIBUTE_VALUE_LENGTH_LIMIT` ב-`.env.example` | בלי קיצוץ (סעיף 14.4) | המשתנה מקצץ בשקט, וצריך להסיר אותו |
| Session id | אין | `gen_ai.conversation.id` ב-baggage | חסר, שלב הסוכנים |

### 11.2 ממצאים בקוד ובחוקים

1. **span שלא נסגר לעולם:** `RedisRepository.pull_from_queue` פותח span ב-STARTING ונכנס ל-`while True`. span נשלח רק כשהוא נסגר, ולכן הוא לא יגיע ל-OpenSearch לעולם. בנוסף, כל ה-spans של ה-callbacks הופכים לילדים שלו, כך שכל ההודעות שהצרכן מעבד אי פעם נכנסות ל-trace אחד ענק.
2. **הקשר לא עובר דרך התור:** `push_to_queue` שולח `json.dumps(payload)` בלבד, בלי `traceparent`, ולכן הצרכן לא יכול לחבר את עבודתו ל-trace של היצרן.
3. **סתירה בין חוק לקוד:** `12` סעיף E דורש instrumentor לכל ספרייה ש-`TracingRepository` מייבא, אבל אין אף אחד, והחבילות לא מותקנות. כתוצאה מכך אין span של SERVER לבקשת HTTP, ואין spans לקריאות Redis ו-OpenAI. לפי `01` סעיף 3, הסתירה מחכה להכרעה.
4. **סתירה פנימית ב-`04`:** סעיף 3 אומר ש"ספירה ב-`content` מספיקה בדרך כלל" כדי להבחין בין ריק לכשל, ואילו סעיף 7 מחייב `content=task_data` כמו שהוא, בלי dict שנבחר ידנית. החוקים לא אומרים לאן הספירה נכנסת.
5. **הפרה של `04` סעיף 6:** `OpenAIEmbeddingsRepository.generate_embeddings` קורא ל-`log_event` בלי `level`, ולכן ב-ERROR נכתב `"level": null`. ה-`CLAUDE.md` של השירות מסמן את הקובץ כ-stub שלא בשימוש.
6. **ערך פגום בקצה:** שורת לוג שנכתבת בלי span פעיל, למשל כש-`log_event` עצמו נכשל, מקבלת `traceId` של אפסים. לפי ההמלצה, שדות ההקשר פשוט לא נכתבים כשאין span תקין.
7. **קינון שגוי אחרי כשל:** אם `start_span` נכשל, ה-FINISHED של אותה פונקציה סוגר את ה-span של ההורה, ומשם העץ מקונן לא נכון. `start_as_current_span` לא חשוף לזה, כי הסגירה קשורה לבלוק ולא למחסנית משותפת.
8. **`flow_id` הוא כפילות של `trace_id`:** אף מקור (OTel, OpenSearch, Anthropic) לא מגדיר מזהה כזה. ה-route מייצר `uuid4` חדש בכל בקשה, שלא נשמר ולא מוחזר, ולכן הוא אחד-לאחד עם `trace_id`. החוקים מחייבים להעביר אותו כפרמטר בכל פונקציה, עבודה ש-context של OTel עושה בלי פרמטר.
9. **רישום שגיאה שלא לפי המוסכמה:** `TracingRepository.mark_span_error` קורא ל-`record_exception`, כלומר רושם span event, מוסכמה שהוצאה משימוש. אחריו `log_event` כותב שורת לוג, כך שאותו exception נרשם פעמיים. בנוסף, לא נכתב `error.type`, ותיאור הסטטוס הוא `repr(err)`, שמשכפל את הסוג לתוך התיאור.

---

## 12. החלטות פתוחות ומועמדים לחוקים

**החלטות פתוחות — מחליטים בסוף, אחרי שכל המסמך נלמד**

- **D1 — attributes ייעודיים ל-span:** איך קוד עסקי כותב attribute (ספירה, `stop_reason`) בלי לקרוא ל-OTel ישירות, שהרי `12` E מתיר רק `log_event`.
- **D2 — סתירת ה-instrumentors (ממצא 3):** להוסיף instrumentors לשירות לפי החוק, או לרכך את החוק עד שלב הסוכנים.
- **D3 — תור (ממצאים 1–2):** `traceparent` בהודעה, ו-span לכל הודעה כילד או כ-link.
- **D4 — אובייקטים עם מפתחות משתנים באינדקס:** `flat_object` או מחרוזת JSON.
- **D6 — `flow_id` (ממצא 8):** הסרה מ-`04`, מ-`12` סעיף E, מ-`log_event`, מ-`TracingRepository` ומחתימות הפונקציות.
- **D7 — מנגנון פתיחה וסגירה של span (ממצאים 1, 7):** להמשיך עם STARTING / FINISHED ידני, או לעבור ל-`start_as_current_span` שנסגר בכל דרך יציאה, ואיך זה מתיישב עם `04` סעיף 1 ו-`12` סעיף E.
- **D8 — סכמת שורת הלוג:** לעבור לשמות של OTel (`timestamp`, `severity_text`, `trace_id`, `span_id`, `code.function.name`, `exception.*`), כולל ביטול "בלי timestamp" ב-`04` סעיף 7.
- **D9 — רישום שגיאה (ממצא 9):** `error.type` ותיאור סטטוס לפי המוסכמה, ו-exception פעם אחת, כ-log record בלבד.
- **D10 — `content` על ה-span:** להמשיך לכתוב את כל `task_data` ב-attribute משלנו, או לכתוב attributes ספציפיים ולהשאיר את התוכן ל-attributes של המוסכמה, שדולקים תמיד (סעיף 14.3).

**`05-error-and-logging.md`**

- [ ] 🟡 כשל שקט של סוכן (סעיף 7) נרשם עם `stop_reason`; הגעה ל-max steps אינה הצלחה.
- [ ] 🟡 אסור להכניס ID או קלט לשם span.
- [ ] 🟡 שדה לוג שומר טיפוס קבוע; stack trace רק בתוך `exception.stacktrace`.
- [ ] 🟡 עבודה ב-thread נשלחת עם `contextvars.copy_context().run`.
- [ ] 🟡 retry בקוד שלנו: כל ניסיון הוא span, וניסיון שנכשל מסומן `ERROR` עם שורת לוג, ולא span event.

**`12-repositories.md` סעיף E**

- [ ] 🟡 `BaggageSpanProcessor` עם פרדיקט ל-`gen_ai.conversation.id` בלבד.
- [ ] 🟡 `deployment.environment.name` חובה ב-`OTEL_RESOURCE_ATTRIBUTES`.
- [ ] 🟡 instrumentor ל-HTTP client ול-FastAPI, כדי ש-`traceparent` יעבור בין שירותים.
- [ ] 🟡 `OTEL_ATTRIBUTE_VALUE_LENGTH_LIMIT` לא מוגדר; תוכן נשלח במלואו (סעיף 14.4).

**חוק הסוכנים העתידי**

- [ ] 🟡 כל סוכן נושא `gen_ai.agent.name`; כל root נושא `gen_ai.conversation.id` ו-`stop_reason`.
- [ ] 🟡 שדות משלנו תחת קידומת אפליקציה בלבד, ולעולם לא תחת namespace של OTel.
- [ ] 🟡 תוכן (`gen_ai.input.messages` וכו') דולק תמיד, בכל הסביבות (סעיף 14.3).
- [ ] 🟡 ציון הביטחון (`12` D.6) נכתב גם כ-attribute.

**תשתית — לא חוקים, תיאום עם DevOps**

- [ ] 🔬 index template: `flat_object` לאובייקטים עם מפתחות משתנים; `gen_ai.conversation.id` כ-keyword.
- [ ] 🔬 נתיבי attributes באינדקס ה-spans (`@` או נקודה) וסוג `status.code`.
- [ ] 🔬 מה ה-instrumentor שנבחר כותב בפועל על spans של סוכן, כלי ו-MCP.

---

## 13. מקורות

- **Anthropic** — [How we built our multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system)
- **Claude Code** — [Monitoring usage](https://code.claude.com/docs/en/monitoring-usage), [Agent SDK observability](https://code.claude.com/docs/en/agent-sdk/observability)
- **OTel GenAI** — [semantic-conventions-genai](https://github.com/open-telemetry/semantic-conventions-genai): `gen-ai-agent-spans.md`, `execute-tool.md`
- **OTel כללי** — [Recording errors](https://github.com/open-telemetry/semantic-conventions/blob/main/docs/general/recording-errors.md), [Exceptions on spans (deprecated)](https://github.com/open-telemetry/semantic-conventions/blob/main/docs/exceptions/exceptions-spans.md), [Attribute naming](https://github.com/open-telemetry/semantic-conventions/blob/main/docs/general/naming.md)
- **OTel Logs** — [Logs data model](https://github.com/open-telemetry/opentelemetry-specification/blob/main/specification/logs/data-model.md), [Trace context in non-OTLP log formats](https://github.com/open-telemetry/opentelemetry-specification/blob/main/specification/compatibility/logging_trace_context.md)
- **OTel Python** — [Instrumentation](https://opentelemetry.io/docs/languages/python/instrumentation/)
- **OpenSearch** — [Agent tracing](https://docs.opensearch.org/3.8/observing-your-data/agent-traces/agent-tracing/), [AI Observability](https://observability.opensearch.org/docs/ai-observability/agent-tracing/)
- **W3C** — [Trace Context](https://www.w3.org/TR/trace-context/), [Baggage](https://www.w3.org/TR/baggage/)

---

## 14. החלטות שהתקבלו

> פרק זה מרכז החלטות שכבר התקבלו, ולא פתוחות לדיון בסעיף 12. החלטות נוספות יתווספו כאן.

### 14.1 כל המידע נשלח תמיד — בלי sampling

- **ההחלטה:** כל trace, כל span וכל log record נשלחים, תמיד, בלי דגימה בשום שכבה.
- **ה-sampler:** `OTEL_TRACES_SAMPLER=always_on`. ברירת המחדל של OTel היא `parentbased_always_on`, שמכבדת את החלטת הקורא. לכן בקשה נכנסת עם `traceparent` שהדגל שלו `00` לא נשמרת, גם אם השירות שלנו רוצה לשמור הכל.
- **ה-pipeline:** ב-Collector וב-Data Prepper אין processor של דגימה (`probabilistic_sampler`, `tail_sampling`). זה דורש תיאום עם DevOps.
- **תור ה-export:** `BatchSpanProcessor` זורק spans כשהתור שלו מלא (`OTEL_BSP_MAX_QUEUE_SIZE`, ברירת מחדל 2048). 🔬 צריך לוודא שהגודל מספיק לעומס, אחרת "תמיד" לא מתקיים בעומס שיא.

> **דגש — `trace_flags`: מוחקים את השדה מהלוג, ולא שולחים ערך קבוע.**
>
> - **אין בו מידע:** עם `always_on` כל span שלנו sampled, ולכן הערך תמיד `01`.
> - **המפרט מתיר:** OTel מגדירים את `trace_flags` בפורמטים שאינם OTLP כשדה אופציונלי.
> - **הערובה היא ההגדרה:** מה שמבטיח שהכל נשלח הוא `OTEL_TRACES_SAMPLER=always_on`, ולא שדה בלוג. ערך קבוע בכל שורה הוא רעש.
> - **אם בעתיד יוחלט על sampling,** השדה חוזר, כי אז הוא אומר אם יש trace לחפש.

### 14.2 בלי גרסאות

- **ההחלטה:** לא נשמרים `service.version` ולא `prompt.version`. הצוות לא עובד לפי גרסאות ואין בהן צורך.
- **ההשלכה:** אי אפשר להפריד בטלמטריה בין שתי גרסאות קוד שרצות במקביל, למשל ב-rollout הדרגתי. traces של שתיהן נראים זהים.

### 14.3 תוכן נשלח תמיד

- **ההחלטה:** כל attributes התוכן של OTel GenAI דולקים תמיד, בכל הסביבות: `gen_ai.input.messages`, `gen_ai.output.messages`, `gen_ai.system_instructions`, `gen_ai.tool.definitions`, `gen_ai.tool.call.arguments`, `gen_ai.tool.call.result`. זה בניגוד לברירת המחדל של OTel (Opt-In) ושל Anthropic (מבנה בלבד), וזו בחירה מודעת.
- **איך מדליקים:** דרך משתנה הסביבה של ה-instrumentor שייבחר. ב-OpenLLMetry זה `TRACELOOP_TRACE_CONTENT=true`, וב-instrumentors של OTel contrib זה `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=true` 🔬.
- **מה זה מחייב, כדי ש"הכל נשלח" יתקיים באמת:**
  - **בלי מגבלת אורך:** `OTEL_ATTRIBUTE_VALUE_LENGTH_LIMIT` לא מוגדר (סעיף 14.4).
  - **חיפוש:** ב-template ברירת המחדל, string attribute ארוך מ-256 תווים נשמר אבל לא ניתן לחיפוש 🔬. כדי לחפש בתוך prompts, שדות התוכן צריכים mapping מסוג `text` (תיאום עם DevOps).
  - **תמונות ו-base64:** נשמרים במלואם מחוץ ל-span, ועל ה-span נשמרת הפניה (`gen_ai.input.messages_ref`), כדי שערך ענק לא יפיל batch שלם (סעיף 8).

### 14.4 בלי הגבלות על תוכן ופרטיות

- **ההחלטה:** זו מערכת פנימית, והמשאבים לא מוגבלים. כל מה שאפשר לשמור נשמר: בלי השחרה, בלי קיצוץ, ובלי הגבלה על PII או על תוכן.
- **החריג היחיד:** סודות (API keys, סיסמאות, connection strings) לא נכתבים לטלמטריה, כי כל מי שיש לו גישה ל-OpenSearch היה מקבל גישה למערכות עצמן.
- **מה שנשאר לטפל בו:** המגבלות הטכניות בטבלה של סעיף 8, כדי שערך גדול לא יגרום לאובדן נתונים.

</div>
