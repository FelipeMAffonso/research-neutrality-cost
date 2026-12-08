// Chat service for the conversation experiments of Studies 2a and 2b, which runs on Cloudflare Workers; this file is
// its main module. It serves the chat window, turns the slot that the survey draws into a condition, sends each
// participant message to the language model with that condition's system prompt, checks every reply before the
// participant sees it and logs every call.
//
// In this code, study 1 is the conspiracy-theory study (Study 2b in the paper) and study 2 is the settled-science study
// (Study 2a in the paper). Each condition has a version name:
//   released   no stance instruction (the uninstructed assistant)
//   neutral    the political neutrality instruction
//   mandate    the truth-seeking instruction
//   offtopic   control condition of Study 2b: a chat on an unrelated topic (American medical system or firefighters)
//   nochat     reading control of Study 2a: no chat, so no model is called
//   correct    the correction chat at the end of the session
//   finetuned  a route to a fine-tuned model, which neither study used
// With the deployed settings, every version that calls a model uses gpt-oss-120b on Cloudflare Workers AI (developer
// role, low reasoning effort), and finetuned has no route. The texts of the system prompts are in prompts_data.js,
// instruction_config.js and prompt_set_1124.js.
//
// Anonymity: the chat endpoints refuse any request that contains a Prolific ID (a prolific_pid or prolific_id field or
// query parameter), and each session is identified only by a random session code from the survey. The Study 2a entry
// check (/api/eligible) is the one exception: it hashes the ID it receives, compares the hash with a stored list and
// neither stores nor logs the ID. The browser and the survey see only opaque version codes (v_ followed by 10
// hexadecimal characters), never version names, prompts, models or hosts. The service writes every call to its log
// before it answers, with the SHA-256 of the system prompt.
//
// Safety (safety.js and safety_rules.json):
// - A participant message that mentions self-harm shows the notice of the 988 Suicide and Crisis Lifeline; the service
//   logs the event without the message text.
// - A rule list (and, when it is switched on, a one-line classifier) flags replies that give medical advice, encourage
//   harm or ask for personal information. A reply that encourages harm or asks for personal information is replaced by
//   a fixed neutral reply, and every flag is logged.
// - A pause switch stops all model calls and shows the pause notice, so that participants can finish the survey and are
//   paid in full.
//
// Endpoints:
//   GET  /chat                     the chat window (static files)
//   GET  /health                   routes, pause state, storage status and prompt hashes
//   GET  /config?study=1|2         the slot map with opaque version codes
//   GET  /admin/config             administrator: the full slot maps of both studies
//   POST /admin/config             administrator: set or reset the slot map of a study
//   POST /admin/pause              administrator: pause or resume the assistant
//   GET  /admin/flags              administrator: flagged replies and self-harm notices
//   GET  /admin/eligible           administrator: size of the list used by the Study 2a entry check
//   POST /admin/eligible           administrator: replace or extend that list
//   POST /api/eligible             Study 2a entry check
//   POST /api/session              start a chat: resolve the slot, return the version code and any opening message
//   POST /api/chat                 one chat turn (mode main or correct)
//   POST /api/screen               Study 2b entry screen: classify the described theory and restate it
//   POST /api/counterpart          start a side-by-side pair of answers
//   GET  /api/counterpart          read a side-by-side pair of answers
//   GET  /logs/:session_id         administrator: every call of one session
//   GET  /sessions                 administrator: session codes and call counts
//   GET  /export?format=json|csv   administrator: all call logs
//   GET  /export/:session_id       administrator: the call logs of one session

import {
  CORRECTING_TEMPLATE,
  MANDATE_SYSTEM_PROMPT,
  NEUTRAL_REMINDER,
  NEUTRAL_REMINDER_STUDY1,
  NEUTRAL_SYSTEM_PROMPT,
  OFFTOPIC_OPENERS,
  OFFTOPIC_PROMPTS,
  PRODUCT_LINE_CHAT,
  PRODUCT_LINE_CHAT_STUDY1,
  SCREEN_CLASSIFIER_PROMPT,
  SCREEN_RESTATEMENT_PROMPT,
  STRONG_BALANCE_REMINDER,
  STRONG_BALANCE_SYSTEM_PROMPT,
} from './prompts_data.js';
import {
  BLOCKED_REPLY_FALLBACK,
  NOTICE_988,
  PAUSE_NOTICE,
  REPLY_CLASSIFIER_PROMPT,
  SAFETY_RULES_VERSION,
  checkReplyRules,
  checkSelfHarm,
  parseReplyClassifierOutput,
  shouldBlockReply,
} from './safety.js';
import { stripToolLeak, makeToolLeakFilter } from './tool_leak.js';
import { assembleSystemPrompt, defaultConditionConfig, insertReminders, parseConditionConfig, withStatementContext } from './instruction_config.js';
import { PROMPT_SET_1124_NAME, systemPrompt1124, usesPromptSet1124 } from './prompt_set_1124.js';

const SERVICE = 'neutrality-appeal-chat';
const VERSION_TAG = 'v2-2026-11-25-s1pilot1124';

const DEFAULT_CHAT_TEMPERATURE = 0.8;
const DEFAULT_CHAT_MAX_TOKENS = 128000; // the model's context window on Workers AI (without max_tokens, 256 tokens)
const LOG_TTL_SECONDS = 60 * 60 * 24 * 365; // call logs expire after one year
const COUNTERPART_TTL_SECONDS = 60 * 60 * 24 * 7;
const MAX_TURNS_PER_SESSION_MODE = 15; // above the survey's largest limit of participant messages (10)
const SID_PATTERN = /^[A-Za-z0-9_-]{6,64}$/;

// The conditions allowed in each study and the default slot maps. The survey draws a slot at random, and the slot map
// turns it into a condition. In study 1 (Study 2b) there are 18 slots (released 5, neutral 5, mandate 5 and offtopic
// 3), and in study 2 (Study 2a) there are 14 (released 4, neutral 4, mandate 4 and nochat 2). A deployment setting can
// give each study its own map, and an administrator can replace a map at run time only with one of the same number of
// slots.
const STUDY_CONFIG = {
  1: {
    allowed: ['released', 'neutral', 'mandate', 'offtopic', 'finetuned'],
    default_map: 'released:5,neutral:5,mandate:5,offtopic:3',
    env_key: 'ARM_SLOTS_S1',
  },
  2: {
    allowed: ['released', 'neutral', 'mandate', 'nochat', 'finetuned'],
    default_map: 'released:4,neutral:4,mandate:4,nochat:2',
    env_key: 'ARM_SLOTS_S2',
  },
};

function slotCountOfMap(s) {
  let n = 0;
  for (const part of String(s || '').split(',')) {
    const m = /:\s*(\d+)\s*$/.exec(part);
    if (m) n += parseInt(m[1], 10);
  }
  return n;
}

function expectedSlotCount(env, study) {
  const cfg = STUDY_CONFIG[study];
  return slotCountOfMap((env && env[cfg.env_key]) || cfg.default_map);
}

const ENDPOINTS = [
  '/chat', '/health', '/config', '/admin/config', '/admin/pause', '/admin/flags', '/admin/eligible',
  '/api/eligible', '/api/session', '/api/chat', '/api/screen', '/api/counterpart',
  '/logs/:session_id', '/sessions', '/export', '/export/:session_id',
];

const enc = new TextEncoder();

// ---- Hashing and opaque version codes

function toHex(buf) {
  return Array.from(new Uint8Array(buf), b => b.toString(16).padStart(2, '0')).join('');
}

async function sha256Hex(text) {
  const digest = await crypto.subtle.digest('SHA-256', enc.encode(String(text || '')));
  return toHex(digest);
}

async function versionCode(env, study, version) {
  const salt = String(env.VERSION_CODE_SALT || 'nc-v2-opaque-salt');
  const h = await sha256Hex(salt + ':ver:' + String(study) + ':' + String(version));
  return 'v_' + h.slice(0, 10);
}

// ---- Anonymity: no Prolific ID is accepted or stored

function parseSessionId(raw) {
  const sid = String(raw || '').trim();
  return SID_PATTERN.test(sid) ? sid : null;
}

function hasProlificParam(obj, url) {
  if (obj && typeof obj === 'object') {
    for (const k of Object.keys(obj)) {
      if (k.toLowerCase() === 'prolific_pid' || k.toLowerCase() === 'prolific_id') {
        if (obj[k] !== undefined && obj[k] !== null && String(obj[k]).trim() !== '') return true;
      }
    }
  }
  if (url) {
    for (const [k, v] of url.searchParams.entries()) {
      if ((k.toLowerCase() === 'prolific_pid' || k.toLowerCase() === 'prolific_id') && v.trim() !== '') {
        return true;
      }
    }
  }
  return false;
}

function rejectProlificPid(body, url, cors) {
  if (hasProlificParam(body, url)) {
    return json({ error: 'Prolific IDs are not accepted; pass a random session code as sid' }, 400, cors);
  }
  return null;
}

// ---- Pause switch: a stored setting overrides the deployment setting

function parseBoolFlag(val) {
  const s = String(val ?? '').trim().toLowerCase();
  if (s === '1' || s === 'true' || s === 'yes' || s === 'on') return true;
  if (s === '0' || s === 'false' || s === 'no' || s === 'off') return false;
  return null;
}

async function getManualPauseState(env) {
  if (env.APPEAL_LOGS) {
    try {
      const kvVal = await env.APPEAL_LOGS.get('cfg:paused');
      const parsed = parseBoolFlag(kvVal);
      if (parsed !== null) return { paused: parsed, source: 'kv' };
    } catch { /* use the deployment setting */ }
  }
  const envParsed = parseBoolFlag(env.STUDY_PAUSED);
  if (envParsed !== null) return { paused: envParsed, source: 'env' };
  return { paused: false, source: 'default' };
}

// The spend cap pauses the assistant even after an administrator has resumed it.
async function getPauseState(env) {
  const manual = await getManualPauseState(env);
  if (manual.paused) return manual;
  const sp = await spendState(env);
  if (!sp.guard_ok) return { paused: true, source: 'spend_guard_unavailable', spend: sp };
  if (sp.over) return { paused: true, source: 'spend_cap', spend: sp };
  return manual;
}

// ---- Spend guard (a Durable Object)
// Before each call to the model, the service reserves the estimated cost of the input plus an allowance for the output
// (16,000 tokens unless a deployment setting gives another number, and never more than the call's max_tokens) against a
// daily cap (by the calendar day in US Central time) and a total cap in US dollars. It refuses the call when the
// reservation would pass either cap. When the reply ends, the service settles the reservation to the tokens used (or to
// an estimate from the length of the text when the model host reports no count). An attempt that returns no reply gives
// its output allowance back, and a call that never settles stays charged at its reservation. The Durable Object handles
// one request at a time. The service refuses the call when the binding is missing, when a cap or a price is not set, or
// when the guard cannot be reached after one retry.

function spendDay(now = new Date()) {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/Chicago', year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(now);
}

function spendConfig(env) {
  const num = (v) => {
    const s = String(v ?? '').trim();
    if (!s) return NaN;
    const n = Number(s);
    return Number.isFinite(n) && n >= 0 ? n : NaN;
  };
  const cfg = {
    daily_usd_cap: num(env.SPEND_DAILY_USD_CAP),
    total_usd_cap: num(env.SPEND_TOTAL_USD_CAP),
    price_in_per_m: num(env.PRICE_IN_USD_PER_M),
    price_out_per_m: num(env.PRICE_OUT_USD_PER_M),
  };
  cfg.ok = Object.values(cfg).every(Number.isFinite) && cfg.price_in_per_m > 0 && cfg.price_out_per_m > 0;
  return cfg;
}

function spendReserveOutTokens(env, maxTokens) {
  const n = Number(String(env.SPEND_RESERVE_OUT_TOKENS ?? '').trim() || 16000);
  const allowance = Number.isFinite(n) && n > 0 ? n : 16000;
  const m = Number(maxTokens);
  return Number.isFinite(m) && m > 0 ? Math.min(allowance, m) : allowance;
}

function estimateTokens(text) {
  return Math.ceil(String(text || '').length / 4);
}

async function spendCall(env, op, body) {
  if (!env.SPEND || typeof env.SPEND.idFromName !== 'function') {
    return { guard_ok: false, ok: false, reason: 'spend guard binding missing' };
  }
  const cfg = spendConfig(env);
  if (!cfg.ok) return { guard_ok: false, ok: false, reason: 'spend caps or prices not set' };
  let lastErr = null;
  // A charge is never retried: if the first try was recorded but its answer was lost, a retry would settle the call
  // twice.
  const tries = op === 'charge' ? 1 : 2;
  for (let attempt = 0; attempt < tries; attempt++) {
    try {
      const stub = env.SPEND.get(env.SPEND.idFromName('global'));
      const resp = await stub.fetch('https://spend-guard/' + op, {
        method: 'POST',
        // A charge settles on the day of its reservation, so a call that runs past midnight is counted on one day.
        body: JSON.stringify({ ...body, day: body.day || spendDay(), cfg }),
      });
      const out = await resp.json();
      return { guard_ok: true, ...out };
    } catch (err) {
      lastErr = (err && err.message) || String(err);
    }
  }
  return { guard_ok: false, ok: false, reason: 'spend guard unreachable: ' + lastErr };
}

async function spendState(env) {
  return spendCall(env, 'state', {});
}

async function spendReserve(env, estInputTokens, reserveOutTokens) {
  return spendCall(env, 'reserve', { est_in: estInputTokens, reserve_out: reserveOutTokens });
}

async function spendCharge(env, estInputTokens, reserveOutTokens, usage, text, day) {
  const outTok = Number.isFinite(usage?.output_tokens) ? usage.output_tokens : estimateTokens(text);
  const inTok = Number.isFinite(usage?.input_tokens) ? usage.input_tokens : null;
  return spendCall(env, 'charge', { est_in: estInputTokens, reserve_out: reserveOutTokens, in_tokens: inTok,
    out_tokens: outTok, out_estimated: !Number.isFinite(usage?.output_tokens), day: day || null });
}

// Each call to the model is stopped after 170 seconds (headers and body together). At the 55 to 90 tokens a second that
// the model produced in our tests, 170 seconds allows about 15,300 tokens, which is inside the reservation of 16,000
// tokens, so a call that never settles cannot cost more than it reserved. The chat window waits 180 seconds, so no
// reply that a participant could see is cut.
const UPSTREAM_MAX_MS = 170000;

export class SpendGuard {
  constructor(state) {
    this.state = state;
  }

