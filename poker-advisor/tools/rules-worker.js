#!/usr/bin/env node
'use strict';
/*
 * Headless worker for the rules + EV benchmark (multiway-cfr `rulesets`).
 *
 * Reads one JSON request per line on stdin, answers with one JSON line on stdout. A request is
 *   {"id": 1, "kind": "pre" | "post", "inp": {...advisor input without rng...}, "seed": 123}
 * and the answer {"id": 1, "action": "RAISE", "amount": 250, "betFrac": 0.4, "headline": "...", "override": false, "ms": 3.1}.
 * The headline is exactly what the web page shows: the chart (or postflop rules), with the preflop EV override applied.
 * The Monte Carlo draws come from a generator seeded by the request, so equal requests give equal answers.
 * Iterations (`RULES_ITERATIONS`, default 1500) trade speed for noise; the page itself uses 6000 to 10000.
 */
const readline = require('readline');
const C = require('../src/core.js');

const ITERATIONS = Number(process.env.RULES_ITERATIONS) || 1500;

function decide({ kind, inp, seed }) {
  const full = { ...inp, iterations: ITERATIONS, rng: C.mulberry32(seed >>> 0) };
  if (kind === 'pre') {
    const chart = C.preflopAdvice(full);
    return C.reconcilePreflop(full, chart, C.preflopEVs(full, chart));
  }
  return C.postflopAdvice(full);
}

const rl = readline.createInterface({ input: process.stdin });
rl.on('line', (line) => {
  if (!line.trim()) return;
  const req = JSON.parse(line);
  const t0 = process.hrtime.bigint();
  let out;
  try {
    const res = decide(req);
    out = { id: req.id, action: res.action, amount: res.amount ?? null, betFrac: res.betFrac ?? null,
      headline: res.headline, override: Boolean(res.evOverride) };
  } catch (err) {
    out = { id: req.id, error: String(err && err.message || err) };
  }
  out.ms = Number(process.hrtime.bigint() - t0) / 1e6;
  process.stdout.write(JSON.stringify(out) + '\n');
});
