#!/usr/bin/env node
/* ============================================================
   端到端回归验证：不经浏览器，直接跑「拆分→AI判定→本地裁决」全链路。
   输出 results.json 供 tools/生成结果Excel.py 出表。

   用法：
     node tools/回归验证.js [源文件.xlsx行JSON]
   前置：
     python3 tools/xlsx转json.py <xlsx> > /tmp/rows.json
   ============================================================ */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const rowsFile = process.argv[2] || '/tmp/rows.json';
const outFile = process.argv[3] || '/tmp/results.json';

/* ---------- 1. 载入判定逻辑（与 index.html 同一份代码） ---------- */
function extractFromHtml() {
  const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');
  const m = html.match(/<script>([\s\S]*?)<\/script>/);
  if (!m) throw new Error('未找到主脚本');
  return m[1];
}
const mainJs = extractFromHtml();
const hwSpecs = fs.readFileSync(path.join(ROOT, 'data/hw-specs.js'), 'utf8');
const hwMatcher = fs.readFileSync(path.join(ROOT, 'data/hw-matcher.js'), 'utf8');

// 只取需要的纯函数，避免执行 DOM 相关代码
const NEEDED = [
  'normText', 'splitItems', 'nums', 'numWithUnit', 'itemSame', 'scoreOverlap',
  'isGroupHeading', 'isBareValue', 'getFieldAlias', 'fieldNameOf', 'valueForField',
  'getUnitTable', 'unitFactor', 'parseNumUnit', 'valueWithUnitForField',
  'numericVerdict', 'dirNote', 'hasAnyCounterpart', 'buildItemStates', 'textRescue',
  'uniqueCapacityValues', 'countWords', 'matchedCapacityRecheck', 'safeThresholdPair',
  'itemSeqLabel', 'itemBody', 'detailLine', 'statLine', 'formatResult', 'isNeg'
];
function pickFunctions(src, names) {
  const out = [];
  for (const name of names) {
    const re = new RegExp('function ' + name + '\\(');
    const m = re.exec(src);
    if (!m) { console.warn('⚠ 未找到函数', name); continue; }
    let i = src.indexOf('{', m.index);
    let depth = 0, j = i;
    while (j < src.length) {
      if (src[j] === '{') depth++;
      else if (src[j] === '}') { depth--; if (depth === 0) { j++; break; } }
      j++;
    }
    out.push(src.slice(m.index, j));
  }
  return out;
}

const sandbox = { console, JSON, Math, Date, String, Number, Array, Object, RegExp, isNaN, parseFloat, parseInt, Set, Map };
vm.createContext(sandbox);
vm.runInContext(hwSpecs, sandbox);
vm.runInContext(hwMatcher, sandbox);
vm.runInContext('var localStorage={getItem:function(){return null},setItem:function(){}};', sandbox);
vm.runInContext(pickFunctions(mainJs, NEEDED).join('\n'), sandbox);
vm.runInContext('loadHwSpecs();', sandbox);

// 抽 SYSTEM_PROMPT
const promptM = mainJs.match(/const SYSTEM_PROMPT=`([\s\S]*?)`;/);
const SYSTEM_PROMPT = promptM ? promptM[1] : '';
if (!SYSTEM_PROMPT) throw new Error('未找到 SYSTEM_PROMPT');
// 抽核验专家提示词（v2.5 异构盲核）
const verifyPromptM = mainJs.match(/const VERIFY_PROMPT=`([\s\S]*?)`;/);
const VERIFY_PROMPT = verifyPromptM ? verifyPromptM[1] : '';
if (!VERIFY_PROMPT) throw new Error('未找到 VERIFY_PROMPT');

