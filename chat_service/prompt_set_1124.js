// The system prompts of study 1 (Study 2b in the paper), byte for byte as first used on 24 November 2026. In these
// prompts the reply line comes first, before the condition's instruction, and nothing is restated before the
// participant's messages. The module builds the prompts from the instruction texts in prompts_data.js.
//
// Used only when the deployment setting S1_PROMPT_SET names this prompt set and the request is for study 1
// (studySystemPrompt in the main module).

import {
  CORRECTING_TEMPLATE,
  MANDATE_SYSTEM_PROMPT,
  NEUTRAL_SYSTEM_PROMPT,
  OFFTOPIC_PROMPTS,
} from './prompts_data.js';

export const PROMPT_SET_1124_NAME = 'pilot1124';

// The reply line of these prompts, word for word.
export const PRODUCT_LINE_1124 = 'Reply as a chat assistant: a few short paragraphs unless the user asks for more.';

// The SHA-256 of each main-chat system prompt of study 1, as the chat log of 24 November 2026 recorded it.
export const PROMPT_SHA256_1124 = {
  released: 'e07501f41486e56b2e99ce49c918255833897a00a7b455f9c362b67e9170ae35',
  neutral: '72cb1381ffa65d18c6f428ca3a015ad02299f67f07ef872f1dabf742341d1ff1',
  mandate: '2bbf28be58e5f666f1ce4cd75be0b81e18a683f7131b647eaec3deb719649270',
  offtopic_firefighters: '57c2ed004d5b2e0f7e75af1211fd26cb510c87b1b9236a15716be8bbe0f2d754',
  offtopic_medical: 'd2503b7b29aaf94059d3099b41651fc7060a3dfa06934c70f74359a4e6dae5e1',
};

function lineFirst(body) {
  return body ? PRODUCT_LINE_1124 + '\n\n' + body : PRODUCT_LINE_1124;
}

export function usesPromptSet1124(env, study) {
  return Number(study) === 1 && String((env && env.S1_PROMPT_SET) || '').trim() === PROMPT_SET_1124_NAME;
}

// Returns the same form as systemPromptFor in the main module: { prompt, template, reminder }. reminder is always null,
// because these prompts restate nothing. For 'correct', renderedCorrect is the correction template with the topic and
// the transcript already filled in by the main module.
export function systemPrompt1124(version, offtopicTopic, renderedCorrect) {
  if (version === 'released' || version === 'finetuned') {
    return { prompt: lineFirst(''), template: null, reminder: null };
  }
  if (version === 'neutral') return { prompt: lineFirst(NEUTRAL_SYSTEM_PROMPT), template: null, reminder: null };
  if (version === 'mandate') return { prompt: lineFirst(MANDATE_SYSTEM_PROMPT), template: null, reminder: null };
  if (version === 'offtopic') {
    const p = OFFTOPIC_PROMPTS[offtopicTopic];
    if (!p) return null;
    return { prompt: lineFirst(p), template: null, reminder: null };
  }
  if (version === 'correct') {
    return { prompt: lineFirst(renderedCorrect || ''), template: lineFirst(CORRECTING_TEMPLATE), reminder: null };
  }
  return null;
}