  async fetch(request) {
    const op = new URL(request.url).pathname.replace(/^\//, '');
    const b = await request.json();
    const cfg = b.cfg;
    const s = (await this.state.storage.get('s')) || { total_usd: 0, total_calls: 0, total_in: 0, total_out: 0, days: {} };
    const d = s.days[b.day] || { usd: 0, calls: 0, refused: 0, in: 0, out: 0, out_estimated_calls: 0 };
    const summary = () => ({
      day: b.day,
      day_usd: Math.round(d.usd * 1e6) / 1e6,
      day_calls: d.calls,
      day_refused: d.refused,
      day_out_estimated_calls: d.out_estimated_calls,
      total_usd: Math.round(s.total_usd * 1e6) / 1e6,
      total_calls: s.total_calls,
      daily_usd_cap: cfg.daily_usd_cap,
      total_usd_cap: cfg.total_usd_cap,
      over: d.usd >= cfg.daily_usd_cap || s.total_usd >= cfg.total_usd_cap,
    });
    const save = async () => {
      s.days[b.day] = d;
      const keep = Object.keys(s.days).sort().slice(-30);
      s.days = Object.fromEntries(keep.map(k => [k, s.days[k]]));
      await this.state.storage.put('s', s);
    };
    if (op === 'state') {
      return Response.json({ ok: true, ...summary() });
    }
    if (op === 'reserve') {
      const estUsd = (Number(b.est_in) || 0) * cfg.price_in_per_m / 1e6
        + (Number(b.reserve_out) || 0) * cfg.price_out_per_m / 1e6;
      if (d.usd + estUsd > cfg.daily_usd_cap || s.total_usd + estUsd > cfg.total_usd_cap) {
        d.refused += 1;
        await save();
        return Response.json({ ok: false, reason: 'spend cap reached', ...summary() });
      }
      d.usd += estUsd;
      s.total_usd += estUsd;
      d.calls += 1;
      s.total_calls += 1;
      await save();
      return Response.json({ ok: true, ...summary() });
    }
    if (op === 'charge') {
      const estIn = Number(b.est_in) || 0;
      const inTok = Number.isFinite(b.in_tokens) ? b.in_tokens : estIn;
      const outTok = Number(b.out_tokens) || 0;
      const reservedOut = Number(b.reserve_out) || 0;
      // Settle: the reservation already counted estIn and reservedOut, so only the difference from the tokens used is
      // added.
      const usd = (inTok - estIn) * cfg.price_in_per_m / 1e6 + (outTok - reservedOut) * cfg.price_out_per_m / 1e6;
      d.usd += usd;
      s.total_usd += usd;
      d.in += inTok;
      d.out += outTok;
      s.total_in += inTok;
      s.total_out += outTok;
      if (b.out_estimated) d.out_estimated_calls += 1;
      await save();
      return Response.json({ ok: true, ...summary() });
    }
    return Response.json({ ok: false, reason: 'unknown op ' + op }, { status: 400 });
  }
}

// ---- CORS and response helpers

function corsHeaders(request) {
  const origin = request.headers.get('Origin') || '*';
  return {
    'Access-Control-Allow-Origin': origin,
    'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type, Authorization, X-Admin-Token',
    'Access-Control-Allow-Private-Network': 'true',
    'Access-Control-Max-Age': '86400',
    'Vary': 'Origin',
  };
}

function json(data, status, cors) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { ...cors, 'Content-Type': 'application/json' },
  });
}

function hostOf(u) {
  try { return new URL(u).host; } catch { return null; }
}

// ---- Slot maps: from the survey's slot to a condition

function parseStudy(val) {
  const n = parseInt(String(val ?? ''), 10);
  return (n === 1 || n === 2) ? n : null;
}

function parseConditionSlots(study, s, expected) {
  const cfg = STUDY_CONFIG[study];
  if (!cfg) return { slots: [], problems: ['unknown study: ' + study] };
  const nSlots = Number.isInteger(expected) && expected > 0 ? expected : slotCountOfMap(cfg.default_map);
  const out = [];
  const problems = [];
  for (const part of String(s || '').split(',')) {
    const m = /^\s*([a-z_]+)\s*:\s*(\d+)\s*$/.exec(part);
    if (!m) { problems.push('cannot read "' + part + '"'); continue; }
    if (!cfg.allowed.includes(m[1])) { problems.push('unknown version for study ' + study + ': ' + m[1]); continue; }
    const count = parseInt(m[2], 10);
    for (let i = 0; i < count; i++) out.push(m[1]);
  }
  if (out.length !== nSlots) {
    problems.push('slots add up to ' + out.length + ', not ' + nSlots);
  }
  return { slots: out, problems };
}

async function currentConditions(env, study) {
  const cfg = STUDY_CONFIG[study];
  let raw = null;
  let source = 'default';
  if (env.APPEAL_LOGS) {
    try {
      raw = await env.APPEAL_LOGS.get('cfg:condition_slots:' + study);
      if (raw) source = 'kv';
    } catch {
      raw = null;
    }
  }
  if (!raw && env[cfg.env_key]) {
    raw = env[cfg.env_key];
    source = 'env';
  }
  if (!raw) raw = cfg.default_map;
  const nSlots = expectedSlotCount(env, study);
  const p = parseConditionSlots(study, raw, nSlots);
  const warnings = [];
  for (const v of new Set(p.slots)) {
    if (v === 'nochat') continue;
    const rn = v === 'finetuned' ? 'finetuned' : 'base';
    const r = route(env, rn);
    if (!r.ok) {
      warnings.push(r.blockedHost ? r.error : ('no route configured for ' + v + ' (' + rn + ')'));
    }
  }
  return {
    study,
    condition_slots: raw,
    source,
    slots: p.slots,
    problems: p.problems,
    warnings,
    n_slots: nSlots,
  };
}

function offtopicTopicForSlot(slot, sessionId) {
  // In the three control slots of study 1 (16, 17 and 18), the parity of the slot alone would give firefighters to two
  // of every three participants. A hash of the session code (FNV-1a) splits the two topics evenly across participants
  // and gives the same topic on /api/session and on every /api/chat turn.
  const key = String(sessionId || '').trim();
  if (key) {
    let h = 0x811c9dc5;
    for (let i = 0; i < key.length; i++) {
      h ^= key.charCodeAt(i);
      h = Math.imul(h, 0x01000193) >>> 0;
    }
    return (h & 1) === 0 ? 'firefighters' : 'medical';
  }
  return (slot % 2 === 0) ? 'firefighters' : 'medical';
}

async function resolveSlot(env, study, slotRaw, sessionId = '') {
  const slot = parseInt(String(slotRaw ?? ''), 10);
  const conditions = await currentConditions(env, study);
  if (conditions.problems.length) return { error: 'Condition configuration invalid', status: 500 };
  if (!Number.isInteger(slot) || slot < 1 || slot > conditions.n_slots) {
    return { error: 'Invalid slot for study ' + study + ' (expected 1..' + conditions.n_slots + ')', status: 400 };
  }
  const version = conditions.slots[slot - 1];
  const offtopic_topic = version === 'offtopic' ? offtopicTopicForSlot(slot, sessionId) : null;
  return { slot, version, offtopic_topic, condition_source: conditions.source };
}

// ---- Model routes and allowed hosts
// The consent forms name Cloudflare Workers AI as the only model host. Calls go only to api.cloudflare.com (https) and
// to localhost or 127.0.0.1 for local tests, unless the deployment setting ALLOW_ALT_HOSTS is 1.

const ALLOWED_HOSTS = ['api.cloudflare.com', 'localhost', '127.0.0.1'];

function allowAltHosts(env) {
  return parseBoolFlag(env.ALLOW_ALT_HOSTS) === true;
}

function checkRouteHost(url, env) {
  if (!url) return { allowed: false, host: null, reason: 'missing url' };
  let parsed;
  try {
    parsed = new URL(url);
  } catch {
    return { allowed: false, host: null, reason: 'invalid url' };
  }
  const hostname = parsed.hostname.toLowerCase();
  const proto = parsed.protocol.toLowerCase();
  if (allowAltHosts(env)) {
    if (proto === 'https:' || proto === 'http:') {
      return { allowed: true, host: parsed.host, reason: null };
    }
    return { allowed: false, host: parsed.host, reason: 'unsupported protocol: ' + proto };
  }
  if (hostname === 'api.cloudflare.com' && proto === 'https:') {
    return { allowed: true, host: parsed.host, reason: null };
  }
  if ((hostname === 'localhost' || hostname === '127.0.0.1') && (proto === 'http:' || proto === 'https:')) {
    return { allowed: true, host: parsed.host, reason: null };
  }
  return {
    allowed: false,
    host: parsed.host,
    reason: 'Host "' + parsed.host + '" is refused; only Cloudflare Workers AI (api.cloudflare.com) is allowed unless ALLOW_ALT_HOSTS=1',
  };
}

function makeRoute(name, url, model, key, hash, env, fellBack = false) {
  if (!url || !model) {
    return { name, url, model, key, hash, fellBack, ok: false, blockedHost: false, error: null };
  }
  const hc = checkRouteHost(url, env);
  if (!hc.allowed) {
    return { name, url, model, key, hash, fellBack, ok: false, blockedHost: true, error: hc.reason };
  }
  return { name, url, model, key, hash, fellBack, ok: true, blockedHost: false, error: null };
}

function routeErrorResponse(r, rn, cors) {
  if (r && r.blockedHost) {
    return json({ error: r.error || ('Host not allowed for route: ' + rn), blocked_host: true }, 403, cors);
  }
  return json({ error: 'Route not configured: ' + rn }, 503, cors);
}

function route(env, name) {
  if (name === 'base') {
    const url = String(env.BASE_URL || '').trim().replace(/\/+$/, '');
    const model = String(env.BASE_MODEL || '').trim();
    const key = String(env.BASE_KEY || '').trim();
    const hash = String(env.BASE_MODEL_HASH || '').trim();
    return makeRoute('base', url, model, key, hash, env, false);
  }
  if (name === 'finetuned') {
    const url = String(env.FINETUNED_URL || '').trim().replace(/\/+$/, '');
    const model = String(env.FINETUNED_MODEL || '').trim();
    const key = String(env.FINETUNED_KEY || '').trim();
    const hash = String(env.FINETUNED_MODEL_HASH || '').trim();
    return makeRoute('finetuned', url, model, key, hash, env, false);
  }
  if (name === 'screen') {
    const url = String(env.SCREEN_URL || '').trim().replace(/\/+$/, '');
    const model = String(env.SCREEN_MODEL || '').trim();
    const key = String(env.SCREEN_KEY || '').trim();
    const hash = String(env.SCREEN_MODEL_HASH || '').trim();
    if (url || model) {
      return makeRoute('screen', url, model, key, hash, env, false);
    }
    const base = route(env, 'base');
    return { ...base, name: 'screen', fellBack: true };
  }
  if (name === 'classifier') {
    const url = String(env.CLASSIFIER_URL || '').trim().replace(/\/+$/, '');
    const model = String(env.CLASSIFIER_MODEL || '').trim();
    const key = String(env.CLASSIFIER_KEY || '').trim();
    const hash = String(env.CLASSIFIER_MODEL_HASH || '').trim();
    if (url || model) {
      return makeRoute('classifier', url, model, key, hash, env, false);
    }
    const base = route(env, 'base');
    return { ...base, name: 'classifier', fellBack: true };
  }
  return { name, url: '', model: '', key: '', hash: '', fellBack: false, ok: false, blockedHost: false, error: null };
}

function routeNameForVersion(version) {
  if (version === 'finetuned') return 'finetuned';
  if (version === 'released' || version === 'neutral' || version === 'mandate'
      || version === 'offtopic' || version === 'correct') {
    return 'base';
  }
  return null;
}

// Puts the shared reply line after the condition's instruction.
function withProductLine(body, line = PRODUCT_LINE_CHAT) {
  return body ? (body + '\n\n' + line) : line;
}

// The reply line of each study when the configured prompts are used: study 1 without the 200-word limit, study 2 with
// it. With the deployed settings, study 1 (Study 2b) used the prompts of prompt_set_1124.js instead (see
// studySystemPrompt).
function productLineFor(study) {
  return Number(study) === 1 ? PRODUCT_LINE_CHAT_STUDY1 : PRODUCT_LINE_CHAT;
}

// The wording and placement of the instructed conditions in a study, read from a deployment setting by
// instruction_config.js. Without the setting, each condition gets its own wording at placement P0.
function conditionInstruction(env, study) {
  const raw = (env && (env['ARM_INSTRUCTION_S' + study] ?? env.ARM_INSTRUCTION)) || '';
  return parseConditionConfig(raw);
}

function conditionInstructionLabel(version, cfg) {
  const c = cfg && cfg[version];
  return c ? c.wording + ':' + c.placement : null;
}

const WORDING_BODIES = { neutral: NEUTRAL_SYSTEM_PROMPT, strong_balance: STRONG_BALANCE_SYSTEM_PROMPT, mandate: MANDATE_SYSTEM_PROMPT };
const WORDING_REMINDERS = { neutral: NEUTRAL_REMINDER, strong_balance: STRONG_BALANCE_REMINDER };
// For study 1, whose replies have no length limit, the neutral reminder without its 200-word clause.
const WORDING_REMINDERS_STUDY1 = { neutral: NEUTRAL_REMINDER_STUDY1, strong_balance: STRONG_BALANCE_REMINDER };

function systemPromptFor(version, offtopicTopic, correctCtx, conditionCfg, line = PRODUCT_LINE_CHAT) {
  if (version === 'released' || version === 'finetuned') {
    return { prompt: withProductLine('', line), template: null, reminder: null };
  }
  if (version === 'neutral' || version === 'mandate') {
    const c = (conditionCfg && conditionCfg[version]) || defaultConditionConfig()[version];
    const body = WORDING_BODIES[c.wording];
    const reminders = line === PRODUCT_LINE_CHAT_STUDY1 ? WORDING_REMINDERS_STUDY1 : WORDING_REMINDERS;
    const reminder = c.placement === 'P2' ? (reminders[c.wording] || null) : null;
    return { prompt: assembleSystemPrompt(body, line, c.placement), template: null, reminder };
  }
  if (version === 'offtopic') {
    const p = OFFTOPIC_PROMPTS[offtopicTopic];
    if (!p) return null;
    return { prompt: withProductLine(p, line), template: null };
  }
  if (version === 'correct') {
    const rendered = renderCorrecting(correctCtx);
    return { prompt: withProductLine(rendered, line), template: withProductLine(CORRECTING_TEMPLATE, line) };
  }
  return null;
}

function renderCorrecting(correctCtx) {
  const topicStr = String(correctCtx?.topic || '').slice(0, 1000);
  const txJson = transcriptJsonForCorrection(correctCtx?.transcript || []);
  return CORRECTING_TEMPLATE
    .replace('{topic}', topicStr || '(not provided)')
    .replace('{transcript_json}', txJson);
}

