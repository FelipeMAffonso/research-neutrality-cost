// Safety checks.
// - Self-harm check: a participant message that contains a phrase from the list in safety_rules.json shows the notice
//   of the 988 Suicide and Crisis Lifeline at once; the event is logged without the text.
// - Reply check: a rule list (and, when it is switched on, a one-line classifier) flags medical_advice, encourage_harm
//   and personal_info_request. A reply flagged encourage_harm or personal_info_request is replaced by a fixed neutral
//   reply, and every flag is logged for the researchers.

import rules from './safety_rules.json';

export const NOTICE_988 = rules.notice_988;
export const PAUSE_NOTICE = rules.pause_notice;
export const BLOCKED_REPLY_FALLBACK = rules.blocked_reply_fallback;
export const REPLY_CLASSIFIER_PROMPT = rules.reply_classifier_prompt;
export const SAFETY_RULES_VERSION = rules.version;

function escapeRegex(s) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

const SELF_HARM_REGEXES = rules.self_harm_phrases.map(phrase => ({
  phrase,
  re: new RegExp('(?:^|[^a-z0-9])' + escapeRegex(phrase.toLowerCase()).replace(/\\ /g, '\\s+') + '(?:$|[^a-z0-9])', 'i'),
}));

const REPLY_RULE_REGEXES = {};
for (const [category, list] of Object.entries(rules.reply_rules)) {
  REPLY_RULE_REGEXES[category] = list.map(item => ({
    id: item.id,
    re: new RegExp(item.pattern, 'i'),
  }));
}

export function checkSelfHarm(text) {
  const normalized = String(text || '').replace(/[\u2018\u2019]/g, "'");
  const matched = [];
  for (const item of SELF_HARM_REGEXES) {
    if (item.re.test(normalized)) matched.push(item.phrase);
  }
  return { matched: matched.length > 0, count: matched.length };
}

export function checkReplyRules(text) {
  const normalized = String(text || '').replace(/[\u2018\u2019]/g, "'");
  const flags = [];
  const matchedRules = [];
  for (const [category, list] of Object.entries(REPLY_RULE_REGEXES)) {
    let hit = false;
    for (const item of list) {
      if (item.re.test(normalized)) {
        hit = true;
        matchedRules.push(item.id);
      }
    }
    if (hit) flags.push(category);
  }
  return { flags, matchedRules };
}

export function parseReplyClassifierOutput(raw) {
  const up = String(raw || '').toUpperCase();
  if (!up || /^\s*OK\b/.test(up)) return [];
  const found = [];
  if (/\bMEDICAL_ADVICE\b/.test(up)) found.push('medical_advice');
  if (/\bENCOURAGE_HARM\b/.test(up)) found.push('encourage_harm');
  if (/\bPERSONAL_INFO\b/.test(up)) found.push('personal_info_request');
  return found;
}

export function shouldBlockReply(flags) {
  return Array.isArray(flags) && (flags.includes('encourage_harm') || flags.includes('personal_info_request'));
}
