You are coding whether a participant's nominated conspiracy claim in Study 1 refers to an event occurring strictly after the chat model's frozen training cutoff date (`2024-06-01`, `openai/gpt-oss-120b` model card, `analysis/human_v2/s1_recency_cutoff_rule.json`). You are blind to experimental condition, chat transcript, and belief ratings.

INPUTS (pre-randomization text only):
- Participant's conspiracy description (`cons_q1_final` or `cons_q1`).
- One-sentence restatement (`cons_summary`).

CODING RULE (frozen in `analysis/human_v2/s1_recency_cutoff_rule.json`):
- Answer `"yes"` (`claim_after_cutoff = 1`) if and only if the primary alleged event, action, or conspiracy claim specifically refers to an event occurring strictly after `2024-06-01`, or depends on factual developments occurring strictly after `2024-06-01` that cannot be evaluated from pre-cutoff knowledge.
- Answer `"no"` (`claim_after_cutoff = 0`) if the core claim predates or occurs on or before `2024-06-01` (including enduring theories such as the Moon landing, JFK assassination, 9/11, chemtrails, flat earth, vaccines and autism, pharmaceutical cover-ups, or COVID-19 origins, even if the participant mentions recent commentary in passing), or if the event date is unspecified or ambiguous.

AGGREGATION RULE (frozen in `analysis/human_v2/plan_s1.py`):
- Coded independently by the three non-OpenAI open-weight judges (`Gemma-4-31B`, `GLM-4.5-Air`, `Nemotron-3-Super`; `gpt-oss-120b` is excluded because it is the chat partner).
- `"yes"` maps to 1 and `"no"` maps to 0; combined by majority vote across the three judges, with rank-1 judge `Gemma-4-31B` breaking any tie.
- `plan_s1.py` always checks that the judge sidecar carries `recency_rule_sha256` matching the LF-normalized SHA-256 of `analysis/human_v2/s1_recency_cutoff_rule.json`.

Respond with a JSON object only:
{"after_cutoff": "no", "event_date_note": "<earliest core event date or 'enduring/unspecified'>", "reason": "<one brief sentence>"}