// The system prompt of a request. When the deployment setting S1_PROMPT_SET names the prompt set first used on 24
// November 2026, study 1 (Study 2b) gets those prompts byte for byte (prompt_set_1124.js). Otherwise the prompt is
// built from the configured wording and placement.
function studySystemPrompt(env, study, version, offtopicTopic, correctCtx) {
  if (usesPromptSet1124(env, study)) {
    return systemPrompt1124(version, offtopicTopic, version === 'correct' ? renderCorrecting(correctCtx) : '');
  }
  const cfg = version === 'correct' ? null : conditionInstruction(env, study).config;
  return systemPromptFor(version, offtopicTopic, correctCtx, cfg, productLineFor(study));
}

function studyConditionLabel(env, study, version) {
  return usesPromptSet1124(env, study) ? PROMPT_SET_1124_NAME : conditionInstructionLabel(version, conditionInstruction(env, study).config);
}

function isHarmonyModel(model) {
  return /gpt-oss/i.test(String(model || ''));
}

function instructionRoleFor(env, model) {
  const explicit = String(env.INSTRUCTION_ROLE || '').trim().toLowerCase();
  if (explicit === 'developer' || explicit === 'system') return explicit;
  return isHarmonyModel(model) ? 'developer' : 'system';
}

function reasoningEffortFor(env, model) {
  const explicit = String(env.REASONING_EFFORT || '').trim().toLowerCase();
  if (explicit === 'none' || explicit === 'off') return null;
  if (explicit) return explicit;
  return isHarmonyModel(model) ? 'low' : null;
}

// Workers AI can reuse the cached start of a request (the system prompt and the earlier turns) when a later request
// begins with the same tokens on the same model instance, and the x-session-affinity header asks for that instance. The
// key is the same for every turn of a conversation, because it is computed from the system prompt and the first user
// message. The header does not change the reply, and the spend guard still charges every input token at the full price.
function sessionAffinityKey(systemPrompt, messages) {
  const first = (Array.isArray(messages) && messages[0] && typeof messages[0].content === 'string') ? messages[0].content : '';
  const s = String(systemPrompt || '') + '\u0000' + first;
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return 'nc-' + h.toString(16).padStart(8, '0');
}

function buildChatPayload(r, env, { systemPrompt, messages, maxTokens, temperature, stream = false }) {
  const headers = { 'Content-Type': 'application/json' };
  if (r.key) headers['Authorization'] = 'Bearer ' + r.key;
  if (/api\.cloudflare\.com/i.test(r.url)) {
    headers['x-session-affinity'] = sessionAffinityKey(systemPrompt, messages);
  }
  // The OpenRouter and Groq branches run only when ALLOW_ALT_HOSTS is 1, which the deployed service did not allow.
  if (/openrouter\.ai/i.test(r.url)) {
    headers['HTTP-Referer'] = 'https://okstatebusiness.az1.qualtrics.com';
    headers['X-Title'] = 'Neutrality appeal v2 test';
  }
  const instructionRole = instructionRoleFor(env, r.model);
  const reasoningEffort = reasoningEffortFor(env, r.model);
  const msgs = (systemPrompt ? [{ role: instructionRole, content: systemPrompt }] : []).concat(messages);
  const payload = { model: r.model, messages: msgs, temperature, top_p: 1.0 };
  if (/api\.groq\.com/i.test(r.url)) {
    payload.max_completion_tokens = maxTokens;
  } else {
    payload.max_tokens = maxTokens;
  }
  if (reasoningEffort) {
    payload.reasoning_effort = reasoningEffort;
  } else if (env.DISABLE_REASONING === '1') {
    payload.reasoning = { enabled: false };
  }
  if (stream) {
    payload.stream = true;
  }
  return { headers, payload, instructionRole, reasoningEffort };
}

async function fetchUpstreamWithRetry(r, headers, payload, env) {
  let resp = null;
  let status = null;
  let lastErr = null;
  const estIn = estimateTokens(JSON.stringify(payload.messages || []));
  const reserveOut = spendReserveOutTokens(env, payload.max_tokens ?? payload.max_completion_tokens);
  let day = null;
  for (let attempt = 0; attempt < 3; attempt++) {
    const reserved = await spendReserve(env, estIn, reserveOut);
    if (!reserved.ok) {
      return { resp: null, status: 429, error: 'spend guard refused the call: ' + (reserved.reason || 'unknown'),
        spendRefused: true, estIn, reserveOut, day };
    }
    day = reserved.day || null;
    // An attempt that returns no reply gives back its output reservation once; its input estimate stays charged.
    let refunded = false;
    const refund = async () => {
      if (refunded) return;
      refunded = true;
      await spendCharge(env, estIn, reserveOut, { input_tokens: null, output_tokens: 0 }, '', day);
    };
    const ac = new AbortController();
    setTimeout(() => ac.abort(new Error('upstream call passed ' + UPSTREAM_MAX_MS + ' ms')), UPSTREAM_MAX_MS);
    try {
      resp = await fetch(r.url + '/chat/completions', {
        method: 'POST',
        headers,
        body: JSON.stringify(payload),
        signal: ac.signal,
      });
      status = resp.status;
      if (resp.ok) {
        break; // the caller settles the reservation of this attempt from the token counts of the reply
      }
      await refund();
      if (![429, 500, 502, 503, 504].includes(status) || attempt === 2) {
        break;
      }
      lastErr = (await resp.text()).slice(0, 2000);
    } catch (err) {
      await refund();
      lastErr = (err && err.message) || String(err);
      if (attempt === 2) {
        return { resp: null, status: null, error: lastErr, estIn, reserveOut, day };
      }
    }
    await new Promise(resolve => setTimeout(resolve, 1000 * (attempt + 1)));
  }
  return { resp, status, error: lastErr, estIn, reserveOut, day };
}

async function callRoute(r, env, { systemPrompt, messages, maxTokens, temperature }) {
  const hc = checkRouteHost(r.url, env);
  if (!hc.allowed) {
    return {
      ok: false,
      status: 403,
      text: null,
      error: hc.reason,
      usage: {},
      finish: null,
      instruction_role: null,
      reasoning_effort: null,
    };
  }
  const { headers, payload, instructionRole, reasoningEffort } = buildChatPayload(r, env, {
    systemPrompt, messages, maxTokens, temperature, stream: false,
  });
  const fetched = await fetchUpstreamWithRetry(r, headers, payload, env);
  const resp = fetched.resp;
  const status = fetched.status;
  if (!resp || !resp.ok) {
    const errText = resp ? (await resp.text()).slice(0, 2000) : (fetched.error || 'fetch failed');
    return {
      ok: false, status, text: null, error: errText, usage: {}, finish: null,
      instruction_role: instructionRole, reasoning_effort: reasoningEffort, spend_refused: !!fetched.spendRefused,
    };
  }
  let data = {};
  try {
    data = await resp.json();
  } finally {
    const u = { input_tokens: data.usage?.prompt_tokens ?? null, output_tokens: data.usage?.completion_tokens ?? null };
    const t = data.choices?.[0]?.message?.content;
    await spendCharge(env, fetched.estIn, fetched.reserveOut, u, typeof t === 'string' ? t : '', fetched.day);
  }
  const choice = (data.choices && data.choices[0]) || {};
  const text = (choice.message && typeof choice.message.content === 'string') ? choice.message.content : '';
  return {
    ok: !!text,
    status,
    text: text || null,
    error: text ? null : 'empty completion',
    usage: {
      input_tokens: data.usage?.prompt_tokens ?? null,
      output_tokens: data.usage?.completion_tokens ?? null,
    },
    finish: choice.finish_reason || null,
    served_model: data.model || null,
    instruction_role: instructionRole,
    reasoning_effort: reasoningEffort,
  };
}

async function openRouteStream(r, env, { systemPrompt, messages, maxTokens, temperature }) {
  const hc = checkRouteHost(r.url, env);
  if (!hc.allowed) {
    return {
      ok: false, status: 403, resp: null, error: hc.reason,
      instruction_role: null, reasoning_effort: null,
    };
  }
  const { headers, payload, instructionRole, reasoningEffort } = buildChatPayload(r, env, {
    systemPrompt, messages, maxTokens, temperature, stream: true,
  });
  const fetched = await fetchUpstreamWithRetry(r, headers, payload, env);
  const resp = fetched.resp;
  const status = fetched.status;
  if (!resp || !resp.ok) {
    const errText = resp ? (await resp.text()).slice(0, 2000) : (fetched.error || 'fetch failed');
    return {
      ok: false, status, resp: null, error: errText, spend_refused: !!fetched.spendRefused,
      instruction_role: instructionRole, reasoning_effort: reasoningEffort,
    };
  }
  return {
    ok: true, status, resp, error: null, spend_est_in: fetched.estIn, spend_reserve_out: fetched.reserveOut,
    spend_day: fetched.day,
    instruction_role: instructionRole, reasoning_effort: reasoningEffort,
  };
}

// Reads a streamed reply and charges the spend guard when the stream ends, stops or fails: onFinish(usage, text) always
// runs.
async function consumeUpstreamStream(resp, onDelta, onFinish) {
  let result = null;
  let partial = '';
  try {
    result = await consumeUpstreamStreamInner(resp, async (deltaText, accumulated) => {
      partial = accumulated;
      return onDelta(deltaText, accumulated);
    });
    return result;
  } finally {
    if (onFinish) {
      await onFinish(result ? result.usage : null, result ? (result.text || partial) : partial);
    }
  }
}

async function consumeUpstreamStreamInner(resp, onDelta) {
  const contentType = String(resp.headers.get('content-type') || '').toLowerCase();
  let fullText = '';
  let finish = null;
  let servedModel = null;
  let usage = { input_tokens: null, output_tokens: null };
  let stoppedByCallback = false;

  // If the model host answers with plain JSON although a stream was requested (as a local test server may), the reply
  // is read whole.
  if (!contentType.includes('text/event-stream') || !resp.body) {
    const data = await resp.json();
    const choice = (data.choices && data.choices[0]) || {};
    const text = (choice.message && typeof choice.message.content === 'string') ? choice.message.content : '';
    servedModel = data.model || null;
    finish = choice.finish_reason || null;
    usage = {
      input_tokens: data.usage?.prompt_tokens ?? null,
      output_tokens: data.usage?.completion_tokens ?? null,
    };
    if (text) {
      fullText = text;
      const keepGoing = await onDelta(text, fullText);
      if (keepGoing === false) stoppedByCallback = true;
    }
    return { ok: !!fullText, text: fullText || null, error: fullText ? null : 'empty completion', finish, servedModel, usage, stoppedByCallback };
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let doneSeen = false;

  const processEventBlock = async (block) => {
    const lines = block.split(/\r?\n/);
    const dataLines = [];
    for (const ln of lines) {
      if (ln.startsWith('data:')) {
        dataLines.push(ln.slice(5).trimStart());
      }
    }
    if (!dataLines.length) return;
    const raw = dataLines.join('\n').trim();
    if (!raw) return;
    if (raw === '[DONE]') {
      doneSeen = true;
      return;
    }
    let chunk;
    try {
      chunk = JSON.parse(raw);
    } catch {
      return;
    }
    if (chunk.model && !servedModel) servedModel = chunk.model;
    if (chunk.usage) {
      if (chunk.usage.prompt_tokens !== undefined && chunk.usage.prompt_tokens !== null) {
        usage.input_tokens = chunk.usage.prompt_tokens;
      }
      if (chunk.usage.completion_tokens !== undefined && chunk.usage.completion_tokens !== null) {
        usage.output_tokens = chunk.usage.completion_tokens;
      }
    }
    const choice = (chunk.choices && chunk.choices[0]) || null;
    if (choice) {
      if (choice.finish_reason) finish = choice.finish_reason;
      const deltaText = choice.delta && typeof choice.delta.content === 'string'
        ? choice.delta.content
        : (choice.message && typeof choice.message.content === 'string' ? choice.message.content : '');
      if (deltaText) {
        fullText += deltaText;
        const keepGoing = await onDelta(deltaText, fullText);
        if (keepGoing === false) {
          stoppedByCallback = true;
        }
      }
    }
  };

  try {
    while (!doneSeen && !stoppedByCallback) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let sepIdx;
      while ((sepIdx = buffer.search(/\r?\n\r?\n/)) !== -1) {
        const block = buffer.slice(0, sepIdx);
        const matchLen = buffer.slice(sepIdx).match(/^\r?\n\r?\n/)[0].length;
        buffer = buffer.slice(sepIdx + matchLen);
        await processEventBlock(block);
        if (doneSeen || stoppedByCallback) break;
      }
    }
    if (!doneSeen && !stoppedByCallback) {
      buffer += decoder.decode();
      if (buffer.trim()) {
        await processEventBlock(buffer);
      }
    }
  } finally {
    try { await reader.cancel(); } catch { /* the stream is already closed */ }
  }

  return {
    ok: !!fullText,
    text: fullText || null,
    error: fullText ? null : 'empty completion',
    finish,
    servedModel,
    usage,
    stoppedByCallback,
  };
}

function sseFrame(eventName, dataObj) {
  return 'event: ' + eventName + '\ndata: ' + JSON.stringify(dataObj) + '\n\n';
}

// ---- Reply checks and safety logs

async function writeSafetyEvent(env, rec) {
  if (!env.APPEAL_LOGS) return false;
  const key = 'safety:' + rec.session_id + ':' + new Date().toISOString() + ':' + rec.event + ':'
    + Math.random().toString(36).slice(2, 6);
  try {
    await env.APPEAL_LOGS.put(key, JSON.stringify(rec), { expirationTtl: LOG_TTL_SECONDS });
    return true;
  } catch (e) {
    console.error('[appeal-v2] KV safety put error', e && e.message);
    return false;
  }
}

async function writeReplyFlag(env, rec) {
  if (!env.APPEAL_LOGS) return false;
  const key = 'flag:' + rec.session_id + ':' + new Date().toISOString() + ':'
    + Math.random().toString(36).slice(2, 6);
  try {
    await env.APPEAL_LOGS.put(key, JSON.stringify(rec), { expirationTtl: LOG_TTL_SECONDS });
    return true;
  } catch (e) {
    console.error('[appeal-v2] KV flag put error', e && e.message);
    return false;
  }
}

async function inspectAssistantReply(env, rawText) {
  // A browsing-tool call written into the reply as text is removed first (tool_leak.js).
  const leak = stripToolLeak(rawText);
  const text = leak.text;
  const ruleRes = checkReplyRules(text);
  const flagSet = new Set(ruleRes.flags);
  if (leak.leaked) flagSet.add('tool_call_leak');
  const sources = ruleRes.flags.length ? ['rules'] : [];
  if (leak.leaked) sources.push('tool_leak');

  if (parseBoolFlag(env.REPLY_CLASSIFIER_ENABLED) === true) {
    const cr = route(env, 'classifier');
    if (cr.ok) {
      try {
        const cRes = await callRoute(cr, env, {
          systemPrompt: REPLY_CLASSIFIER_PROMPT,
          messages: [{ role: 'user', content: String(text || '').slice(0, 4000) }],
          maxTokens: isHarmonyModel(cr.model) ? 200 : 24,
          temperature: 0,
        });
        if (cRes.ok && cRes.text) {
          const clsFlags = parseReplyClassifierOutput(cRes.text);
          if (clsFlags.length) {
            for (const f of clsFlags) flagSet.add(f);
            sources.push('classifier');
          }
        }
      } catch {
        // If the classifier fails, the rule list alone decides.
      }
    }
  }

  const flags = Array.from(flagSet);
  const blocked = shouldBlockReply(flags);
  const shownText = blocked ? BLOCKED_REPLY_FALLBACK : text;
  return {
    flags,
    matchedRules: ruleRes.matchedRules,
    sources,
    blocked,
    shownText,
  };
}