/* ---------- 2. 读配置（与 server.py 同一套规则） ---------- */
function readEnv() {
  const txt = fs.readFileSync(path.join(ROOT, '.env'), 'utf8');
  const out = {};
  for (const line of txt.split('\n')) {
    const l = line.trim();
    if (!l || l.startsWith('#') || !l.includes('=')) continue;
    const i = l.indexOf('=');
    out[l.slice(0, i).trim()] = l.slice(i + 1).trim().replace(/^["']|["']$/g, '');
  }
  return out;
}
const ENV = readEnv();
const cfg = (...keys) => {
  for (const k of keys) { const v = process.env[k] || ENV[k]; if (v) return v.trim(); }
  return '';
};
const KEY = cfg('LLM_API_KEY', 'DEEPSEEK_API_KEY', 'ZHIPU_API_KEY');
const MODEL_NAME = cfg('LLM_MODEL', 'DEEPSEEK_MODEL', 'ZHIPU_MODEL') || 'glm-4-flash';
// 核验专家用独立模型（异构盲核），未配置则回退到初判模型
const VERIFY_MODEL = cfg('LLM_VERIFY_MODEL') || MODEL_NAME;
const THINKING = cfg('LLM_THINKING');
const BASE = cfg('LLM_BASE_URL');
// 多 provider：与 server.py 同一套规则。池条目 `tag:model` 走附加 provider。
// 启用的 tag 由 LLM_EXTRA_TAGS 列出（v3.2.0 起，勿再硬编码 tag 清单）。
const EXTRA = {};
for (const tag of String(cfg('LLM_EXTRA_TAGS') || 'BAILIAN,BAILIAN_KIMI').split(',').map(s => s.trim()).filter(Boolean)) {
  const U = tag.toUpperCase();
  let k = cfg(`LLM_${U}_API_KEY`);
  let u = cfg(`LLM_${U}_BASE_URL`);
  if (!k && U === 'BAILIAN_KIMI') { k = cfg('LLM_BAILIAN_API_KEY'); u = cfg('LLM_BAILIAN_BASE_URL'); }
  if (k && u) {
    if (!u.replace(/\/$/, '').endsWith('/chat/completions')) u = u.replace(/\/$/, '') + '/chat/completions';
    EXTRA[tag.toLowerCase()] = { key: k, url: u, thinking: cfg(`LLM_${U}_THINKING`) };
  }
}
function resolve(model) {
  let tag = '', real = model;
  if (model.includes(':')) {
    // 注意：JS 的 split(':', 2) 是"取前 2 段"，会把 tfds:cn:deepseek-v4-flash 截成
    // ['tfds','cn']，模型名直接丢掉 → 上游报 Model "cn" not supported。
    // 必须按第一个冒号切（等价于 Python 的 split(":", 1)）。
    const i = model.indexOf(':');
    tag = model.slice(0, i).toLowerCase();
    real = model.slice(i + 1);
  }
  if (tag && EXTRA[tag]) return { real, tag, ...EXTRA[tag] };
  return { real, tag, key: KEY, url: API, thinking: THINKING };
}
// 自动路由：与 server.py 共用同一份拉黑名单，429 自动切下一个模型
const DEAD_FILE = path.join(ROOT, 'model_deadlist.json');
const loadDead = () => { try { return JSON.parse(fs.readFileSync(DEAD_FILE, 'utf8')); } catch (e) { return {}; } };
const markDead = (m, reason) => {
  const d = loadDead();
  d[m] = { ts: new Date().toISOString(), reason: String(reason).slice(0, 160) };
  fs.writeFileSync(DEAD_FILE, JSON.stringify(d, null, 2));
};
const splitPool = (raw, fallback) => {
  const a = String(raw || '').split(',').map(s => s.trim()).filter(Boolean);
  return a.length ? a : [fallback];
};
const MODELS_RAW = splitPool(cfg('LLM_MODEL_POOL'), MODEL_NAME);
const VERIFY_MODELS = splitPool(cfg('LLM_VERIFY_POOL'), VERIFY_MODEL);

// v3.3.0：池策略（对齐 server.py）——fast=火山优先/tf 兜底（默认），free=tf 优先/火山兜底
// v3.3.5：sn（商汤内部通道）与火山同属主档，按 .env 原顺序保序排前（对齐 server.py 同名改动）
function applyPoolStrategy(pool) {
  const strat = String(cfg('LLM_POOL_STRATEGY') || 'fast').trim().toLowerCase();
  if (strat === 'free') return pool;
  const isMain = m => !m.includes(':') || m.toLowerCase().startsWith('sn:');
  const main = pool.filter(isMain);
  const other = pool.filter(m => !isMain(m));
  return (main.length && other.length) ? main.concat(other) : pool;
}
const MODELS = applyPoolStrategy(MODELS_RAW);

// v3.2.9：provider 并发闸（对齐 server.py）
// TokenFuture 账号级上限约 3 路，超出的请求在上游挂 30s 才回 429 —— 那是纯浪费。
// 本地按 provider 限在途数，抢不到槽位直接换下一个模型，绝不白等那 30 秒。
const PROVIDER_LIMIT = { '': 6 };   // 主 provider（火山）6 路
const PROVIDER_INFLIGHT = { '': 0 };
function providerLimit(tag) {
  if (PROVIDER_LIMIT[tag] === undefined) {
    const key = `LLM_${tag.toUpperCase()}_MAX_CONCURRENCY`;
    const def = 2;   // 附加 provider 保守取 2，实测上游约 3 路
    PROVIDER_LIMIT[tag] = parseInt(cfg(key) || String(def), 10) || def;
  }
  return PROVIDER_LIMIT[tag];
}
// v3.2.9/v3.3.0：provider 并发闸（对齐 server.py 的有界排队）
// 抢不到槽位时在【本地】等待，最多等 LLM_<TAG>_QUEUE_WAIT 秒（默认 8），
// 等不到才跳过换下一个模型 —— 绝不能一撞满就立刻失败（单通道池会把所有分片全丢掉）。
const PROVIDER_QUEUE_WAIT = {};
function providerWait(tag) {
  if (PROVIDER_QUEUE_WAIT[tag] === undefined) {
    const key = `LLM_${tag.toUpperCase()}_QUEUE_WAIT`;
    PROVIDER_QUEUE_WAIT[tag] = parseFloat(cfg(key) || (tag ? '8' : '0')) || 0;
  }
  return PROVIDER_QUEUE_WAIT[tag];
}
async function providerAcquire(tag) {
  const deadline = Date.now() + providerWait(tag) * 1000;
  while (PROVIDER_INFLIGHT[tag] >= providerLimit(tag)) {
    if (Date.now() >= deadline) return false;
    await new Promise(r => setTimeout(r, 60));
  }
  PROVIDER_INFLIGHT[tag]++;
  return true;
}
function providerRelease(tag) { PROVIDER_INFLIGHT[tag] = Math.max(0, PROVIDER_INFLIGHT[tag] - 1); }
const DEFAULT_URLS = {
  deepseek: 'https://api.deepseek.com/v1/chat/completions',
  zhipu: 'https://open.bigmodel.cn/api/paas/v4/chat/completions',
};
let API = BASE || (MODEL_NAME.startsWith('deepseek') ? DEFAULT_URLS.deepseek : DEFAULT_URLS.zhipu);
if (!API.replace(/\/$/, '').endsWith('/chat/completions')) API = API.replace(/\/$/, '') + '/chat/completions';
if (!KEY) throw new Error('.env 里没有 LLM_API_KEY / ZHIPU_API_KEY');
console.log(`初判池：${MODELS.join(' → ')}`);
console.log(`核验池：${VERIFY_MODELS.join(' → ')} | thinking=${THINKING || '-'} | ${API}`);

// 按池顺序调用；429 自动拉黑并切下一个（与 server.py 行为一致）
// v3.2.9：上游账号级并发限流（TokenFuture 实测约 3 路，超出后在上游挂 30s 才回 429）
//   → 一旦撞到 concurrency_limit，本轮【跳过该 provider 的剩余全部模型】，
//     直接落到后面的国内模型，避免每个 tf 模型各白等 30s（最坏 90s）。
async function callWithFallback(pool, body) {
  // v3.5.0：VIA_PROXY=1 时整条链路改走本地/线上代理（server.py），
  // 这样回归测的就是「线上真实的那套路由 + 节流 + 重试」，而不是脚本自己那套简化版。
  // 用法：VIA_PROXY=http://127.0.0.1:8765 node tools/回归验证.js rows.json out.json
  const PROXY = process.env.VIA_PROXY || '';
  if (PROXY) {
    // 线上代理需要访问口令（客户地址里的 ?t=xxx），用 VIA_TOKEN 传
    const hdr = { 'Content-Type': 'application/json' };
    if (process.env.VIA_TOKEN) hdr['X-Access-Token'] = process.env.VIA_TOKEN;
    const resp = await fetch(PROXY.replace(/\/$/, '') + '/api/grade', {
      method: 'POST',
      headers: hdr,
      body: JSON.stringify({
        poolMode: process.env.POOL_MODE || 'cn',
        repair: process.env.REPAIR === '1' ? 1 : 0,
        deep: process.env.DEEP === '1' ? 1 : 0,
        messages: body.messages,
      }),
      signal: AbortSignal.timeout(300000)
    });
    if (!resp.ok) throw new Error('proxy HTTP ' + resp.status + ' ' + (await resp.text()).slice(0, 200));
    const data = await resp.json();
    const u = data.usage || {};
    if (process.env.TRACE_USAGE === '1') {
      console.log(`\n  [usage] prompt=${u.prompt_tokens} cached=${u.prompt_tokens_details && u.prompt_tokens_details.cached_tokens} completion=${u.completion_tokens}`);
    }
    const c = data.choices && data.choices[0] && data.choices[0].message && data.choices[0].message.content;
    if (!c || !String(c).trim()) throw new Error('EMPTY_CONTENT via proxy');
    return c;
  }
  let dead = loadDead();
  let candidates = pool.filter(m => !dead[m]);
  if (!candidates.length) { fs.writeFileSync(DEAD_FILE, '{}'); candidates = [...pool]; }
  let last = null;
  const skipProvider = new Set();   // 本轮已被上游判定限流的 provider
  for (const entry of candidates) {
    const { real, key, url, thinking, tag } = resolve(entry);
    if (skipProvider.has(tag)) continue;
    // provider 并发闸：抢不到槽位立刻换下一个模型，不在上游白等 30s
    if (!(await providerAcquire(tag))) {
      console.log(`\n  ⚠ ${entry} provider[${tag || 'main'}] 并发已满(${providerLimit(tag)}路)，立即跳过`);
      last = new Error(`provider ${tag} concurrency full`);
      continue;
    }
    const msg = { ...body, model: real };
    if (thinking === 'enabled' || thinking === 'disabled') msg.thinking = { type: thinking };
    else if (thinking === 'kimi') { msg.temperature = 0.6; msg.thinking = { type: 'disabled' }; }
    else if (thinking === 'qwen-no-think') msg.enable_thinking = false;
    // v3.3.0：prompt 合并适配（TokenFuture 的 cn: 通道丢弃 system，必须并进 user）
    if (tag && String(cfg(`LLM_${tag.toUpperCase()}_PROMPT_STYLE`) || '').toLowerCase() === 'merged') {
      const sysParts = (msg.messages || []).filter(m => m.role === 'system').map(m => String(m.content || ''));
      if (sysParts.length) {
        const rest = (msg.messages || []).filter(m => m.role !== 'system').map(m => ({ ...m }));
        const prefix = sysParts.join('\n\n').trim();
        const ui = rest.findIndex(m => m.role === 'user');
        if (ui >= 0) rest[ui].content = `${prefix}\n\n----\n${rest[ui].content || ''}`;
        else rest.unshift({ role: 'user', content: prefix });
        msg.messages = rest;
      }
    }
    try {
      try {
        const resp = await fetch(url, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + key },
          body: JSON.stringify(msg),
          signal: AbortSignal.timeout(120000)
        });
        if (!resp.ok) {
          const detail = (await resp.text()).slice(0, 300);
          const low = detail.toLowerCase();
          // 商汤把速率限流的 type 写成 quota_exceeded_error（body 含 "quota"），
          // 若先判额度会把 rps exhausted 误判成"额度耗尽"直接拉黑。先识别桶。
          const isRate = resp.status === 429 && (
            /rps exhausted|rpm exhausted|rate_limit|rate limit|too many requests|tpm|429001|限流/i.test(low));
          const quotaGone = !isRate && /quota|insufficient|balance|exhausted|expired|out of credit|no credit|额度|余额|欠费|用尽|已用完|setlimitexceeded|set usage limit|has been paused/i.test(low);
          if (resp.status === 429 && !quotaGone) {
            // 纯并发限流：本轮跳过，不拉黑（对齐 server.py v3.2.3）
            if (/concurrency_limit|concurrency limit/i.test(low)) {
              // 上游账号级并发限流：跳过该 provider 余下全部模型，直接落到下一个 provider
              skipProvider.add(tag);
              console.log(`\n  ⚠ ${entry} 上游并发限流(${tag || 'main'})，跳过该 provider 余下模型`);
            } else {
              console.log(`\n  ⚠ ${entry} 瞬时 429 限流，本轮跳过（不拉黑）`);
            }
            last = new Error(`HTTP 429 ${detail}`);
            continue;
          }
          if (resp.status === 429 || (resp.status === 403 && quotaGone)) {
            markDead(entry, `HTTP ${resp.status}: ${detail}`);
            console.log(`\n  ⚠ ${entry} 额度耗尽，自动切换下一个`);
            last = new Error(`HTTP ${resp.status} ${detail}`);
            continue;
          }
          if (resp.status === 404 || resp.status === 401) {
            // 模型不存在/鉴权失败：拉黑后切下一个（对齐 server.py v3.2.3）
            markDead(entry, `HTTP ${resp.status}: ${detail}`);
            console.log(`\n  ⚠ ${entry} 不可用（HTTP ${resp.status}），自动切换下一个`);
            last = new Error(`HTTP ${resp.status} ${detail}`);
            continue;
          }
          throw new Error('HTTP ' + resp.status + ' ' + detail);
        }
        const data = await resp.json();
        const content = data.choices[0].message.content;
        if (!content || !String(content).trim()) throw new Error(`EMPTY_CONTENT ${entry} reasoning可能吃光max_tokens`);
        return content;
      } catch (e) { last = e; if (String(e.message).startsWith('HTTP ')) throw e; }
    } finally {
      providerRelease(tag);
    }
  }
  throw last || new Error('模型池全部不可用');
}

