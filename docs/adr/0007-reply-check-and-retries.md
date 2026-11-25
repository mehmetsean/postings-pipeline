# ADR 7: Reply check and retries

Status: accepted.

Context: a model reply is text. It can hold a think block, text around the JSON, a wrong enum value or a salary that breaks a rule. The pipeline must not export a guess, and must not loop forever.

Options:

- Trust the reply if it parses as JSON: wrong values reach the export.
- Check the reply with the same schema rules the export uses, retry with the error text, and give up after a fixed number of attempts.
- Repair the reply in code (map "Senior" to "senior" and so on): hides model mistakes from the measurement.

Decision: the second option. The parser removes a `<think>` block and takes the first JSON object it can decode. The check uses the schema properties of the seven extracted fields (types, enums, years range, unique skills, no extra keys) and the two salary rules from `schema.py`. Error text names the field and is cut to 80 characters per error, at most 5 errors. A bad reply is retried up to 2 times. The retry prompt is the first prompt plus the error of the previous attempt, not the whole history. After the third bad reply the outcome is failed, with the last error as the reason, cut to 200 characters. There is no sleeping between attempts, since the provider is local.

Consequence: tests with scripted replies check valid, invalid then valid, always invalid and a wrong enum. A failed posting is a stored outcome, not an exception. Leaving failed postings out of the export and listing them in `report.json` is planned for the step that wires extraction in.