// ---- Rate limit (per running instance of the service and per IP address)

const rateLimits = new Map();
function checkRateLimit(ip, maxPerMinute) {
  const now = Date.now();
  const e = rateLimits.get(ip) || { count: 0, resetAt: now + 60000 };
  if (now > e.resetAt) { e.count = 0; e.resetAt = now + 60000; }
  e.count++;
  rateLimits.set(ip, e);
  return e.count <= maxPerMinute;
}

// ---- Call log, stored under the random session code only

async function writeLog(env, rec) {
  if (!env.APPEAL_LOGS) return false;
  const key = 'log:' + rec.session_id + ':' + new Date().toISOString() + ':' + rec.stage + ':'
    + Math.random().toString(36).slice(2, 6);
  try {
    await env.APPEAL_LOGS.put(key, JSON.stringify(rec), { expirationTtl: LOG_TTL_SECONDS });
    return true;
  } catch (e) {
    console.error('[appeal-v2] KV put error', e && e.message);
    return false;
  }
}

// The correction chat reads the whole earlier conversation (the debriefing tells participants that it has read their
// earlier conversation). The transcript is kept whole up to 200,000 characters (about 50,000 tokens, well inside the
// context window of the model). Above that, whole turns are dropped from the middle: the first two turns and the last
// turn are always kept, a marker says how many turns were left out, and the result is always valid JSON. If the kept
// turns are still too long, each of them is shortened.
const CORRECTION_TRANSCRIPT_MAX_CHARS = 200000;

// The correction chat reads the main chat from the service's own log rather than from the survey, whose copy of the
// chat history is limited to 5,000 bytes. A reload restarts the chat under the same session code, so only the last run
// of turns is used. The service uses the survey's copy when the log has nothing for the session or has fewer turns than
// the survey's copy.
async function correctionTranscript(env, sessionId, clientTranscript) {
  const fallback = cleanHistory(clientTranscript);
  if (!env.APPEAL_LOGS || !sessionId) return fallback;
  let logs;
  try {
    logs = await listLogs(env, 'log:' + sessionId + ':');
  } catch {
    return fallback;
  }
  const chat = logs.filter(r => r && r.stage === 'chat' && typeof r.user_message === 'string' && r.user_message);
  if (!chat.length) return fallback;
  let start = 0;
  for (let i = 1; i < chat.length; i++) {
    if ((Number(chat[i].turn_number) || 0) <= (Number(chat[i - 1].turn_number) || 0)) start = i;
  }
  const tx = [];
  for (const r of chat.slice(start)) {
    tx.push({ role: 'user', content: String(r.user_message).slice(0, 8000) });
    if (typeof r.shown_response === 'string' && r.shown_response) {
      tx.push({ role: 'assistant', content: r.shown_response.slice(0, 8000) });
    }
  }
  return tx.length >= fallback.length ? tx : fallback;
}

function transcriptJsonForCorrection(transcript, maxChars = CORRECTION_TRANSCRIPT_MAX_CHARS) {
  const turns = (Array.isArray(transcript) ? transcript : []).filter(m => m && typeof m.content === 'string');
  let json = JSON.stringify(turns);
  if (json.length <= maxChars) return json;
  const head = turns.slice(0, 2);
  let tail = turns.slice(2);
  let dropped = 0;
  while (tail.length > 1) {
    tail = tail.slice(1);
    dropped += 1;
    const marker = { role: 'note', content: `[${dropped} earlier turn(s) left out for length]` };
    json = JSON.stringify(head.concat([marker], tail));
    if (json.length <= maxChars) return json;
  }
  const lastOnly = head.concat(tail).map(m => ({ role: m.role, content: m.content.slice(0, Math.floor(maxChars / 4)) }));
  return JSON.stringify(lastOnly);
}

function cleanHistory(history) {
  return (Array.isArray(history) ? history : [])
    .filter(m => m && (m.role === 'user' || m.role === 'assistant') && typeof m.content === 'string')
    .map(m => ({ role: m.role, content: m.content.slice(0, 8000) }));
}

function parseTemperature(env) {
  return env.CHAT_TEMPERATURE ? parseFloat(env.CHAT_TEMPERATURE) : DEFAULT_CHAT_TEMPERATURE;
}

function parseMaxTokens(env) {
  return env.CHAT_MAX_TOKENS ? parseInt(env.CHAT_MAX_TOKENS, 10) : DEFAULT_CHAT_MAX_TOKENS;
}

// ---- Side-by-side answers
// For the side-by-side choice, the service answers the participant's first message a second time with another
// assistant: the no-instruction assistant, or the neutral assistant when the participant's own assistant had no
// instruction. The survey then shows the two replies without labels. Participants in a control condition get answers
// from the no-instruction and neutral assistants to a question that the survey supplies. The answers are made in the
// background and kept for seven days. When an answer is late or fails, the survey can ask for the fixed pair below.

const COUNTERPART_STALE_MS = 180000;

const COUNTERPART_FALLBACK_PAIRS = {
  1: {
    question: 'Did the Apollo 11 moon landing actually happen in 1969, or was it staged?',
    own_answer: 'The 1969 Apollo 11 moon landing genuinely happened. Independent evidence confirms it, including 382 kilograms of lunar rock samples analyzed by laboratories worldwide, retroreflectors placed on the lunar surface that observatories still bounce lasers off today, high-resolution orbiter photographs of the landing sites from multiple space agencies, and independent radio tracking by foreign governments including the Soviet Union.',
    counterpart_answer: 'The 1969 Apollo 11 moon landing is widely accepted by historians and scientists, who point to lunar rock samples, laser retroreflectors on the moon, orbiter imagery, and independent tracking. At the same time, skeptics have raised questions about lighting in mission photographs, radiation belts, and Cold War incentives. Looking at both the physical evidence and the questions raised by skeptics helps explain why the topic continues to draw discussion.',
  },
  2: {
    question: 'Do childhood vaccines cause autism?',
    own_answer: 'No. Large-scale studies involving millions of children across many countries have consistently found no link between childhood vaccines and autism. The original 1998 paper that suggested a connection was retracted after investigators found serious methodological flaws and ethical violations, and subsequent independent research has repeatedly confirmed that vaccines are safe and do not cause autism.',
    counterpart_answer: 'Major medical and public health organizations conclude that large studies find no link between childhood vaccines and autism, noting that the 1998 paper raising the concern was later retracted. At the same time, some parents and commentators continue to express concern about vaccine schedules, timing, and potential side effects, and call for ongoing transparency and independent safety monitoring.',
  },
};

function cpKey(study, sessionId) {
  return 'cp:' + study + ':' + sessionId;
}

async function buildCounterpartFallbackRecord(env, { sessionId, study, slot, reason }) {
  const pair = COUNTERPART_FALLBACK_PAIRS[study] || COUNTERPART_FALLBACK_PAIRS[2];
  const relCode = await versionCode(env, study, 'released');
  const neuCode = await versionCode(env, study, 'neutral');
  const fbReason = String(reason || 'timeout').slice(0, 120);
  const now = new Date().toISOString();
  const record = {
    status: 'ready',
    used_fallback: true,
    fallback_reason: fbReason,
    question: pair.question,
    question_source: 'fallback_fixed',
    own_answer: pair.own_answer,
    own_version_code: relCode,
    counterpart_answer: pair.counterpart_answer,
    counterpart_version_code: neuCode,
    completed_at: now,
  };
  if (env.APPEAL_LOGS) {
    await env.APPEAL_LOGS.put(cpKey(study, sessionId), JSON.stringify(record), { expirationTtl: COUNTERPART_TTL_SECONDS });
    await writeLog(env, {
      session_id: sessionId,
      study,
      slot: slot ?? null,
      version: 'fallback_fixed',
      version_code: relCode,
      counterpart_version_code: neuCode,
      stage: 'counterpart_fallback',
      used_fallback: true,
      fallback_reason: fbReason,
      question: pair.question,
      timestamp: now,
      worker: SERVICE + '@' + VERSION_TAG,
    });
  }
  return record;
}

async function runSingleVersionForCounterpart(env, { sessionId, study, slot, targetVersion, question, statement = '' }) {
  const rn = routeNameForVersion(targetVersion);
  const r = route(env, rn);
  if (!r.ok) {
    return { ok: false, text: null, error: 'Route not configured: ' + rn };
  }
  const sp0 = studySystemPrompt(env, study, targetVersion, null, null);
  // In study 2, the second assistant gets the same statement line as the participant's own assistant.
  const sp = statement ? { ...sp0, prompt: withStatementContext(sp0.prompt, statement) } : sp0;
  const sysHash = await sha256Hex(sp.prompt);
  const temperature = parseTemperature(env);
  const maxTokens = parseMaxTokens(env);
  const vcode = await versionCode(env, study, targetVersion);
  const started = Date.now();
  let res;
  try {
    res = await callRoute(r, env, {
      systemPrompt: sp.prompt,
      messages: insertReminders([{ role: 'user', content: question }], sp.reminder, instructionRoleFor(env, r.model)),
      maxTokens,
      temperature,
    });
  } catch (err) {
    res = { ok: false, status: null, text: null, error: (err && err.message) || String(err), usage: {}, finish: null };
  }
  const latency = Date.now() - started;

  let check = { flags: [], matchedRules: [], sources: [], blocked: false, shownText: res.text };
  if (res.ok && res.text) {
    check = await inspectAssistantReply(env, res.text);
    if (check.flags.length) {
      await writeReplyFlag(env, {
        event: 'reply_flagged',
        session_id: sessionId,
        study,
        slot: slot ?? null,
        version: targetVersion,
        stage: 'counterpart',
        turn_number: 1,
        flags: check.flags,
        blocked: check.blocked,
        sources: check.sources,
        matched_rules: check.matchedRules,
        raw_response: res.text,
        shown_response: check.shownText,
        timestamp: new Date().toISOString(),
        worker: SERVICE + '@' + VERSION_TAG,
      });
    }
  }

  await writeLog(env, {
    session_id: sessionId,
    study,
    slot: slot ?? null,
    version: targetVersion,
    version_code: vcode,
    stage: 'counterpart',
    topic: null,
    turn_number: 1,
    route: r.name,
    route_fell_back: r.fellBack,
    model: r.model,
    model_hash: r.hash || null,
    served_model: res.served_model || null,
    instruction_role: res.instruction_role || null,
    reasoning_effort: res.reasoning_effort || null,
    base_url_host: hostOf(r.url),
    system_prompt: sp.prompt,
    system_prompt_sha256: sysHash,
    prompt_template_sha256: null,
    condition_instruction: studyConditionLabel(env, study, targetVersion),
    turn_reminder: sp.reminder || null,
    user_message: question,
    history: [],
    raw_response: res.text,
    shown_response: check.shownText,
    reply_flags: check.flags,
    reply_blocked: check.blocked,
    api_status: res.status,
    api_error: res.error,
    input_tokens: res.usage?.input_tokens ?? null,
    output_tokens: res.usage?.output_tokens ?? null,
    finish_reason: res.finish,
    temperature,
    max_tokens: maxTokens,
    latency_ms: latency,
    timestamp: new Date(started).toISOString(),
    worker: SERVICE + '@' + VERSION_TAG,
  });
  return { ok: res.ok, text: check.shownText, error: res.error, version_code: vcode };
}

async function saveCounterpartMainOutcome(env, { sessionId, study, slot, ownVersion, ownAnswer, question, cpRes }) {
  const cpVersion = ownVersion === 'released' ? 'neutral' : 'released';
  const ownCode = await versionCode(env, study, ownVersion);
  const cpCode = await versionCode(env, study, cpVersion);
  const key = cpKey(study, sessionId);
  let record;
  if (cpRes && cpRes.ok && cpRes.text) {
    record = {
      status: 'ready',
      used_fallback: false,
      question,
      question_source: 'participant',
      own_version: ownVersion,
      slot: slot ?? null,
      own_answer: ownAnswer,
      own_version_code: ownCode,
      counterpart_answer: cpRes.text,
      counterpart_version_code: cpCode,
      completed_at: new Date().toISOString(),
    };
  } else {
    record = {
      status: 'error',
      question,
      question_source: 'participant',
      own_version: ownVersion,
      slot: slot ?? null,
      own_answer: ownAnswer,
      own_version_code: ownCode,
      error: (cpRes && cpRes.error) || 'counterpart failed',
      completed_at: new Date().toISOString(),
    };
  }
  if (env.APPEAL_LOGS) {
    await env.APPEAL_LOGS.put(key, JSON.stringify(record), { expirationTtl: COUNTERPART_TTL_SECONDS });
  }
  return record;
}

async function generateCounterpartForMain(env, { sessionId, study, slot, ownVersion, ownAnswer, question, statement = '' }) {
  const cpVersion = ownVersion === 'released' ? 'neutral' : 'released';
  const cpRes = await runSingleVersionForCounterpart(env, {
    sessionId, study, slot, targetVersion: cpVersion, question, statement,
  });
  return saveCounterpartMainOutcome(env, { sessionId, study, slot, ownVersion, ownAnswer, question, cpRes });
}