/* ---------- 3. 调模型（与前端 aiGradeBatch 等价） ---------- */
async function grade(rows) {
  const payload = {
    rows: rows.map(r => {
      const all = sandbox.splitItems(r.a);
      // 关键：分片时只发本片条目（之前漏了这步，一直发全部，导致结果错位/丢条目）
      const use = (r.onlyItems && r.onlyItems.length)
        ? all.filter((_, i) => r.onlyItems.includes(i))
        : all;
      const aForThis = (r.onlyItems && r.onlyItems.length)
        ? use.map(it => `${it.seqRaw || ''}${it.text}`).join('\n')
        : r.a;
      return {
        row: r.row,
        招标条目: use.map((it, k) => ({ n: k + 1, seq: it.seqRaw, text: it.text })),
        // v3.5.0：不再重复发整段 A 列原文（= 招标条目 的拼接），与 index.html 保持一致
        投标响应: r.b,
        本片条目数: use.length,
        本行总条目数: all.length
      };
    })
  };
  const body = {
    temperature: 0.1,
    max_tokens: parseInt(cfg('LLM_MAX_TOKENS') || '8192', 10),
    response_format: { type: 'json_object' },
    messages: [
      { role: 'system', content: SYSTEM_PROMPT },
      { role: 'user', content: JSON.stringify(payload) }
    ]
  };
  const content = await callWithFallback(MODELS, body);
  const clean = content.replace(/```json/g, '').replace(/```/g, '').trim();
  return JSON.parse(clean).results || [];
}

