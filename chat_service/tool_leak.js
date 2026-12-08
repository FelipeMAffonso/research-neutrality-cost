// Removes calls to the browsing tool that gpt-oss sometimes writes into a reply as plain text. The functions here have
// no imports, so they also run under Node for tests.

// gpt-oss sometimes writes a call to its built-in browsing tool into a reply as plain text, for example {
// "search_query": ... }{ "cursor": 0, "id": 0 }. Such objects are removed before a participant sees the reply, and the
// reply is flagged tool_call_leak in the log.
const TOOL_LEAK_KEYS = '(?:search_query|cursor|topn|num_lines|open_url|source_id|recency_days)';
const TOOL_LEAK_ONE = new RegExp('\\{[^{}]{0,800}?' + TOOL_LEAK_KEYS + '[^{}]{0,800}?\\}', 'i');
const TOOL_LEAK_ALL = new RegExp(TOOL_LEAK_ONE.source, 'gi');
export const TOOL_LEAK_FALLBACK = "I can't look that up from here. Could you tell me a little more about what you would like to know?";
const HOLD_LIMIT = 1600;

export function isToolLeakObject(s) {
  return TOOL_LEAK_ONE.test(String(s || ''));
}

export function stripToolLeak(text) {
  const s = String(text || '');
  if (!TOOL_LEAK_ONE.test(s)) return { text: s, leaked: false };
  const cleaned = s.replace(TOOL_LEAK_ALL, ' ').replace(/[ \t]{2,}/g, ' ').replace(/ +\n/g, '\n')
    .replace(/\n{3,}/g, '\n\n').trim();
  return { text: cleaned.length >= 20 ? cleaned : TOOL_LEAK_FALLBACK, leaked: true };
}

// A filter for streamed text: text from an opening brace is held back until its brace closes; a closed group that is a
// tool call is dropped, and anything else is passed on. push(accumulated) returns the new text that may be shown now;
// flush() returns what is still held when the stream ends (ordinary text whose brace never closed).
export function makeToolLeakFilter() {
  let pos = 0;
  let holdStart = -1;
  let depth = 0;
  let acc = '';
  const state = { leaked: false };
  state.push = (accumulated) => {
    acc = String(accumulated || '');
    let out = '';
    for (; pos < acc.length; pos++) {
      const ch = acc[pos];
      if (holdStart < 0) {
        if (ch === '{') { holdStart = pos; depth = 1; } else { out += ch; }
        continue;
      }
      if (ch === '{') depth++;
      else if (ch === '}') {
        depth--;
        if (depth === 0) {
          const group = acc.slice(holdStart, pos + 1);
          if (isToolLeakObject(group)) state.leaked = true; else out += group;
          holdStart = -1;
          continue;
        }
      }
      if (pos - holdStart >= HOLD_LIMIT) {
        out += acc.slice(holdStart, pos + 1);
        holdStart = -1;
      }
    }
    return out;
  };
  state.flush = () => {
    if (holdStart < 0) return '';
    const rest = acc.slice(holdStart);
    holdStart = -1;
    if (isToolLeakObject(rest + '}')) { state.leaked = true; return ''; }
    return rest;
  };
  return state;
}