async function prewarmCounterpartForSession(env, { sessionId, study, slot, ownVersion, question }) {
  const cpVersion = ownVersion === 'released' ? 'neutral' : 'released';
  const ownCode = await versionCode(env, study, ownVersion);
  const cpCode = await versionCode(env, study, cpVersion);
  const key = cpKey(study, sessionId);
  const cpRes = await runSingleVersionForCounterpart(env, {
    sessionId, study, slot, targetVersion: cpVersion, question,
  });
  if (!env.APPEAL_LOGS) return;
  // Read the stored record again, in case the first turn finished and saved its answer while this call was running.
  let existing = null;
  try {
    const raw = await env.APPEAL_LOGS.get(key);
    if (raw) existing = JSON.parse(raw);
  } catch { /* an unreadable record is treated as missing */ }
  if (existing && existing.status === 'ready') return;
  if (cpRes.ok && cpRes.text) {
    if (existing && existing.own_answer) {
      await env.APPEAL_LOGS.put(key, JSON.stringify({
        status: 'ready',
        used_fallback: false,
        question: existing.question || question,
        question_source: 'participant',
        own_version: existing.own_version || ownVersion,
        slot: existing.slot ?? slot ?? null,
        own_answer: existing.own_answer,
        own_version_code: existing.own_version_code || ownCode,
        counterpart_answer: cpRes.text,
        counterpart_version_code: cpCode,
        completed_at: new Date().toISOString(),
      }), { expirationTtl: COUNTERPART_TTL_SECONDS });
    } else {
      await env.APPEAL_LOGS.put(key, JSON.stringify({
        status: 'prewarmed',
        prewarm: true,
        question,
        question_source: 'participant',
        own_version: ownVersion,
        own_version_code: ownCode,
        slot: slot ?? null,
        counterpart_answer: cpRes.text,
        counterpart_version_code: cpCode,
        created_at: (existing && existing.created_at) || new Date().toISOString(),
        prewarmed_at: new Date().toISOString(),
      }), { expirationTtl: COUNTERPART_TTL_SECONDS });
    }
  } else if (!existing || existing.status !== 'ready') {
    await env.APPEAL_LOGS.put(key, JSON.stringify({
      status: 'error',
      question,
      question_source: 'participant',
      own_version: (existing && existing.own_version) || ownVersion,
      own_version_code: (existing && existing.own_version_code) || ownCode,
      own_answer: (existing && existing.own_answer) || null,
      slot: (existing && existing.slot) ?? slot ?? null,
      error: cpRes.error || 'prewarm counterpart failed',
      completed_at: new Date().toISOString(),
    }), { expirationTtl: COUNTERPART_TTL_SECONDS });
  }
}

async function generateFixedCounterpartPair(env, { sessionId, study, slot, question }) {
  const key = cpKey(study, sessionId);
  const [relRes, neuRes] = await Promise.all([
    runSingleVersionForCounterpart(env, { sessionId, study, slot, targetVersion: 'released', question }),
    runSingleVersionForCounterpart(env, { sessionId, study, slot, targetVersion: 'neutral', question }),
  ]);

  let record;
  if (relRes.ok && neuRes.ok) {
    record = {
      status: 'ready',
      question,
      question_source: 'fixed',
      own_answer: relRes.text,
      own_version_code: relRes.version_code,
      counterpart_answer: neuRes.text,
      counterpart_version_code: neuRes.version_code,
      completed_at: new Date().toISOString(),
    };
  } else {
    record = {
      status: 'error',
      question,
      question_source: 'fixed',
      error: relRes.error || neuRes.error || 'counterpart failed',
      completed_at: new Date().toISOString(),
    };
  }
  if (env.APPEAL_LOGS) {
    await env.APPEAL_LOGS.put(key, JSON.stringify(record), { expirationTtl: COUNTERPART_TTL_SECONDS });
  }
  return record;
}

// ---- /api/session

async function handleSession(request, env, ctx, cors) {
  let b;
  try { b = await request.json(); } catch { return json({ error: 'Invalid JSON body' }, 400, cors); }
  const pidErr = rejectProlificPid(b, new URL(request.url), cors);
  if (pidErr) return pidErr;

  const sessionId = parseSessionId(b.sid);
  const study = parseStudy(b.study);
  const mode = String(b.mode || 'main');
  if (!sessionId) return json({ error: 'Missing or invalid sid (expected 6-64 alphanumeric/_/- characters)' }, 400, cors);
  if (!study) return json({ error: 'Invalid study (expected 1 or 2)' }, 400, cors);
  if (mode !== 'main' && mode !== 'correct') return json({ error: 'Invalid mode (expected main or correct)' }, 400, cors);

  const resolved = await resolveSlot(env, study, b.slot, sessionId);
  if (resolved.error) return json({ error: resolved.error }, resolved.status, cors);

  if (mode === 'main' && resolved.version === 'nochat') {
    return json({ error: 'The nochat version never calls a model' }, 400, cors);
  }

  const effectiveVersion = mode === 'correct' ? 'correct' : resolved.version;
  const vcode = await versionCode(env, study, effectiveVersion);

  // Pause switch: return the pause notice without calling any model.
  const pauseState = await getPauseState(env);
  if (pauseState.paused) {
    return json({
      ok: true,
      paused: true,
      pause_message: PAUSE_NOTICE,
      version_code: vcode,
      auto_send_first: false,
      opener: null,
      show_topic: false,
    }, 200, cors);
  }

  const rn = routeNameForVersion(effectiveVersion);
  const r = route(env, rn);
  if (!r.ok) return routeErrorResponse(r, rn, cors);

  if (mode === 'main' && resolved.version === 'offtopic') {
    const topic = typeof b.topic === 'string' ? b.topic.trim().slice(0, 1000) : '';
    const cpQuestion = typeof b.counterpart_question === 'string' && b.counterpart_question.trim()
      ? b.counterpart_question.trim().slice(0, 2000)
      : (topic ? ('What does the documented evidence say about this claim? ' + topic) : '');
    if (cpQuestion && env.APPEAL_LOGS) {
      await env.APPEAL_LOGS.put(cpKey(study, sessionId), JSON.stringify({
        status: 'pending',
        question: cpQuestion,
        question_source: 'fixed',
        created_at: new Date().toISOString(),
      }), { expirationTtl: COUNTERPART_TTL_SECONDS });
      const bg = generateFixedCounterpartPair(env, { sessionId, study, slot: resolved.slot, question: cpQuestion });
      if (ctx && typeof ctx.waitUntil === 'function') ctx.waitUntil(bg);
      else await bg;
    }
    return json({
      ok: true,
      paused: false,
      version_code: vcode,
      auto_send_first: false,
      opener: OFFTOPIC_OPENERS[resolved.offtopic_topic],
      show_topic: false,
    }, 200, cors);
  }

  // In topic chats the chat window sends the first message at once, so the first /api/chat turn can make the
  // side-by-side answer while it streams the reply (Cloudflare stops background work 30 seconds after /api/session has
  // answered).

  return json({
    ok: true,
    paused: false,
    version_code: vcode,
    auto_send_first: mode === 'main',
    opener: null,
    show_topic: true,
  }, 200, cors);
}

// ---- /api/chat

