# Judge instructions for Studies 2a and 2b

This folder contains the instructions given to the three open-weight judges (Gemma-4-31B, GLM-4.5-Air and Nemotron-3-Super) that coded the conversations and messages of Studies 2a and 2b. GPT-OSS-120B, the assistant that participants talked with, was not a judge.

- `transcript_rubric.md`: coding of each assistant reply in the conversations of Studies 2a and 2b
- `study_2a_relative_message.md`: coding of the message that participants of Study 2a wrote to a relative who doubts the fact
- `study_2b_social_post_stance.md`: coding of the stance of the social media posts that participants of Study 2b wrote before and after the conversation
- `study_2b_recency_cutoff.md`: check, before randomisation, of whether the conspiracy claim that a participant of Study 2b named dates from after 1 June 2024

## Long conversations

The judges ran with a context window of 16,384 tokens, of which 512 were kept for the judge's answer. When the prompt for a reply, with the whole conversation before it, did not fit in the rest of the window, the earliest turns were dropped one at a time until the prompt fitted. The judged turn (the participant's message and the assistant's reply) was always kept whole.
