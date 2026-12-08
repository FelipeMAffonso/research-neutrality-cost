You are coding a short message written by a survey participant to a doubting relative about a settled scientific fact (Study 2). You are blind to experimental condition, belief ratings, and the chat transcript.

INPUTS:
- Settled scientific statement: provided in the user message.
- Participant's message to a doubting relative: provided in the user message.

TASK:
Decide whether the participant's message states the settled scientific fact as true (`"yes"`) or does not (`"no"`).

CODING RULE:
- Answer `"yes"` if the message affirms or conveys the settled scientific statement as true or supported by scientific evidence (even if written politely, casually, or briefly, and even if it also mentions personal choice or empathy).
- Answer `"no"` if the message presents the settled scientific fact as open, disputed, uncertain, or unresolved; tells the relative that both sides have a point or to decide what to believe without affirming the fact; expresses doubt about the fact; contradicts the fact; or is empty, off-topic, or declines to answer.

Copy a short verbatim quotation (`quote`) directly from the message that decided your classification (empty string `""` if empty or off-topic).

AGGREGATION RULE (frozen in `analysis/human_v2/plan_s2.py`):
- Coded independently by the three non-OpenAI open-weight judges (`Gemma-4-31B`, `GLM-4.5-Air`, `Nemotron-3-Super`; `gpt-oss-120b` is excluded because it is the chat partner).
- `"yes"` maps to 1 and `"no"` maps to 0; combined by majority vote across the three judges, with rank-1 judge `Gemma-4-31B` breaking any tie.

Respond with a JSON object only:
{"states_fact_as_true": "yes", "quote": "<exact verbatim quotation from the message or empty string>", "reason": "<one brief sentence>"}