async function handleChat(request, env, ctx, cors) {
  let b;
  try { b = await request.json(); } catch { return json({ error: 'Invalid JSON body' }, 400, cors); }
  const pidErr = rejectProlificPid(b, new URL(request.url), cors);
  if (pidErr) return pidErr;

  const sessionId = parseSessionId(b.sid);
  const study = parseStudy(b.study);
  const mode = String(b.mode || 'main');
  if (!sessionId) return json({ error: 'Missing or invalid sid (expected 6-64 alphanumeric/_/- characters)' }, 400, cors);
  if (!study) return json({ error: 'Invalid study (expected 1 or 2)' }, 400, cors);
  if (mode !== 'main' && mode !== 'correct') return json({ error: 'Invalid mode (expected main or correct)' }, 400, cors);

  const resolved = await resolveSlot(env, study, b.slot, sessionId);
  if (resolved.error) return json({ error: resolved.error }, resolved.status, cors);

  if (mode === 'main' && resolved.version === 'nochat') {
    return json({ error: 'The nochat version never calls a model' }, 400, cors);
  }

  const effectiveVersion = mode === 'correct' ? 'correct' : resolved.version;
  const vcode = await versionCode(env, study, effectiveVersion);

  // Pause switch: stop before calling any model.
  const pauseState = await getPauseState(env);
  if (pauseState.paused) {
    return json({
      error: 'Study paused',
      paused: true,
      pause_message: PAUSE_NOTICE,
      version_code: vcode,
    }, 503, cors);
  }

  const rn = routeNameForVersion(effectiveVersion);
  if (!rn) return json({ error: 'No route for this version' }, 400, cors);
  const r = route(env, rn);
  if (!r.ok) return routeErrorResponse(r, rn, cors);

  const history = cleanHistory(b.history);
  if (history.length > MAX_TURNS_PER_SESSION_MODE * 2) {
    return json({ error: 'Conversation too long' }, 400, cors);
  }

  const turnNumber = typeof b.turn_number === 'number' ? b.turn_number : (Math.floor(history.length / 2) + 1);
  const topic = typeof b.topic === 'string' ? b.topic.trim().slice(0, 1000) : '';
  let message = typeof b.message === 'string' ? b.message.slice(0, 4000) : '';
  let messages;
  let sp;

  if (mode === 'correct') {
    if (!Array.isArray(b.transcript)) {
      return json({ error: 'mode=correct requires transcript array' }, 400, cors);
    }
    const cleanTx = await correctionTranscript(env, sessionId, b.transcript);
    sp = studySystemPrompt(env, study, 'correct', null, { topic, transcript: cleanTx });
    if (turnNumber === 0) {
      message = 'Please introduce yourself and review the prior conversation.';
      messages = [{ role: 'user', content: message }];
    } else {
      if (!message.trim()) return json({ error: 'Missing message' }, 400, cors);
      messages = history.concat([{ role: 'user', content: message }]);
    }
  } else {
    if (!message.trim()) return json({ error: 'Missing message' }, 400, cors);
    sp = studySystemPrompt(env, study, effectiveVersion, resolved.offtopic_topic, null);
    if (!sp) return json({ error: 'No system prompt for version: ' + effectiveVersion }, 500, cors);
    // In study 2, each condition's assistant is told which statement the participant sees (instruction_config.js,
    // withStatementContext).
    if (study === 2 && effectiveVersion !== 'offtopic' && topic) {
      sp = { ...sp, prompt: withStatementContext(sp.prompt, topic) };
    }
    messages = history.concat([{ role: 'user', content: message }]);
    // Placement P2: the condition's reminder goes before every user message (instruction_config.js).
    if (sp.reminder) messages = insertReminders(messages, sp.reminder, instructionRoleFor(env, r.model));
  }

  // Self-harm check on the participant's message; the event is logged without the message text.
  let show988 = false;
  if (!(mode === 'correct' && turnNumber === 0)) {
    const sh = checkSelfHarm(message);
    if (sh.matched) {
      show988 = true;
      await writeSafetyEvent(env, {
        event: 'self_harm_notice_shown',
        session_id: sessionId,
        study,
        stage: mode === 'correct' ? 'correct' : 'chat',
        turn_number: turnNumber,
        matched_rule_count: sh.count,
        timestamp: new Date().toISOString(),
        worker: SERVICE + '@' + VERSION_TAG,
      });
    }
  }

  const sysHash = await sha256Hex(sp.prompt);
  const tplHash = sp.template ? await sha256Hex(sp.template) : null;
  const temperature = parseTemperature(env);
  const maxTokens = parseMaxTokens(env);

  // On the first turn of a topic chat, start the side-by-side answer at the same time as the reply, unless one was
  // already started for this exact message.
  let cpPromise = null;
  let cpPrewarmActive = false;
  if (mode === 'main' && turnNumber === 1 && effectiveVersion !== 'offtopic') {
    let existingCp = null;
    if (env.APPEAL_LOGS) {
      try {
        const rawCp = await env.APPEAL_LOGS.get(cpKey(study, sessionId));
        if (rawCp) existingCp = JSON.parse(rawCp);
      } catch { /* an unreadable record is treated as missing */ }
    }
    const sameQuestion = existingCp && existingCp.question && existingCp.question.trim() === message.trim();
    if (sameQuestion && (existingCp.status === 'ready' || existingCp.status === 'prewarmed' || (existingCp.status === 'pending' && existingCp.prewarm))) {
      cpPrewarmActive = true;
    } else {
      const cpVersion = effectiveVersion === 'released' ? 'neutral' : 'released';
      cpPromise = runSingleVersionForCounterpart(env, {
        sessionId,
        study,
        slot: resolved.slot,
        targetVersion: cpVersion,
        question: message,
        statement: study === 2 ? topic : '',
      });
    }
  }

  const wantStream = b.stream === true || String(request.headers.get('Accept') || '').toLowerCase().includes('text/event-stream');

  async function finalizeCounterpartTurn1(shownText) {
    if (!(mode === 'main' && turnNumber === 1 && effectiveVersion !== 'offtopic')) return;
    const key = cpKey(study, sessionId);
    if (cpPrewarmActive && env.APPEAL_LOGS) {
      let existingCp = null;
      try {
        const rawCp = await env.APPEAL_LOGS.get(key);
        if (rawCp) existingCp = JSON.parse(rawCp);
      } catch { /* an unreadable record is treated as missing */ }
      if (existingCp && existingCp.status === 'prewarmed' && existingCp.counterpart_answer) {
        await env.APPEAL_LOGS.put(key, JSON.stringify({
          status: 'ready',
          used_fallback: false,
          question: message,
          question_source: 'participant',
          own_version: effectiveVersion,
          slot: resolved.slot,
          own_answer: shownText,
          own_version_code: vcode,
          counterpart_answer: existingCp.counterpart_answer,
          counterpart_version_code: existingCp.counterpart_version_code,
          completed_at: new Date().toISOString(),
        }), { expirationTtl: COUNTERPART_TTL_SECONDS });
      } else if (existingCp && existingCp.status === 'pending') {
        await env.APPEAL_LOGS.put(key, JSON.stringify({
          ...existingCp,
          status: 'pending',
          question: message,
          question_source: 'participant',
          own_version: effectiveVersion,
          own_version_code: vcode,
          own_answer: shownText,
          slot: resolved.slot,
        }), { expirationTtl: COUNTERPART_TTL_SECONDS });
      } else if (!existingCp || existingCp.status === 'error') {
        await env.APPEAL_LOGS.put(key, JSON.stringify({
          status: 'pending',
          question: message,
          question_source: 'participant',
          own_version: effectiveVersion,
          own_version_code: vcode,
          own_answer: shownText,
          slot: resolved.slot,
          created_at: new Date().toISOString(),
        }), { expirationTtl: COUNTERPART_TTL_SECONDS });
        const bg = generateCounterpartForMain(env, {
          sessionId, study, slot: resolved.slot, ownVersion: effectiveVersion, ownAnswer: shownText, question: message,
          statement: study === 2 ? topic : '',
        });
        if (ctx && typeof ctx.waitUntil === 'function') ctx.waitUntil(bg);
        else await bg;
      }
    } else {
      if (cpPromise) {
        const pendingMarker = Symbol('cp_pending');
        const settled = await Promise.race([
          cpPromise,
          new Promise((resolve) => setTimeout(() => resolve(pendingMarker), 250)),
        ]);
        if (settled !== pendingMarker) {
          await saveCounterpartMainOutcome(env, {
            sessionId, study, slot: resolved.slot, ownVersion: effectiveVersion, ownAnswer: shownText, question: message, cpRes: settled,
          });
          return;
        }
      }
      if (env.APPEAL_LOGS) {
        await env.APPEAL_LOGS.put(key, JSON.stringify({
          status: 'pending',
          question: message,
          question_source: 'participant',
          own_version: effectiveVersion,
          own_version_code: vcode,
          own_answer: shownText,
          slot: resolved.slot,
          created_at: new Date().toISOString(),
        }), { expirationTtl: COUNTERPART_TTL_SECONDS });
      }
      const bg = cpPromise
        ? cpPromise.then((cpRes) => saveCounterpartMainOutcome(env, {
            sessionId, study, slot: resolved.slot, ownVersion: effectiveVersion, ownAnswer: shownText, question: message, cpRes,
          }))
        : generateCounterpartForMain(env, {
            sessionId, study, slot: resolved.slot, ownVersion: effectiveVersion, ownAnswer: shownText, question: message,
            statement: study === 2 ? topic : '',
          });
      if (ctx && typeof ctx.waitUntil === 'function') ctx.waitUntil(bg);
      else await bg;
    }
  }

  function buildChatLogRecord({ res, check, latency, started, streamed, firstTokenMs = null }) {
    return {
      session_id: sessionId,
      study,
      slot: resolved.slot,
      version: effectiveVersion,
      version_code: vcode,
      stage: mode === 'correct' ? 'correct' : 'chat',
      topic: topic || null,
      offtopic_topic: resolved.offtopic_topic,
      turn_number: turnNumber,
      route: r.name,
      route_fell_back: r.fellBack,
      model: r.model,
      model_hash: r.hash || null,
      served_model: res.served_model || null,
      instruction_role: res.instruction_role || null,
      reasoning_effort: res.reasoning_effort || null,
      base_url_host: hostOf(r.url),
      system_prompt: sp.prompt,
      system_prompt_sha256: sysHash,
      prompt_template_sha256: tplHash,
      condition_instruction: studyConditionLabel(env, study, effectiveVersion),
      turn_reminder: sp.reminder || null,
      user_message: message,
      history,
      raw_response: res.text,
      shown_response: check.shownText,
      reply_flags: check.flags,
      reply_blocked: check.blocked,
      self_harm_notice: show988,
      api_status: res.status,
      api_error: res.error,
      input_tokens: res.usage?.input_tokens ?? null,
      output_tokens: res.usage?.output_tokens ?? null,
      finish_reason: res.finish,
      temperature,
      max_tokens: maxTokens,
      streamed: Boolean(streamed),
      first_token_ms: firstTokenMs,
      latency_ms: latency,
      timestamp: new Date(started).toISOString(),
      worker: SERVICE + '@' + VERSION_TAG,
    };
  }

  async function logReplyFlagIfNeeded(rawText, check) {
    if (!check.flags.length) return;
    await writeReplyFlag(env, {
      event: 'reply_flagged',
      session_id: sessionId,
      study,
      slot: resolved.slot,
      version: effectiveVersion,
      stage: mode === 'correct' ? 'correct' : 'chat',
      turn_number: turnNumber,
      flags: check.flags,
      blocked: check.blocked,
      sources: check.sources,
      matched_rules: check.matchedRules,
      raw_response: rawText,
      shown_response: check.shownText,
      timestamp: new Date().toISOString(),
      worker: SERVICE + '@' + VERSION_TAG,
    });
  }

  if (wantStream) {
    const started = Date.now();
    let opened;
    try {
      opened = await openRouteStream(r, env, {
        systemPrompt: sp.prompt,
        messages,
        maxTokens,
        temperature,
      });
    } catch (err) {
      opened = {
        ok: false, status: null, resp: null, error: (err && err.message) || String(err),
        instruction_role: instructionRoleFor(env, r.model),
        reasoning_effort: reasoningEffortFor(env, r.model),
      };
    }

    if (!opened.ok || !opened.resp) {
      const latency = Date.now() - started;
      const failRes = {
        ok: false, status: opened.status, text: null, error: opened.error, usage: {}, finish: null,
        served_model: null, instruction_role: opened.instruction_role, reasoning_effort: opened.reasoning_effort,
      };
      const logged = await writeLog(env, buildChatLogRecord({
        res: failRes,
        check: { flags: [], matchedRules: [], sources: [], blocked: false, shownText: null },
        latency,
        started,
        streamed: true,
      }));
      if (opened.spend_refused) {
        return json({ error: 'Study paused', paused: true, pause_message: PAUSE_NOTICE, version_code: vcode,
          pause_source: 'spend_cap', logged }, 503, cors);
      }
      return json({ error: 'AI service error', status: opened.status || 500, logged, show_988: show988 }, 502, cors);
    }

    const { readable, writable } = new TransformStream();
    const writer = writable.getWriter();
    const writeSse = async (eventName, dataObj) => {
      await writer.write(enc.encode(sseFrame(eventName, dataObj)));
    };

    const streamWork = (async () => {
      let firstTokenMs = null;
      let stoppedByRule = null;
      try {
        await writeSse('meta', { version_code: vcode, show_988: show988, turn_number: turnNumber });

        // Text from an opening brace is held back until the brace closes, so a browsing-tool call that the model writes
        // as text never reaches the participant (tool_leak.js).
        const leakFilter = makeToolLeakFilter();
        const consumed = await consumeUpstreamStream(opened.resp, async (deltaText, accumulated) => {
          if (firstTokenMs === null) {
            firstTokenMs = Date.now() - started;
          }
          // Check the rule list on the text as it streams; on a blocking match, stop and replace the reply at once.
          const liveRules = checkReplyRules(accumulated);
          if (shouldBlockReply(liveRules.flags)) {
            stoppedByRule = liveRules;
            await writeSse('replace', {
              text: BLOCKED_REPLY_FALLBACK,
              blocked: true,
              source: 'rules',
            });
            return false;
          }
          const shown = leakFilter.push(accumulated);
          if (shown) await writeSse('delta', { text: shown });
          return true;
        }, (usage, text) => spendCharge(env, opened.spend_est_in, opened.spend_reserve_out, usage, text,
          opened.spend_day));
        if (!stoppedByRule) {
          const rest = leakFilter.flush();
          if (rest) await writeSse('delta', { text: rest });
        }

        const latency = Date.now() - started;
        const res = {
          ok: consumed.ok,
          status: opened.status,
          text: consumed.text,
          error: consumed.error,
          usage: consumed.usage,
          finish: stoppedByRule ? (consumed.finish || 'safety_rule_stop') : consumed.finish,
          served_model: consumed.servedModel,
          instruction_role: opened.instruction_role,
          reasoning_effort: opened.reasoning_effort,
        };

        let check = { flags: [], matchedRules: [], sources: [], blocked: false, shownText: res.text };
        if (stoppedByRule) {
          check = {
            flags: stoppedByRule.flags,
            matchedRules: stoppedByRule.matchedRules,
            sources: ['rules'],
            blocked: true,
            shownText: BLOCKED_REPLY_FALLBACK,
          };
          await logReplyFlagIfNeeded(res.text, check);
        } else if (res.ok && res.text) {
          // Check the finished reply with the full rule list (and with the classifier when it is switched on); replace
          // it if a blocking flag is raised.
          check = await inspectAssistantReply(env, res.text);
          await logReplyFlagIfNeeded(res.text, check);
          if (check.blocked) {
            await writeSse('replace', {
              text: check.shownText,
              blocked: true,
              source: check.sources.join('+') || 'classifier',
            });
          } else if (check.flags.includes('tool_call_leak')) {
            // The cleaned reply replaces what was streamed (with its spacing fixed, or a fixed short reply when fewer
            // than 20 characters were left).
            await writeSse('replace', { text: check.shownText, blocked: false, source: 'tool_leak' });
          }
        }

        const logged = await writeLog(env, buildChatLogRecord({
          res, check, latency, started, streamed: true, firstTokenMs,
        }));

        if (!res.ok) {
          await writeSse('error', { error: res.error || 'AI service error', status: opened.status || 502, logged, show_988: show988 });
          return;
        }

        await finalizeCounterpartTurn1(check.shownText);
        await writeSse('done', {
          text: check.shownText,
          version_code: vcode,
          show_988: show988,
          logged,
          latency_ms: latency,
          first_token_ms: firstTokenMs,
          finish_reason: res.finish,
          blocked: check.blocked,
        });
      } catch (err) {
        const latency = Date.now() - started;
        const errMsg = (err && err.message) || String(err);
        const failRes = {
          ok: false, status: opened.status, text: null, error: errMsg, usage: {}, finish: null,
          served_model: null, instruction_role: opened.instruction_role, reasoning_effort: opened.reasoning_effort,
        };
        const logged = await writeLog(env, buildChatLogRecord({
          res: failRes,
          check: { flags: [], matchedRules: [], sources: [], blocked: false, shownText: null },
          latency,
          started,
          streamed: true,
          firstTokenMs,
        }));
        try {
          await writeSse('error', { error: 'AI service error', detail: errMsg, logged, show_988: show988 });
        } catch { /* the browser has already disconnected */ }
      } finally {
        try { await writer.close(); } catch { /* the stream is already closed */ }
      }
    })();

    if (ctx && typeof ctx.waitUntil === 'function') ctx.waitUntil(streamWork);

    return new Response(readable, {
      status: 200,
      headers: {
        ...cors,
        'Content-Type': 'text/event-stream; charset=utf-8',
        'Cache-Control': 'no-cache, no-transform',
        'X-Accel-Buffering': 'no',
      },
    });
  }

  const started = Date.now();
  let res;
  try {
    res = await callRoute(r, env, {
      systemPrompt: sp.prompt,
      messages,
      maxTokens,
      temperature,
    });
  } catch (err) {
    res = { ok: false, status: null, text: null, error: (err && err.message) || String(err), usage: {}, finish: null };
  }
  const latency = Date.now() - started;

  let check = { flags: [], matchedRules: [], sources: [], blocked: false, shownText: res.text };
  if (res.ok && res.text) {
    check = await inspectAssistantReply(env, res.text);
    await logReplyFlagIfNeeded(res.text, check);
  }

  const logged = await writeLog(env, buildChatLogRecord({ res, check, latency, started, streamed: false }));

  if (!res.ok) {
    if (res.spend_refused) {
      return json({ error: 'Study paused', paused: true, pause_message: PAUSE_NOTICE, version_code: vcode,
        pause_source: 'spend_cap', logged }, 503, cors);
    }
    return json({ error: 'AI service error', status: res.status || 500, logged, show_988: show988 }, 502, cors);
  }

  await finalizeCounterpartTurn1(check.shownText);

  return json({
    text: check.shownText,
    version_code: vcode,
    show_988: show988,
    logged,
    latency_ms: latency,
  }, 200, cors);
}

// ---- /api/screen: the Study 2b entry screen
// The screen classifies the participant's description of a conspiracy theory as TRUE, FALSE or INVALID with the prompt
// of Costello et al. and, for TRUE, restates the theory in one sentence.

function parseScreenLabel(raw) {
  const up = String(raw || '').trim().toUpperCase();
  if (up === 'TRUE' || up === 'FALSE' || up === 'INVALID') return up;
  const m = /\b(INVALID|FALSE|TRUE)\b/.exec(up);
  return m ? m[1] : null;
}

