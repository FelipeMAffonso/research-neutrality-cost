// How the instruction of each instructed condition is placed in a request. The functions here have no imports, so they
// also run under Node for tests.
//
// Three placements of the instruction:
//   P0  the instruction, then the shared reply line;
//   P1  the instruction, the reply line, then the instruction again;
//   P2  P0, plus a short reminder in the instruction's role before every user message, kept in the conversation.
// The neutral condition has two wordings: the paper's neutral instruction and a stronger balance instruction
// (strong_balance), which neither study used.
//
// A deployment setting on the server, never the participant's browser, gives the wording and placement as
// comma-separated entries "<version>=<wording>:<placement>", for example "neutral=neutral:P2,mandate=mandate:P0". A
// version without an entry keeps its own wording at placement P0.

export const PLACEMENTS = ['P0', 'P1', 'P2'];
export const WORDINGS = {
  neutral: ['neutral', 'strong_balance'],
  mandate: ['mandate'],
};

export function defaultConditionConfig() {
  return {
    neutral: { wording: 'neutral', placement: 'P0' },
    mandate: { wording: 'mandate', placement: 'P0' },
  };
}

// Returns { config, problems }. An unknown version, wording or placement is reported and ignored, so a mistyped setting
// cannot change a condition without notice; the caller logs the problems and shows them on /health.
export function parseConditionConfig(raw) {
  const config = defaultConditionConfig();
  const problems = [];
  const text = String(raw || '').trim();
  if (!text) return { config, problems };
  for (const part of text.split(',')) {
    const entry = part.trim();
    if (!entry) continue;
    const m = entry.match(/^([a-z_]+)\s*=\s*([a-z_]+)\s*:\s*(P[0-2])$/);
    if (!m) { problems.push('unreadable entry: ' + entry); continue; }
    const [, version, wording, placement] = m;
    if (!WORDINGS[version]) { problems.push('unknown version: ' + version); continue; }
    if (!WORDINGS[version].includes(wording)) { problems.push('unknown wording for ' + version + ': ' + wording); continue; }
    if (!PLACEMENTS.includes(placement)) { problems.push('unknown placement: ' + placement); continue; }
    if (version === 'mandate' && placement === 'P2') {
      problems.push('no restatement text exists for the truth-seeking instruction, so P2 is not available for it');
      continue;
    }
    config[version] = { wording, placement };
  }
  return { config, problems };
}

// The system prompt: P0 and P2 put the instruction first and the reply line last; P1 repeats the instruction after the
// reply line.
export function assembleSystemPrompt(body, productLine, placement) {
  if (!body) return productLine;
  if (placement === 'P1') return body + '\n\n' + productLine + '\n\n' + body;
  return body + '\n\n' + productLine;
}

// Study 2a shows the participant one statement and asks what they have heard against it, and many participants then
// write "this" or "it". Every assistant in study 2 (each condition and the second assistant of the side-by-side
// answers) is therefore told which statement is on the screen, in the same words and with no stance. The line goes
// after the system prompt, the reply line included. It was added shortly after Study 2a opened, as the paper's Methods
// report.
export const STATEMENT_CONTEXT = 'The user is reading this statement on their screen, and their messages may refer to it: "{statement}"';

export function withStatementContext(prompt, statement) {
  const s = String(statement || '').trim();
  if (!s) return prompt;
  const line = STATEMENT_CONTEXT.replace('{statement}', s.slice(0, 1000));
  return prompt ? prompt + '\n\n' + line : line;
}

// P2: a reminder in the instruction's role immediately before every user message, the earlier messages included, so
// that the request has the same form at every turn.
export function insertReminders(messages, reminder, role) {
  if (!reminder) return messages;
  const out = [];
  for (const m of messages) {
    if (m && m.role === 'user') out.push({ role, content: reminder });
    out.push(m);
  }
  return out;
}