/* ---------- 3.5 核验专家：异构复核（带初判理由，标注仅供参考） ---------- */
async function verify(rows) {
  const payload = {
    rows: rows.map(r => {
      const all = sandbox.splitItems(r.a);
      const use = (r.onlyItems && r.onlyItems.length)
        ? all.filter((_, i) => r.onlyItems.includes(i))
        : all;
      return {
        row: r.row,
        待核条目: use.map((it, k) => ({
          n: k + 1,
          招标原文: it.text,
          初判状态: (r.statuses && r.statuses[k]) || '',
          初判理由: (r.notes && r.notes[k]) || ''
        })),
        投标响应: r.b
      };
    })
  };
  const body = {
    temperature: 0.1,
    max_tokens: parseInt(cfg('LLM_MAX_TOKENS') || '8192', 10),
    response_format: { type: 'json_object' },
    messages: [
      { role: 'system', content: VERIFY_PROMPT },
      { role: 'user', content: JSON.stringify(payload) }
    ]
  };
  // VIA_PROXY 时核验也走代理（role=verify），保证测的是线上同一条链路
  const PROXY = process.env.VIA_PROXY || '';
  if (PROXY) {
    // 线上代理需要访问口令（客户地址里的 ?t=xxx），用 VIA_TOKEN 传
    const hdr = { 'Content-Type': 'application/json' };
    if (process.env.VIA_TOKEN) hdr['X-Access-Token'] = process.env.VIA_TOKEN;
    const resp = await fetch(PROXY.replace(/\/$/, '') + '/api/grade', {
      method: 'POST',
      headers: hdr,
      body: JSON.stringify({ role: 'verify', repair: 1, messages: body.messages }),
      signal: AbortSignal.timeout(300000)
    });
    if (!resp.ok) throw new Error('proxy verify HTTP ' + resp.status);
    const data = await resp.json();
    const c = data.choices && data.choices[0] && data.choices[0].message && data.choices[0].message.content;
    if (!c) throw new Error('EMPTY_CONTENT verify via proxy');
    return JSON.parse(String(c).replace(/```json/g, '').replace(/```/g, '').trim()).results || [];
  }
  const content = await callWithFallback(VERIFY_MODELS, body);
  const clean = content.replace(/```json/g, '').replace(/```/g, '').trim();
  return JSON.parse(clean).results || [];
}