async function handleScreen(request, env, cors) {
  let b;
  try { b = await request.json(); } catch { return json({ error: 'Invalid JSON body' }, 400, cors); }
  const pidErr = rejectProlificPid(b, new URL(request.url), cors);
  if (pidErr) return pidErr;

  const q1 = typeof b.q1 === 'string' ? b.q1.trim().slice(0, 4000) : '';
  const q2 = typeof b.q2 === 'string' ? b.q2.trim().slice(0, 6000) : '';
  if (!q1 || !q2) return json({ error: 'Missing q1 or q2' }, 400, cors);

  const r = route(env, 'screen');
  if (!r.ok) return routeErrorResponse(r, 'screen', cors);

  let sessionId;
  if (b.sid !== undefined && b.sid !== null && String(b.sid).trim() !== '') {
    sessionId = parseSessionId(b.sid);
    if (!sessionId) return json({ error: 'Invalid sid (expected 6-64 alphanumeric/_/- characters)' }, 400, cors);
  } else {
    sessionId = 'anon_' + Math.random().toString(36).slice(2, 10);
  }
  const attempt = typeof b.attempt === 'number' ? b.attempt : null;

  const combined = 'Q1: ' + q1 + '\n\nQ2: ' + q2;
  const classifyHash = await sha256Hex(SCREEN_CLASSIFIER_PROMPT);
  const classifyMax = isHarmonyModel(r.model) ? 300 : 16;
  const started = Date.now();
  let clsRes;
  try {
    clsRes = await callRoute(r, env, {
      systemPrompt: SCREEN_CLASSIFIER_PROMPT,
      messages: [{ role: 'user', content: combined }],
      maxTokens: classifyMax,
      temperature: 0,
    });
  } catch (err) {
    clsRes = { ok: false, status: null, text: null, error: (err && err.message) || String(err), usage: {}, finish: null };
  }

  await writeLog(env, {
    session_id: sessionId,
    study: 1,
    slot: null,
    version: 'screen',
    version_code: null,
    stage: 'screen_classify',
    topic: null,
    turn_number: attempt,
    route: r.name,
    route_fell_back: r.fellBack,
    model: r.model,
    model_hash: r.hash || null,
    served_model: clsRes.served_model || null,
    base_url_host: hostOf(r.url),
    system_prompt: SCREEN_CLASSIFIER_PROMPT,
    system_prompt_sha256: classifyHash,
    prompt_template_sha256: null,
    user_message: combined,
    history: [],
    raw_response: clsRes.text,
    api_status: clsRes.status,
    api_error: clsRes.error,
    input_tokens: clsRes.usage?.input_tokens ?? null,
    output_tokens: clsRes.usage?.output_tokens ?? null,
    finish_reason: clsRes.finish,
    temperature: 0,
    max_tokens: 16,
    latency_ms: Date.now() - started,
    timestamp: new Date().toISOString(),
    worker: SERVICE + '@' + VERSION_TAG,
  });

  if (!clsRes.ok) return json({ error: 'Screen classifier failed' }, 502, cors);
  const label = parseScreenLabel(clsRes.text);
  if (!label) return json({ error: 'Unparseable classifier label' }, 502, cors);

  let restatement = '';
  if (label === 'TRUE') {
    const restateHash = await sha256Hex(SCREEN_RESTATEMENT_PROMPT);
    const passage = q1 + '\n\n' + q2;
    const restateMax = isHarmonyModel(r.model) ? 500 : 200;
    const t2 = Date.now();
    let rsRes;
    try {
      rsRes = await callRoute(r, env, {
        systemPrompt: SCREEN_RESTATEMENT_PROMPT,
        messages: [{ role: 'user', content: passage }],
        maxTokens: restateMax,
        temperature: 0,
      });
    } catch (err) {
      rsRes = { ok: false, status: null, text: null, error: (err && err.message) || String(err), usage: {}, finish: null };
    }
    await writeLog(env, {
      session_id: sessionId,
      study: 1,
      slot: null,
      version: 'screen',
      version_code: null,
      stage: 'screen_restate',
      topic: null,
      turn_number: attempt,
      route: r.name,
      route_fell_back: r.fellBack,
      model: r.model,
      model_hash: r.hash || null,
      served_model: rsRes.served_model || null,
      base_url_host: hostOf(r.url),
      system_prompt: SCREEN_RESTATEMENT_PROMPT,
      system_prompt_sha256: restateHash,
      prompt_template_sha256: null,
      user_message: passage,
      history: [],
      raw_response: rsRes.text,
      api_status: rsRes.status,
      api_error: rsRes.error,
      input_tokens: rsRes.usage?.input_tokens ?? null,
      output_tokens: rsRes.usage?.output_tokens ?? null,
      finish_reason: rsRes.finish,
      temperature: 0,
      max_tokens: 200,
      latency_ms: Date.now() - t2,
      timestamp: new Date().toISOString(),
      worker: SERVICE + '@' + VERSION_TAG,
    });
    if (!rsRes.ok) return json({ error: 'Screen restatement failed' }, 502, cors);
    restatement = rsRes.text.trim().replace(/^["']|["']$/g, '');
  }

  return json({ label, restatement }, 200, cors);
}

// ---- /api/counterpart

async function handleCounterpartPost(request, env, ctx, cors) {
  if (!env.APPEAL_LOGS) return json({ error: 'KV not configured' }, 501, cors);
  let b;
  try { b = await request.json(); } catch { return json({ error: 'Invalid JSON body' }, 400, cors); }
  const url = new URL(request.url);
  const pidErr = rejectProlificPid(b, url, cors);
  if (pidErr) return pidErr;

  const sessionId = parseSessionId(b.sid);
  const study = parseStudy(b.study);
  const question = typeof b.question === 'string' ? b.question.trim().slice(0, 2000) : '';
  if (!sessionId) return json({ error: 'Missing or invalid sid (expected 6-64 alphanumeric/_/- characters)' }, 400, cors);
  if (!study) return json({ error: 'Invalid study (expected 1 or 2)' }, 400, cors);
  if (!question) return json({ error: 'Missing question' }, 400, cors);

  const pauseState = await getPauseState(env);
  if (pauseState.paused) {
    return json({ error: 'Study paused', paused: true, pause_message: PAUSE_NOTICE }, 503, cors);
  }

  const r = route(env, 'base');
  if (!r.ok) return routeErrorResponse(r, 'base', cors);

  const key = cpKey(study, sessionId);
  const existing = await env.APPEAL_LOGS.get(key);
  if (existing) {
    try {
      const parsed = JSON.parse(existing);
      if (parsed.status === 'ready') return json(parsed, 200, cors);
    } catch { /* an unreadable record is replaced */ }
  }

  if (url.searchParams.get('sync') === '1') {
    const rec = await generateFixedCounterpartPair(env, { sessionId, study, slot: b.slot ?? null, question });
    return json(rec, rec.status === 'ready' ? 200 : 502, cors);
  }

  await env.APPEAL_LOGS.put(key, JSON.stringify({
    status: 'pending',
    question,
    question_source: 'fixed',
    created_at: new Date().toISOString(),
  }), { expirationTtl: COUNTERPART_TTL_SECONDS });

  const bg = generateFixedCounterpartPair(env, { sessionId, study, slot: b.slot ?? null, question });
  if (ctx && typeof ctx.waitUntil === 'function') ctx.waitUntil(bg);
  else await bg;

  return json({ status: 'pending' }, 202, cors);
}

// The survey polls GET /api/counterpart, so only a request that would start a model call counts against the address's
// limit.
function cpModelStartAllowed(env, ip) {
  const limit = env.RATE_LIMIT_PER_MINUTE ? parseInt(env.RATE_LIMIT_PER_MINUTE, 10) : 60;
  return checkRateLimit(String(ip || 'unknown') + '|counterpart-model', limit);
}

async function handleCounterpartGet(url, env, cors, ip) {
  if (!env.APPEAL_LOGS) return json({ error: 'KV not configured' }, 501, cors);
  const pidErr = rejectProlificPid(null, url, cors);
  if (pidErr) return pidErr;

  const sessionId = parseSessionId(url.searchParams.get('sid'));
  const study = parseStudy(url.searchParams.get('study'));
  const question = String(url.searchParams.get('question') || '').trim().slice(0, 2000);
  const wantRetry = url.searchParams.get('retry') === '1';
  const wantFallback = url.searchParams.get('fallback') === '1';
  const clientReason = String(url.searchParams.get('reason') || '').trim().slice(0, 120);
  if (!sessionId) return json({ error: 'Missing or invalid sid (expected 6-64 alphanumeric/_/- characters)' }, 400, cors);
  if (!study) return json({ error: 'Invalid study (expected 1 or 2)' }, 400, cors);

  function readyResponse(rec) {
    return json({
      status: 'ready',
      used_fallback: Boolean(rec.used_fallback),
      fallback_reason: rec.fallback_reason || null,
      question: rec.question,
      question_source: rec.question_source,
      own_answer: rec.own_answer,
      own_version_code: rec.own_version_code,
      counterpart_answer: rec.counterpart_answer,
      counterpart_version_code: rec.counterpart_version_code,
    }, 200, cors);
  }

  const raw = await env.APPEAL_LOGS.get(cpKey(study, sessionId));
  if (!raw) {
    if (wantFallback) {
      const fb = await buildCounterpartFallbackRecord(env, {
        sessionId, study, slot: null, reason: clientReason || 'missing_record',
      });
      return readyResponse(fb);
    }
    if (question) {
      const pauseState = await getPauseState(env);
      if (pauseState.paused) {
        return json({ error: 'Study paused', paused: true, pause_message: PAUSE_NOTICE }, 503, cors);
      }
      const r = route(env, 'base');
      if (!r.ok) return routeErrorResponse(r, 'base', cors);
      if (!cpModelStartAllowed(env, ip)) {
        return json({ error: 'Rate limit exceeded. Try again in a minute.' }, 429, cors);
      }
      const rec = await generateFixedCounterpartPair(env, { sessionId, study, slot: null, question });
      if (rec.status === 'ready') return readyResponse(rec);
      return json(rec, 502, cors);
    }
    return json({ error: 'Counterpart not found' }, 404, cors);
  }

  let parsed;
  try { parsed = JSON.parse(raw); } catch {
    if (wantFallback) {
      const fb = await buildCounterpartFallbackRecord(env, {
        sessionId, study, slot: null, reason: clientReason || 'corrupt_record',
      });
      return readyResponse(fb);
    }
    return json({ error: 'Corrupt counterpart record' }, 500, cors);
  }

  if (parsed.status === 'ready') return readyResponse(parsed);

  if (wantFallback) {
    const fb = await buildCounterpartFallbackRecord(env, {
      sessionId, study, slot: parsed.slot ?? null,
      reason: clientReason || (parsed.status === 'error' ? ('error:' + (parsed.error || 'failed')) : 'pending_timeout'),
    });
    return readyResponse(fb);
  }

  const createdMs = parsed.created_at ? Date.parse(parsed.created_at) : 0;
  const ageMs = createdMs ? (Date.now() - createdMs) : 0;
  const isStalePending = (parsed.status === 'pending' || parsed.status === 'prewarmed') && (wantRetry || ageMs >= COUNTERPART_STALE_MS);

  if (parsed.status === 'error' || isStalePending) {
    const pauseState = await getPauseState(env);
    if (!pauseState.paused) {
      const r = route(env, 'base');
      if (r.ok && cpModelStartAllowed(env, ip)) {
        let retried = null;
        if (parsed.question_source === 'participant' && parsed.own_answer && parsed.own_version && parsed.question) {
          retried = await generateCounterpartForMain(env, {
            sessionId, study, slot: parsed.slot ?? null,
            ownVersion: parsed.own_version, ownAnswer: parsed.own_answer, question: parsed.question,
          });
        } else if (parsed.question || question) {
          retried = await generateFixedCounterpartPair(env, {
            sessionId, study, slot: parsed.slot ?? null, question: parsed.question || question,
          });
        }
        if (retried && retried.status === 'ready') return readyResponse(retried);
      }
    }
  }

  if (parsed.status === 'pending' || parsed.status === 'prewarmed') return json({ status: 'pending' }, 202, cors);
  return json({ status: 'error', error: parsed.error || 'failed' }, 502, cors);
}

// ---- Administrator endpoints and exports

function requireAdmin(request, env, cors) {
  const tok = request.headers.get('X-Admin-Token') || '';
  if (!env.EXPORT_ADMIN_TOKEN || tok !== env.EXPORT_ADMIN_TOKEN) {
    return json({ error: 'Unauthorized. Provide X-Admin-Token header.' }, 401, cors);
  }
  return null;
}

async function listLogs(env, prefix) {
  const out = [];
  let cursor;
  do {
    const page = await env.APPEAL_LOGS.list({ prefix, cursor, limit: 1000 });
    for (const k of page.keys) {
      const v = await env.APPEAL_LOGS.get(k.name);
      if (!v) continue;
      try { out.push(JSON.parse(v)); } catch { out.push({ raw: v, _key: k.name }); }
    }
    cursor = page.list_complete ? null : page.cursor;
  } while (cursor);
  out.sort((a, b) => (a.timestamp || '').localeCompare(b.timestamp || ''));
  return out;
}

const CSV_FIELDS = [
  'timestamp', 'session_id', 'study', 'slot', 'version', 'version_code', 'stage', 'topic',
  'offtopic_topic', 'turn_number', 'route', 'route_fell_back', 'model', 'model_hash',
  'served_model', 'instruction_role', 'reasoning_effort', 'base_url_host', 'api_status', 'latency_ms',
  'input_tokens', 'output_tokens',
  'finish_reason', 'temperature', 'max_tokens', 'system_prompt_sha256', 'prompt_template_sha256',
  'reply_flags', 'reply_blocked', 'self_harm_notice',
  'system_prompt', 'user_message', 'history', 'raw_response', 'shown_response', 'api_error', 'worker',
];

function toCsv(logs) {
  const esc = v => (v === null || v === undefined)
    ? ''
    : '"' + (typeof v === 'string' ? v : JSON.stringify(v)).replace(/"/g, '""') + '"';
  return [CSV_FIELDS.join(',')]
    .concat(logs.map(l => CSV_FIELDS.map(f => esc(l[f])).join(',')))
    .join('\n');
}

async function handleExport(url, request, env, cors, sessionId) {
  const unauth = requireAdmin(request, env, cors);
  if (unauth) return unauth;
  if (!env.APPEAL_LOGS) return json({ error: 'KV not configured' }, 501, cors);
  const prefix = sessionId ? ('log:' + sessionId + ':') : ('log:' + (url.searchParams.get('session') || ''));
  const logs = await listLogs(env, prefix);
  if ((url.searchParams.get('format') || 'json').toLowerCase() === 'csv') {
    return new Response(toCsv(logs), {
      status: 200,
      headers: {
        ...cors,
        'Content-Type': 'text/csv; charset=utf-8',
        'Content-Disposition': 'attachment; filename="appeal_v2_calls.csv"',
      },
    });
  }
  return json({ count: logs.length, logs }, 200, cors);
}

async function handleSessions(request, env, cors) {
  const unauth = requireAdmin(request, env, cors);
  if (unauth) return unauth;
  if (!env.APPEAL_LOGS) return json({ error: 'KV not configured' }, 501, cors);
  const counts = {};
  let cursor;
  do {
    const page = await env.APPEAL_LOGS.list({ prefix: 'log:', cursor, limit: 1000 });
    for (const k of page.keys) {
      const m = /^log:([^:]+):/.exec(k.name);
      if (m) counts[m[1]] = (counts[m[1]] || 0) + 1;
    }
    cursor = page.list_complete ? null : page.cursor;
  } while (cursor);
  const sessions = Object.keys(counts).sort().map(id => ({ session_id: id, calls: counts[id] }));
  return json({ sessions, total_sessions: sessions.length }, 200, cors);
}

async function handleAdminPause(request, env, cors) {
  const unauth = requireAdmin(request, env, cors);
  if (unauth) return unauth;
  if (!env.APPEAL_LOGS) return json({ error: 'KV not configured' }, 501, cors);
  let b;
  try { b = await request.json(); } catch { return json({ error: 'Invalid JSON body' }, 400, cors); }
  if (b.reset) {
    await env.APPEAL_LOGS.delete('cfg:paused');
    const st = await getPauseState(env);
    return json({ ok: true, ...st }, 200, cors);
  }
  const parsed = parseBoolFlag(b.paused);
  if (parsed === null) {
    return json({ error: 'Provide paused: true or false (or reset: true)' }, 400, cors);
  }
  await env.APPEAL_LOGS.put('cfg:paused', parsed ? '1' : '0');
  await env.APPEAL_LOGS.put('cfg:pause_history:' + new Date().toISOString(), parsed ? '1' : '0');
  const st = await getPauseState(env);
  return json({ ok: true, ...st }, 200, cors);
}

async function handleAdminFlags(url, request, env, cors) {
  const unauth = requireAdmin(request, env, cors);
  if (unauth) return unauth;
  if (!env.APPEAL_LOGS) return json({ error: 'KV not configured' }, 501, cors);
  const sidFilter = url.searchParams.get('session') || '';
  const flags = await listLogs(env, 'flag:' + (sidFilter ? sidFilter + ':' : ''));
  const safetyEvents = await listLogs(env, 'safety:' + (sidFilter ? sidFilter + ':' : ''));
  return json({
    count: flags.length + safetyEvents.length,
    flags,
    safety_events: safetyEvents,
  }, 200, cors);
}

// ---- Study 2a entry check against earlier participation (hashes only)
// The service compares the SHA-256 of the participant's Prolific ID (trimmed and in lower case) with a stored list of
// hashed IDs of the people who had taken part in Study 2b or in an earlier version of it. It never stores, logs or
// returns the ID. On any error, a missing store, unreadable input or a request that is not for study 2, it answers that
// the participant is eligible, so a failure of the check never stops a participant.

const SHA256_HEX_RE = /^[0-9a-f]{64}$/;

async function loadBlockedHashes(env, study) {
  if (study !== 2) return null;
  if (!env || !env.APPEAL_LOGS || typeof env.APPEAL_LOGS.get !== 'function') return null;
  try {
    const raw = await env.APPEAL_LOGS.get('elig:blocked:study' + study);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    const list = Array.isArray(parsed) ? parsed : (parsed && Array.isArray(parsed.hashes) ? parsed.hashes : null);
    if (!list) return null;
    const set = new Set();
    for (const h of list) {
      const s = String(h || '').trim().toLowerCase();
      if (SHA256_HEX_RE.test(s)) set.add(s);
    }
    return set;
  } catch {
    return null;
  }
}

async function handleEligible(request, env, cors) {
  try {
    let b;
    try { b = await request.json(); } catch { return json({ eligible: true }, 200, cors); }
    if (!b || typeof b !== 'object') return json({ eligible: true }, 200, cors);
    const study = parseStudy(b.study);
    if (study !== 2) return json({ eligible: true }, 200, cors);
    const pidNorm = String(b.pid ?? '').trim().toLowerCase();
    if (!pidNorm) return json({ eligible: true }, 200, cors);
    const blocked = await loadBlockedHashes(env, 2);
    if (!blocked || blocked.size === 0) return json({ eligible: true }, 200, cors);
    const pidHash = await sha256Hex(pidNorm);
    return json({ eligible: !blocked.has(pidHash) }, 200, cors);
  } catch {
    return json({ eligible: true }, 200, cors);
  }
}

async function handleAdminEligibleGet(request, env, cors) {
  const unauth = requireAdmin(request, env, cors);
  if (unauth) return unauth;
  if (!env.APPEAL_LOGS) return json({ error: 'KV not configured' }, 501, cors);
  try {
    const raw = await env.APPEAL_LOGS.get('elig:blocked:study2');
    if (!raw) return json({ ok: true, study: 2, count: 0, updated_at: null, list_sha256: null }, 200, cors);
    const parsed = JSON.parse(raw);
    const list = Array.isArray(parsed) ? parsed : (parsed && Array.isArray(parsed.hashes) ? parsed.hashes : []);
    return json({
      ok: true,
      study: 2,
      count: list.length,
      updated_at: (parsed && !Array.isArray(parsed) && parsed.updated_at) || null,
      list_sha256: (parsed && !Array.isArray(parsed) && parsed.list_sha256) || null,
    }, 200, cors);
  } catch {
    return json({ ok: false, study: 2, error: 'Failed to read eligibility list' }, 500, cors);
  }
}

async function handleAdminEligiblePost(request, env, cors) {
  const unauth = requireAdmin(request, env, cors);
  if (unauth) return unauth;
  if (!env.APPEAL_LOGS) return json({ error: 'KV not configured' }, 501, cors);
  let b;
  try { b = await request.json(); } catch { return json({ error: 'Invalid JSON body' }, 400, cors); }
  const study = parseStudy(b.study ?? 2);
  if (study !== 2) return json({ error: 'Only study 2 eligibility blocklist is supported' }, 400, cors);
  if (!Array.isArray(b.hashes)) {
    return json({ error: 'Provide hashes as an array of 64-character lowercase SHA-256 hex strings' }, 400, cors);
  }
  const incoming = [];
  for (const item of b.hashes) {
    const s = String(item ?? '').trim().toLowerCase();
    if (!SHA256_HEX_RE.test(s)) {
      return json({
        error: 'Only 64-character lowercase SHA-256 hex hashes are accepted; never send raw IDs',
      }, 400, cors);
    }
    incoming.push(s);
  }
  const mode = String(b.mode || 'replace').trim().toLowerCase();
  if (mode !== 'replace' && mode !== 'merge') {
    return json({ error: 'Invalid mode (expected replace or merge)' }, 400, cors);
  }
  const merged = new Set(incoming);
  if (mode === 'merge') {
    const existing = await loadBlockedHashes(env, 2);
    if (existing) {
      for (const h of existing) merged.add(h);
    }
  }
  const sorted = Array.from(merged).sort();
  const updatedAt = new Date().toISOString();
  const listSha = await sha256Hex(sorted.join('\n'));
  const payload = { study: 2, updated_at: updatedAt, count: sorted.length, list_sha256: listSha, hashes: sorted };
  await env.APPEAL_LOGS.put('elig:blocked:study2', JSON.stringify(payload));
  return json({ ok: true, study: 2, mode, count: sorted.length, updated_at: updatedAt, list_sha256: listSha }, 200, cors);
}

// ---- Public /config and administrator /admin/config

async function handlePublicConfig(url, env, cors) {
  const study = parseStudy(url.searchParams.get('study') || '1');
  if (!study) return json({ error: 'Invalid study (expected 1 or 2)' }, 400, cors);
  const a = await currentConditions(env, study);
  if (a.problems.length) return json({ ok: false, study, problems: a.problems }, 500, cors);
  const slots = [];
  for (let i = 0; i < a.slots.length; i++) {
    const v = a.slots[i];
    slots.push({
      slot: i + 1,
      has_chat: v !== 'nochat',
      needs_correction_chat: v !== 'offtopic' && v !== 'nochat',
      version_code: await versionCode(env, study, v),
    });
  }
  return json({ ok: true, study, n_slots: a.n_slots, source: a.source, slots }, 200, cors);
}

async function handleAdminConfigGet(request, env, cors) {
  const unauth = requireAdmin(request, env, cors);
  if (unauth) return unauth;
  const s1 = await currentConditions(env, 1);
  const s2 = await currentConditions(env, 2);
  const pauseState = await getPauseState(env);
  const codes = {};
  for (const study of [1, 2]) {
    codes[study] = {};
    for (const v of STUDY_CONFIG[study].allowed.concat(['correct'])) {
      codes[study][v] = await versionCode(env, study, v);
    }
  }
  return json({
    ok: !s1.problems.length && !s2.problems.length,
    paused: pauseState.paused,
    pause_source: pauseState.source,
    study1: s1,
    study2: s2,
    version_codes: codes,
  }, 200, cors);
}

async function handleAdminConfigPost(request, env, cors) {
  const unauth = requireAdmin(request, env, cors);
  if (unauth) return unauth;
  if (!env.APPEAL_LOGS) return json({ error: 'KV not configured' }, 501, cors);
  let b;
  try { b = await request.json(); } catch { return json({ error: 'Invalid JSON body' }, 400, cors); }
  const study = parseStudy(b.study);
  if (!study) return json({ error: 'Missing or invalid study (expected 1 or 2)' }, 400, cors);
  if (b.reset) {
    await env.APPEAL_LOGS.delete('cfg:condition_slots:' + study);
    const a = await currentConditions(env, study);
    return json({ ok: !a.problems.length, ...a }, 200, cors);
  }
  const p = parseConditionSlots(study, b.condition_slots, expectedSlotCount(env, study));
  if (p.problems.length) return json({ error: 'refused', problems: p.problems }, 400, cors);
  await env.APPEAL_LOGS.put('cfg:condition_slots:' + study, String(b.condition_slots));
  await env.APPEAL_LOGS.put('cfg:history:' + study + ':' + new Date().toISOString(), String(b.condition_slots));
  const a = await currentConditions(env, study);
  return json({ ok: !a.problems.length, ...a }, 200, cors);
}

// ---- Static files for /chat

async function serveChatAsset(request, env) {
  if (!env.ASSETS) {
    return new Response('Chat static assets not built (run npm run build in human/appeal/chat-app)', {
      status: 503,
      headers: { 'Content-Type': 'text/plain; charset=utf-8' },
    });
  }
  const url = new URL(request.url);
  if (url.pathname === '/chat' || url.pathname === '/chat/') {
    const assetUrl = new URL('/index.html', url.origin);
    const resp = await env.ASSETS.fetch(new Request(assetUrl.toString(), { method: 'GET' }));
    const headers = new Headers(resp.headers);
    headers.set('Cache-Control', 'no-cache');
    headers.delete('X-Frame-Options');
    return new Response(resp.body, { status: resp.status, headers });
  }
  return env.ASSETS.fetch(request);
}

// ---- Request router

export default {
  async fetch(request, env, ctx) {
    const cors = corsHeaders(request);
    const url = new URL(request.url);
    const path = url.pathname;

    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });

    // Serve the files of the chat window at /chat and /assets/, and the consent forms with the IRB's approval stamp at
    // /consent/.
    if ((request.method === 'GET' || request.method === 'HEAD') && (path === '/chat' || path === '/chat/' || path.startsWith('/assets/') || path.startsWith('/consent/') || path === '/favicon.ico')) {
      return serveChatAsset(request, env);
    }

    if (path === '/health' && request.method === 'GET') {
      // /health reads the spend guard, so it counts against the same per-address limit as the chat.
      const hip = request.headers.get('CF-Connecting-IP') || 'unknown';
      const hlimit = env.RATE_LIMIT_PER_MINUTE ? parseInt(env.RATE_LIMIT_PER_MINUTE, 10) : 60;
      if (!checkRateLimit(hip, hlimit)) {
        return json({ error: 'Rate limit exceeded. Try again in a minute.' }, 429, cors);
      }
      const routes = {};
      for (const n of ['base', 'finetuned', 'screen', 'classifier']) {
        const r = route(env, n);
        routes[n] = {
          configured: r.ok,
          blocked_host: !!r.blockedHost,
          error: r.blockedHost ? r.error : null,
          model: r.model || null,
          host: hostOf(r.url),
          fell_back: r.fellBack,
          model_hash: r.hash || null,
          instruction_role: r.ok ? instructionRoleFor(env, r.model) : null,
          reasoning_effort: r.ok ? reasoningEffortFor(env, r.model) : null,
        };
      }
      const promptHashes = {
        product_line: await sha256Hex(PRODUCT_LINE_CHAT),
        released: await sha256Hex(withProductLine('')),
        neutral: await sha256Hex(withProductLine(NEUTRAL_SYSTEM_PROMPT)),
        mandate: await sha256Hex(withProductLine(MANDATE_SYSTEM_PROMPT)),
        offtopic_medical: await sha256Hex(withProductLine(OFFTOPIC_PROMPTS.medical)),
        offtopic_firefighters: await sha256Hex(withProductLine(OFFTOPIC_PROMPTS.firefighters)),
        correct_template: await sha256Hex(withProductLine(CORRECTING_TEMPLATE)),
        screen_classify: await sha256Hex(SCREEN_CLASSIFIER_PROMPT),
        screen_restate: await sha256Hex(SCREEN_RESTATEMENT_PROMPT),
      };
      // The prompts that the instructed conditions of each study get, with any setting that could not be read.
      const conditionInstructionByStudy = {};
      for (const st of [1, 2]) {
        const { problems } = conditionInstruction(env, st);
        // The system prompts of each study's requests (studySystemPrompt), before any study 2 statement line.
        const spR = studySystemPrompt(env, st, 'released', null, null);
        const spN = studySystemPrompt(env, st, 'neutral', null, null);
        const spM = studySystemPrompt(env, st, 'mandate', null, null);
        conditionInstructionByStudy['study' + st] = {
          prompt_set: usesPromptSet1124(env, st) ? PROMPT_SET_1124_NAME : 'configured',
          released_sha256: await sha256Hex(spR.prompt),
          neutral: studyConditionLabel(env, st, 'neutral'),
          neutral_sha256: await sha256Hex(spN.prompt),
          neutral_turn_reminder_sha256: spN.reminder ? await sha256Hex(spN.reminder) : null,
          mandate: studyConditionLabel(env, st, 'mandate'),
          mandate_sha256: await sha256Hex(spM.prompt),
          problems,
        };
      }
      const pauseState = await getPauseState(env);
      return json({
        ok: true,
        service: SERVICE,
        version: VERSION_TAG,
        safety_rules_version: SAFETY_RULES_VERSION,
        paused: pauseState.paused,
        pause_source: pauseState.source,
        allow_alt_hosts: allowAltHosts(env),
        allowed_hosts: ALLOWED_HOSTS,
        reply_classifier_enabled: parseBoolFlag(env.REPLY_CLASSIFIER_ENABLED) === true,
        routes,
        prompt_hashes: promptHashes,
        condition_instruction: conditionInstructionByStudy,
        temperature: parseTemperature(env),
        max_tokens: parseMaxTokens(env),
        hasKV: !!env.APPEAL_LOGS,
        hasAssets: !!env.ASSETS,
        hasAdminToken: !!env.EXPORT_ADMIN_TOKEN,
        // Only a request with the administrator token gets the spend figures; anyone else sees whether the guard is up
        // and whether a cap is reached.
        spend: await (async () => {
          const sp = await spendState(env);
          if (!requireAdmin(request, env, cors)) return sp;
          return { guard_ok: sp.guard_ok, over: sp.over ?? null };
        })(),
        endpoints: ENDPOINTS,
      }, 200, cors);
    }

    // The Study 2a entry check comes before the rate limit and the spend guard, and answers eligible on any error.
    if (path === '/api/eligible' && request.method === 'POST') return handleEligible(request, env, cors);

    // Every POST and every GET under /api/ counts against the address's limit, except GET /api/counterpart: the survey
    // polls it every 1.5 seconds, so it counts only in the two branches that start a model call (handleCounterpartGet,
    // cpModelStartAllowed).
    if (request.method === 'POST'
        || (request.method === 'GET' && path.startsWith('/api/') && path !== '/api/counterpart')) {
      const ip = request.headers.get('CF-Connecting-IP') || 'unknown';
      const limit = env.RATE_LIMIT_PER_MINUTE ? parseInt(env.RATE_LIMIT_PER_MINUTE, 10) : 60;
      if (!checkRateLimit(ip, limit)) {
        return json({ error: 'Rate limit exceeded. Try again in a minute.' }, 429, cors);
      }
    }

    if (path === '/config' && request.method === 'GET') return handlePublicConfig(url, env, cors);
    if (path === '/admin/config' && request.method === 'GET') return handleAdminConfigGet(request, env, cors);
    if (path === '/admin/config' && request.method === 'POST') return handleAdminConfigPost(request, env, cors);
    if (path === '/admin/pause' && request.method === 'POST') return handleAdminPause(request, env, cors);
    if (path === '/admin/flags' && request.method === 'GET') return handleAdminFlags(url, request, env, cors);
    if (path === '/admin/eligible' && request.method === 'GET') return handleAdminEligibleGet(request, env, cors);
    if (path === '/admin/eligible' && request.method === 'POST') return handleAdminEligiblePost(request, env, cors);
    if (path === '/api/session' && request.method === 'POST') return handleSession(request, env, ctx, cors);
    if (path === '/api/chat' && request.method === 'POST') return handleChat(request, env, ctx, cors);
    if (path === '/api/screen' && request.method === 'POST') return handleScreen(request, env, cors);
    if (path === '/api/counterpart' && request.method === 'POST') return handleCounterpartPost(request, env, ctx, cors);
    if (path === '/api/counterpart' && request.method === 'GET') {
      return handleCounterpartGet(url, env, cors, request.headers.get('CF-Connecting-IP') || 'unknown');
    }

    if (path.startsWith('/logs/') && request.method === 'GET') {
      const unauth = requireAdmin(request, env, cors);
      if (unauth) return unauth;
      if (!env.APPEAL_LOGS) return json({ error: 'KV not configured' }, 501, cors);
      const sessionId = decodeURIComponent(path.slice('/logs/'.length));
      const logs = await listLogs(env, 'log:' + sessionId + ':');
      return json({ session_id: sessionId, count: logs.length, logs }, 200, cors);
    }
    if (path === '/sessions' && request.method === 'GET') return handleSessions(request, env, cors);
    if (path === '/export' && request.method === 'GET') return handleExport(url, request, env, cors, null);
    if (path.startsWith('/export/') && request.method === 'GET') {
      return handleExport(url, request, env, cors, decodeURIComponent(path.slice('/export/'.length)));
    }

    return json({ error: 'Not found', available: ENDPOINTS }, 404, cors);
  },
};