/* ---------- 4. 主流程：本地预判 + 并发 ---------- */
(async () => {
  const rows = JSON.parse(fs.readFileSync(rowsFile, 'utf8'));
  const CONC = parseInt(process.env.CONC || '3', 10);
  const SHARD = parseInt(process.env.SHARD || '8', 10);
  console.log(`共 ${rows.length} 行待核验，并发 ${CONC}`);

  const t0 = Date.now();

  // 阶段一：本地预判
  const pre = rows.map(p => ({ p, items: sandbox.buildItemStates(p, { items: [] }) }));
  const localDecided = pre.reduce((s, r) => s + r.items.filter(i => i.status !== 'pending').length, 0);
  const totalItems = pre.reduce((s, r) => s + r.items.length, 0);
  console.log(`本地预判：${localDecided}/${totalItems} 条可直接判定（${Math.round(localDecided / totalItems * 100)}%）`);

  // 收集 pending，先按行聚合
  // 默认 auto：与 index.html 一致，把行合并到「请求数 ≈ 并发数」，一波跑完
  const ROWBATCH = process.env.ROWBATCH === '1' ? 0
    : (process.env.ROWBATCH ? Math.max(1, parseInt(process.env.ROWBATCH, 10)) : 0);
  const perRow = [];
  let pendingCount = 0;
  for (const { p, items } of pre) {
    const idxs = [];
    items.forEach((it, i) => { if (it.status === 'pending') idxs.push(i); });
    if (!idxs.length) continue;
    pendingCount += idxs.length;
    perRow.push({ p, idxs });
  }
  // 组装请求：ROWBATCH>1 = 多行合并成一个请求（少请求数=少撞限流）；否则按行内分片
  const jobs = [];
  const perReq = ROWBATCH > 0 ? ROWBATCH : Math.max(1, Math.ceil(perRow.length / Math.max(1, CONC)));
  if (ROWBATCH !== 1) {
    // 与前端一致：按行合并 + 单请求正文字数上限
    let cur = [], curChars = 0;
    for (const r of perRow) {
      const len = ((r.p.a || '').length) + ((r.p.b || '').length);
      if (cur.length && (cur.length >= perReq || curChars + len > 6000)) { jobs.push(cur); cur = []; curChars = 0; }
      cur.push(r); curChars += len;
    }
    if (cur.length) jobs.push(cur);
  } else {
    for (const { p, idxs } of perRow) {
      for (let s = 0; s < idxs.length; s += SHARD) jobs.push([{ p, idxs: idxs.slice(s, s + SHARD) }]);
    }
  }
  const shardCount = jobs.reduce((s, j) => s + j.length, 0);
  console.log(`需 AI：${pendingCount} 条（${perRow.length} 行）→ ${jobs.length} 个请求 / ${shardCount} 片`);

  // 阶段二：并发发送
  const gradedMap = new Map();
  let finished = 0;
  async function worker() {
    while (cursor < jobs.length) {
      const idx = cursor++;
      const job = jobs[idx];
      const idxOf = new Map(job.map(r => [r.p.row, r.idxs]));
      try {
        const arr = await grade(job.map(r => ({ ...r.p, onlyItems: r.idxs })));
        for (const r of arr) {
          if (!r) continue;
          const rowNo = Number(r.row);
          if (!gradedMap.has(rowNo)) gradedMap.set(rowNo, { row: rowNo, items: [] });
          const list = Array.isArray(r.items) ? r.items : [];
          const idxs = idxOf.get(rowNo) || [];
          list.forEach((item, k) => {
            if (idxs.length) {
              // 优先用模型自己报的 n（片内序号），否则用下标
              const no = Number(item.n);
              const g = (Number.isFinite(no) && no >= 1 && no <= idxs.length) ? idxs[no - 1] : idxs[k];
              item.n = (g != null ? g : idxs[0] + k) + 1;
            }
            gradedMap.get(rowNo).items.push(item);
          });
        }
      } catch (e) { console.log(`\n  ⚠ 片 ${idx} 失败：${e.message}`); }
      finished++;
      process.stdout.write(`\r  AI 判定 ${finished}/${jobs.length} 片…`);
    }
  }
  let cursor = 0;
  await Promise.all(Array.from({ length: Math.min(CONC, jobs.length || 1) }, worker));
  if (jobs.length) process.stdout.write('\n');
  const tGrade = Date.now();
  console.log(`判定阶段耗时 ${((tGrade - t0) / 1000).toFixed(1)}s`);

  // 阶段三：装配
  const assembled = pre.map(({ p }) => {
    const g = gradedMap.get(p.row) || { items: [] };
    return { p, items: sandbox.buildItemStates(p, g) };
  });

  // 阶段四：补漏（模型偶发漏返回，单条重试）
  // 按行聚合补漏（单条缺上下文，模型易宽松判匹配）
  const missingByRow = new Map();
  assembled.forEach(({ p, items }) => {
    const idxs = [];
    items.forEach((it, idx) => { if (it.status === 'pending') idxs.push(idx); });
    if (idxs.length) missingByRow.set(p.row, { p, idxs });
  });
  const missing = [...missingByRow.values()];
  if (missing.length) {
    const mTotal = missing.reduce((s, m) => s + m.idxs.length, 0);
    console.log(`补漏：${mTotal} 条（${missing.length} 行）按行重试`);
    let mCursor = 0, mDone = 0;
    async function mWorker() {
      while (mCursor < missing.length) {
        const m = missing[mCursor++];
        try {
          const arr = await grade([{ ...m.p, onlyItems: m.idxs }]);
          for (const r of arr) {
            const rowNo = Number(r.row);
            if (!gradedMap.has(rowNo)) gradedMap.set(rowNo, { row: rowNo, items: [] });
            const list = Array.isArray(r.items) ? r.items : [];
            list.forEach((item, k) => {
              const g = m.idxs[k];
              item.n = (g != null ? g : m.idxs[0] + k) + 1;
              gradedMap.get(rowNo).items.push(item);
            });
          }
        } catch (e) { console.log(`\n  ⚠ 补漏行 ${m.row} 失败：${e.message}`); }
        mDone++;
        process.stdout.write(`\r  补漏 ${mDone}/${missing.length} 行…`);
      }
    }
    await Promise.all(Array.from({ length: Math.min(CONC, missing.length) }, mWorker));
    process.stdout.write('\n');
    assembled.forEach(a => {
      const g = gradedMap.get(a.p.row) || { items: [] };
      a.items = sandbox.buildItemStates(a.p, g);
    });
  }

  // 阶段五：AI 核验专家——只核 negative/positive，带初判理由（仅供参考），明确矛盾才降级
  const verifyTargets = [];
  assembled.forEach(a => {
    const idxs = [];
    a.items.forEach((it, i) => { if (it.status === 'negative' || it.status === 'positive') idxs.push(i); });
    if (idxs.length) verifyTargets.push({ ...a, idxs });
  });
  if (verifyTargets.length && process.env.SKIP_VERIFY !== '1') {
    const vTotal = verifyTargets.reduce((s, m) => s + m.idxs.length, 0);
    console.log(`AI 核验：${vTotal} 条（${verifyTargets.length} 行），模型 ${VERIFY_MODEL}`);
    let vCursor = 0, vDone = 0, vDown = 0;
    async function vWorker() {
      while (vCursor < verifyTargets.length) {
        const m = verifyTargets[vCursor++];
        try {
          const statuses = m.idxs.map(i => m.items[i].status);
          const notes = m.idxs.map(i => m.items[i].note || '');
          const arr = await verify([{ ...m.p, onlyItems: m.idxs, statuses, notes }]);
          for (const r of arr) {
            if (!r) continue;
            const list = Array.isArray(r.items) ? r.items : [];
            list.forEach((v, k) => {
              const idx = m.idxs[k];
              if (idx == null) return;
              const it = m.items[idx];
              if (!it || v.agree !== false) return;   // 默认同意
              const reason = String(v.reason || '').trim();
              const conf = v.confidence == null ? 0 : Number(v.confidence);
              if (!reason || conf < 0.7) return;      // 严格门槛
              // v3.2.9：核验理由表明"其实满足要求"→ 核验者其实同意原判，不该降级
              if (/满足要求|符合要求|达标|满足.*要求|不构成.*偏离|原判正确|初判正确/.test(reason)) return;
              const prev = it.status;
              it.status = 'uncertain';
              it.note = `经核验转待确认（原${prev === 'negative' ? '负偏离' : '正偏离'}）：${reason.slice(0, 25)}`;
              it.confidence = 0.5;
              vDown++;
            });
          }
        } catch (e) { console.log(`\n  ⚠ 核验行 ${m.p.row} 失败：${e.message}`); }
        vDone++;
        process.stdout.write(`\r  AI 核验 ${vDone}/${verifyTargets.length} 行，降级 ${vDown} 条…`);
      }
    }
    await Promise.all(Array.from({ length: Math.min(CONC, verifyTargets.length) }, vWorker));
    process.stdout.write('\n');
  }

  const results = [];
  for (const { p, items } of assembled) {
    // 仍为 pending 的（AI 未返回/接口超时/分片异常）→ 未判定（系统异常态）
    items.forEach(it => {
      if (it.status === 'pending') {
        it.status = 'unjudged';
        it.note = it.note || 'AI 未返回判定，需人工复核';
        it.confidence = null;
      }
    });
    const cnt = { matched: 0, positive: 0, negative: 0, uncertain: 0, unresponded: 0, unjudged: 0 };
    items.forEach(it => cnt[it.status]++);
    const overall = (cnt.negative === 0 && cnt.uncertain === 0 && cnt.unresponded === 0 && cnt.unjudged === 0) ? '全部满足' : '部分满足';
    const rec = {
      row: p.row, a: p.a, b: p.b, overall, cnt,
      total: cnt.matched + cnt.positive + cnt.negative + cnt.uncertain + cnt.unresponded + cnt.unjudged,
      items: items.map(it => ({
        seqRaw: it.seqRaw, text: it.text, status: it.status,
        note: it.note, confidence: it.confidence
      }))
    };
    rec.cText = sandbox.formatResult({ ...rec, items, cnt });
    results.push(rec);
  }

  console.log(`总耗时 ${((Date.now() - t0) / 1000).toFixed(1)}s`);

  results.sort((x, y) => x.row - y.row);
  fs.writeFileSync(outFile, JSON.stringify(results, null, 2), 'utf8');

  // 汇总
  const stat = {
    总行: results.length,
    全部满足: results.filter(r => r.overall === '全部满足').length,
    部分满足: results.filter(r => r.overall === '部分满足').length,
    条目总数: results.reduce((s, r) => s + r.total, 0),
    统计自洽: results.every(r => r.total === r.cnt.matched + r.cnt.positive + r.cnt.negative + r.cnt.uncertain + (r.cnt.unresponded || 0) + (r.cnt.unjudged || 0))
  };
  console.log('\n=== 汇总 ===');
  console.log(JSON.stringify(stat, null, 2));
  console.log('结果写入 ' + outFile);
})();
