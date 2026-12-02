#!/usr/bin/env node
// improvements.mjs - the single writer for the /improve loop's files.
//
// Every agent in the loop (analyzer, roaster, orchestrator verdict, spec writer,
// evals writer, builder) hands its COMPLETE output to this tool as JSON on stdin.
// The tool validates it against the role's schema, then writes both
// <role>.json (machine-readable, what the next stage reads) and <role>.md
// (human-readable, same content, nothing dropped) into the run folder:
//
//   improvements/<section-slug>/<YYYYMMDD-HHMMSS>/
//     analysis.{json,md}   role analyzer   findings A-01..  (file:line + quote evidence)
//     roast.{json,md}      role roaster    findings R-01..  (URL + quote evidence)
//     evidence-check.json  verify-evidence (deterministic quote/line check of analysis)
//     verdict.{json,md}    role verdict    every A-/R- id judged; proposals P-01..
//     spec.{json,md}       role spec       items S-01.. traced to approved P- ids
//     evals.{json,md}      role evals      E-01.. with test code; evals/<file> materialized
//     build.{json,md}      role build      branch, commit, before/after eval results
//
// The improvements/ root is always the MAIN checkout's (git common dir parent), so a
// builder running in a linked worktree reads and writes the same run folder.
// IMPROVEMENTS_ROOT overrides it (tests). Zero dependencies, Node >= 18.
//
// Usage:
//   node tools/improvements.mjs init --section "<name>"            -> {"run": "<abs dir>"}
//   node tools/improvements.mjs write --run <dir> --role <role> [--replace] < body.json
//   node tools/improvements.mjs verify-evidence --run <dir>
//   node tools/improvements.mjs check --run <dir> --stage research|verdict|spec|build
//   node tools/improvements.mjs latest --section "<name>"
//   node tools/improvements.mjs schema --role <role>               (prints the expected shape)
//
// Exit 0 ok, 1 validation/usage error (stderr JSON {"error", "details":[...]}).

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));

const ROLES = {
  analyzer: "analysis",
  roaster: "roast",
  verdict: "verdict",
  spec: "spec",
  evals: "evals",
  build: "build",
};
const STAGES = {
  research: ["analyzer", "roaster"],
  verdict: ["analyzer", "roaster", "verdict"],
  spec: ["analyzer", "roaster", "verdict", "spec", "evals"],
  build: ["analyzer", "roaster", "verdict", "spec", "evals", "build"],
};
const SEVERITIES = ["critical", "high", "medium", "low"];
const VERDICTS = ["confirmed", "partial", "refuted", "unverifiable"];
const QUOTE_WINDOW = 3; // a quote may sit up to 3 lines from the cited line

// ---------------------------------------------------------------- helpers

function fail(error, details = []) {
  process.stderr.write(JSON.stringify({ error, details }, null, 2) + "\n");
  process.exit(1);
}

function out(obj) {
  process.stdout.write(JSON.stringify(obj, null, 2) + "\n");
}

function parseArgs(argv) {
  const args = { _: [] };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a.startsWith("--")) {
      const key = a.slice(2);
      const next = argv[i + 1];
      if (next === undefined || next.startsWith("--")) args[key] = true;
      else {
        args[key] = next;
        i++;
      }
    } else args._.push(a);
  }
  return args;
}

export function repoRoot() {
  if (process.env.IMPROVEMENTS_REPO) return path.resolve(process.env.IMPROVEMENTS_REPO);
  try {
    const common = execFileSync(
      "git",
      ["rev-parse", "--path-format=absolute", "--git-common-dir"],
      { cwd: HERE, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] },
    ).trim();
    return path.dirname(common);
  } catch {
    return path.resolve(HERE, "..");
  }
}

function improvementsRoot() {
  return process.env.IMPROVEMENTS_ROOT
    ? path.resolve(process.env.IMPROVEMENTS_ROOT)
    : path.join(repoRoot(), "improvements");
}

export function slugify(s) {
  return String(s)
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 60);
}

function resolveRun(run) {
  if (!run || run === true) fail("missing --run <dir>");
  const root = improvementsRoot();
  // Accept an absolute path, a repo-relative "improvements/<s>/<t>", or "<s>/<t>".
  const abs = path.isAbsolute(run)
    ? path.resolve(run)
    : run.replace(/\\/g, "/").startsWith("improvements/")
      ? path.resolve(path.dirname(root), run)
      : path.resolve(root, run);
  const rel = path.relative(root, abs);
  if (rel.startsWith("..") || path.isAbsolute(rel) || rel.split(path.sep).length !== 2)
    fail("run must be improvements/<section>/<timestamp> (pass the absolute path init printed)", [`resolved to ${abs}`, `improvements root is ${root}`]);
  if (!fs.existsSync(abs)) fail("run folder does not exist (use init first)", [`resolved to ${abs}`]);
  return abs;
}

function readStdin() {
  try {
    return fs.readFileSync(0, "utf8");
  } catch {
    return "";
  }
}

function loadRole(runDir, role) {
  const p = path.join(runDir, ROLES[role] + ".json");
  if (!fs.existsSync(p)) return null;
  return JSON.parse(fs.readFileSync(p, "utf8"));
}

function safeRelPath(p) {
  return (
    typeof p === "string" &&
    p.length > 0 &&
    !path.isAbsolute(p) &&
    !p.split(/[\\/]/).includes("..")
  );
}

// ---------------------------------------------------------------- validation

class V {
  constructor() {
    this.errors = [];
  }
  err(where, msg) {
    this.errors.push(`${where}: ${msg}`);
  }
  str(obj, key, where, min = 1) {
    const v = obj?.[key];
    if (typeof v !== "string" || v.trim().length < min)
      this.err(`${where}.${key}`, `required string (min ${min} chars)`);
    return v;
  }
  arr(obj, key, where, min = 1) {
    const v = obj?.[key];
    if (!Array.isArray(v) || v.length < min) {
      this.err(`${where}.${key}`, `required array (min ${min} items)`);
      return [];
    }
    return v;
  }
  oneOf(obj, key, where, options) {
    const v = obj?.[key];
    if (!options.includes(v)) this.err(`${where}.${key}`, `must be one of ${options.join("|")}`);
    return v;
  }
  id(obj, where, prefix, seen) {
    const v = obj?.id;
    if (typeof v !== "string" || !new RegExp(`^${prefix}-\\d{2,}$`).test(v))
      this.err(`${where}.id`, `must match ${prefix}-NN`);
    else if (seen.has(v)) this.err(`${where}.id`, `duplicate id ${v}`);
    else seen.add(v);
    return v;
  }
}

function validateCodeEvidence(v, ev, where) {
  if (!safeRelPath(ev?.file)) v.err(`${where}.file`, "repo-relative path without '..'");
  if (!Number.isInteger(ev?.line) || ev.line < 1) v.err(`${where}.line`, "positive integer");
  v.str(ev, "quote", where, 3);
}

const VALIDATORS = {
  analyzer(body, v) {
    v.str(body, "section", "$");
    v.arr(body, "scope", "$").forEach((s, i) => {
      if (!safeRelPath(s)) v.err(`$.scope[${i}]`, "repo-relative path or glob");
    });
    v.arr(body, "flows", "$").forEach((f, i) => {
      const w = `$.flows[${i}]`;
      v.str(f, "name", w);
      v.str(f, "trigger", w);
      v.arr(f, "steps", w).forEach((s, j) => {
        const ws = `${w}.steps[${j}]`;
        v.str(s, "description", ws, 10);
        v.arr(s, "evidence", ws).forEach((ev, k) => validateCodeEvidence(v, ev, `${ws}.evidence[${k}]`));
      });
    });
    const seen = new Set();
    v.arr(body, "findings", "$", 0).forEach((f, i) => {
      const w = `$.findings[${i}]`;
      v.id(f, w, "A", seen);
      v.str(f, "title", w);
      v.oneOf(f, "severity", w, SEVERITIES);
      v.str(f, "category", w);
      v.str(f, "description", w, 40);
      v.str(f, "impact", w, 10);
      v.str(f, "suggestion", w, 10);
      v.arr(f, "evidence", w).forEach((ev, k) => validateCodeEvidence(v, ev, `${w}.evidence[${k}]`));
    });
    const cov = body?.coverage;
    v.arr(cov, "files_read", "$.coverage");
    if (!Array.isArray(cov?.not_covered)) v.err("$.coverage.not_covered", "required array (may be empty)");
  },

  roaster(body, v) {
    v.str(body, "section", "$");
    v.arr(body, "queries", "$").forEach((q, i) => {
      v.str(q, "query", `$.queries[${i}]`);
      v.str(q, "why", `$.queries[${i}]`);
    });
    const seen = new Set();
    v.arr(body, "findings", "$", 0).forEach((f, i) => {
      const w = `$.findings[${i}]`;
      v.id(f, w, "R", seen);
      v.str(f, "title", w);
      v.oneOf(f, "severity", w, SEVERITIES);
      v.str(f, "pain_point", w, 20);
      v.str(f, "description", w, 40);
      v.str(f, "suggestion", w, 10);
      v.arr(f, "sources", w).forEach((s, k) => {
        const ws = `${w}.sources[${k}]`;
        if (typeof s?.url !== "string" || !/^https?:\/\/\S+$/.test(s.url)) v.err(`${ws}.url`, "http(s) URL");
        v.str(s, "title", ws);
        v.str(s, "quote", ws, 10);
      });
      const ah = f?.applies_here;
      v.str(ah, "assessment", `${w}.applies_here`, 20);
      if (!Array.isArray(ah?.repo_refs)) v.err(`${w}.applies_here.repo_refs`, "array of repo paths (may be empty)");
      else ah.repo_refs.forEach((r, k) => { if (!safeRelPath(r)) v.err(`${w}.applies_here.repo_refs[${k}]`, "repo-relative path"); });
    });
  },

  verdict(body, v, runDir) {
    v.str(body, "section", "$");
    const analysis = loadRole(runDir, "analyzer");
    const roast = loadRole(runDir, "roaster");
    if (!analysis || !roast) v.err("$", "analysis.json and roast.json must exist before the verdict");
    const expected = new Set([
      ...(analysis?.findings ?? []).map((f) => f.id),
      ...(roast?.findings ?? []).map((f) => f.id),
    ]);
    const judged = new Map();
    v.arr(body, "checks", "$", 0).forEach((c, i) => {
      const w = `$.checks[${i}]`;
      if (!expected.has(c?.id)) v.err(`${w}.id`, `unknown finding id ${c?.id}`);
      else if (judged.has(c.id)) v.err(`${w}.id`, `duplicate check for ${c.id}`);
      judged.set(c?.id, c?.verdict);
      v.oneOf(c, "verdict", w, VERDICTS);
      v.str(c, "evidence", w, 20);
    });
    for (const id of expected) if (!judged.has(id)) v.err("$.checks", `missing check for ${id}`);
    for (const agent of ["analyzer", "roaster"]) {
      const s = body?.scores?.[agent];
      const w = `$.scores.${agent}`;
      if (typeof s?.precision !== "number" || s.precision < 0 || s.precision > 1) v.err(`${w}.precision`, "number 0..1");
      v.str(s, "notes", w, 10);
    }
    const seen = new Set();
    v.arr(body, "proposals", "$", 0).forEach((p, i) => {
      const w = `$.proposals[${i}]`;
      v.id(p, w, "P", seen);
      v.str(p, "title", w);
      v.oneOf(p, "priority", w, ["P0", "P1", "P2"]);
      v.oneOf(p, "effort", w, ["S", "M", "L"]);
      v.str(p, "problem", w, 20);
      v.str(p, "change", w, 20);
      v.str(p, "risks", w, 5);
      v.arr(p, "based_on", w).forEach((id, k) => {
        const verdict = judged.get(id);
        if (!["confirmed", "partial"].includes(verdict))
          v.err(`${w}.based_on[${k}]`, `${id} must be a confirmed or partial finding (is ${verdict ?? "unknown"})`);
      });
    });
  },

  spec(body, v, runDir) {
    v.str(body, "section", "$");
    const verdict = loadRole(runDir, "verdict");
    if (!verdict) v.err("$", "verdict.json must exist before the spec");
    const proposals = new Set((verdict?.proposals ?? []).map((p) => p.id));
    const approved = v.arr(body, "approved_proposals", "$");
    approved.forEach((id, i) => { if (!proposals.has(id)) v.err(`$.approved_proposals[${i}]`, `unknown proposal ${id}`); });
    const seen = new Set();
    v.arr(body, "items", "$").forEach((it, i) => {
      const w = `$.items[${i}]`;
      v.id(it, w, "S", seen);
      if (!approved.includes(it?.proposal)) v.err(`${w}.proposal`, "must be one of approved_proposals");
      v.str(it, "title", w);
      v.str(it, "goal", w, 20);
      v.arr(it, "files", w).forEach((f, k) => { if (!safeRelPath(f)) v.err(`${w}.files[${k}]`, "repo-relative path"); });
      v.arr(it, "behavior", w);
      v.arr(it, "acceptance", w);
      if (!Array.isArray(it?.out_of_scope)) v.err(`${w}.out_of_scope`, "array (may be empty)");
    });
    for (const id of approved)
      if (!(body?.items ?? []).some((it) => it?.proposal === id)) v.err("$.items", `no spec item covers ${id}`);
  },

  evals(body, v, runDir) {
    const spec = loadRole(runDir, "spec");
    if (!spec) v.err("$", "spec.json must exist before the evals");
    const specIds = new Set((spec?.items ?? []).map((s) => s.id));
    const seen = new Set();
    const targets = new Set();
    const evals = v.arr(body, "evals", "$");
    evals.forEach((e, i) => {
      const w = `$.evals[${i}]`;
      v.id(e, w, "E", seen);
      if (!specIds.has(e?.spec)) v.err(`${w}.spec`, `unknown spec item ${e?.spec}`);
      v.str(e, "title", w);
      v.oneOf(e, "kind", w, ["unit", "cli", "scenario"]);
      v.str(e, "description", w, 20);
      v.str(e, "command", w);
      if (!safeRelPath(e?.target_path)) v.err(`${w}.target_path`, "repo-relative path (where the builder copies the test)");
      else if (targets.has(e.target_path)) v.err(`${w}.target_path`, "two evals cannot share one file");
      else targets.add(e.target_path);
      v.str(e, "code", w, 20);
      v.oneOf(e, "expected_on_master", w, ["fail"]);
      v.str(e, "master_run", w, 5);
    });
    for (const id of specIds)
      if (!evals.some((e) => e?.spec === id)) v.err("$.evals", `no eval covers spec item ${id}`);
  },

  build(body, v, runDir) {
    const evals = loadRole(runDir, "evals");
    if (!evals) v.err("$", "evals.json must exist before the build report");
    v.str(body, "branch", "$");
    v.str(body, "worktree", "$");
    v.str(body, "commit", "$", 7);
    const ids = new Set((evals?.evals ?? []).map((e) => e.id));
    const reported = new Set();
    v.arr(body, "eval_results", "$").forEach((r, i) => {
      const w = `$.eval_results[${i}]`;
      if (!ids.has(r?.id)) v.err(`${w}.id`, `unknown eval ${r?.id}`);
      reported.add(r?.id);
      v.oneOf(r, "before", w, ["fail", "pass", "error"]);
      v.oneOf(r, "after", w, ["fail", "pass", "error"]);
      v.str(r, "output", w, 1);
      if (r?.eval_modified !== false) v.err(`${w}.eval_modified`, "must be false (evals are read-only for the builder)");
    });
    for (const id of ids) if (!reported.has(id)) v.err("$.eval_results", `missing result for ${id}`);
    v.arr(body, "ci", "$").forEach((c, i) => {
      v.str(c, "command", `$.ci[${i}]`);
      if (!Number.isInteger(c?.exit)) v.err(`$.ci[${i}].exit`, "integer");
      v.str(c, "output", `$.ci[${i}]`, 1);
    });
    if (!Array.isArray(body?.deviations)) v.err("$.deviations", "array (may be empty)");
  },
};

// ---------------------------------------------------------------- markdown

const fence = (s, lang = "") => "```" + lang + "\n" + String(s).replace(/```/g, "ʼʼʼ") + "\n```";
const codeEv = (ev) => `- \`${ev.file}:${ev.line}\`\n\n${fence(ev.quote)}`;
const list = (xs) => (xs?.length ? xs.map((x) => `- ${x}`).join("\n") : "- (none)");

const RENDER = {
  analyzer(b) {
    const parts = [`# Analysis: ${b.section}`, "", `**Scope:**`, list(b.scope.map((s) => `\`${s}\``)), ""];
    parts.push("## Flows", "");
    b.flows.forEach((f) => {
      parts.push(`### ${f.name}`, "", `**Trigger:** ${f.trigger}`, "");
      f.steps.forEach((s, i) => {
        parts.push(`${i + 1}. ${s.description}`, "");
        s.evidence.forEach((ev) => parts.push(codeEv(ev), ""));
      });
    });
    parts.push("## Findings", "");
    if (!b.findings.length) parts.push("(none)", "");
    b.findings.forEach((f) => {
      parts.push(`### ${f.id} [${f.severity}] ${f.title}`, "", `**Category:** ${f.category}`, "", f.description, "",
        `**Impact:** ${f.impact}`, "", `**Suggestion:** ${f.suggestion}`, "", "**Evidence:**", "");
      f.evidence.forEach((ev) => parts.push(codeEv(ev), ""));
    });
    parts.push("## Coverage", "", "**Files read:**", list(b.coverage.files_read.map((s) => `\`${s}\``)), "",
      "**Not covered:**", list(b.coverage.not_covered), "");
    return parts.join("\n");
  },
  roaster(b) {
    const parts = [`# Roast: ${b.section}`, "", "## Queries", ""];
    b.queries.forEach((q) => parts.push(`- \`${q.query}\` - ${q.why}`));
    parts.push("", "## Findings", "");
    if (!b.findings.length) parts.push("(none)", "");
    b.findings.forEach((f) => {
      parts.push(`### ${f.id} [${f.severity}] ${f.title}`, "", `**Pain point:** ${f.pain_point}`, "", f.description, "",
        `**Applies here:** ${f.applies_here.assessment}`, "", list(f.applies_here.repo_refs.map((r) => `\`${r}\``)), "",
        `**Suggestion:** ${f.suggestion}`, "", "**Sources:**", "");
      f.sources.forEach((s) => parts.push(`- [${s.title}](${s.url})`, "", "> " + s.quote.replace(/\n/g, "\n> "), ""));
    });
    return parts.join("\n");
  },
  verdict(b) {
    const parts = [`# Verdict: ${b.section}`, "", "## Scores", ""];
    for (const a of ["analyzer", "roaster"]) parts.push(`- **${a}** precision ${b.scores[a].precision}: ${b.scores[a].notes}`);
    parts.push("", "## Checks", "", "| id | verdict | evidence | notes |", "|---|---|---|---|");
    b.checks.forEach((c) => parts.push(`| ${c.id} | ${c.verdict} | ${c.evidence.replace(/\|/g, "\\|").replace(/\n/g, "<br>")} | ${(c.notes ?? "").replace(/\|/g, "\\|").replace(/\n/g, "<br>")} |`));
    parts.push("", "## Proposals", "");
    if (!b.proposals.length) parts.push("(none)", "");
    b.proposals.forEach((p) => parts.push(`### ${p.id} [${p.priority}, effort ${p.effort}] ${p.title}`, "",
      `**Based on:** ${p.based_on.join(", ")}`, "", `**Problem:** ${p.problem}`, "", `**Change:** ${p.change}`, "",
      `**Risks:** ${p.risks}`, ""));
    return parts.join("\n");
  },
  spec(b) {
    const parts = [`# Spec: ${b.section}`, "", `**Approved proposals:** ${b.approved_proposals.join(", ")}`, ""];
    b.items.forEach((it) => parts.push(`## ${it.id} (${it.proposal}) ${it.title}`, "", `**Goal:** ${it.goal}`, "",
      "**Files:**", list(it.files.map((f) => `\`${f}\``)), "", "**Behavior:**", list(it.behavior), "",
      "**Acceptance:**", list(it.acceptance), "", "**Out of scope:**", list(it.out_of_scope), ""));
    return parts.join("\n");
  },
  evals(b) {
    const parts = ["# Evals", ""];
    b.evals.forEach((e) => parts.push(`## ${e.id} (${e.spec}) [${e.kind}] ${e.title}`, "", e.description, "",
      `**Target:** \`${e.target_path}\`  `, `**Command:** \`${e.command}\`  `, `**Expected on master:** ${e.expected_on_master}`, "",
      "**Master run:**", "", fence(e.master_run), "", "**Code:**", "", fence(e.code), ""));
    return parts.join("\n");
  },
  build(b) {
    const parts = ["# Build", "", `- Branch: \`${b.branch}\``, `- Worktree: \`${b.worktree}\``, `- Commit: \`${b.commit}\``];
    if (b.pr_url) parts.push(`- PR: ${b.pr_url}`);
    parts.push("", "## Eval results", "");
    b.eval_results.forEach((r) => parts.push(`### ${r.id}: before ${r.before} -> after ${r.after}`, "", fence(r.output), ""));
    parts.push("## CI", "");
    b.ci.forEach((c) => parts.push(`### \`${c.command}\` -> exit ${c.exit}`, "", fence(c.output), ""));
    parts.push("## Deviations from the spec", "", list(b.deviations), "");
    return parts.join("\n");
  },
};

// ---------------------------------------------------------------- commands

function cmdInit(args) {
  const section = args.section;
  if (!section || section === true) fail("missing --section <name>");
  const slug = slugify(section);
  if (!slug) fail("section must contain letters or digits");
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  let stamp = `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}`;
  let dir = path.join(improvementsRoot(), slug, stamp);
  for (let n = 2; fs.existsSync(dir); n++) dir = path.join(improvementsRoot(), slug, `${stamp}-${n}`);
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, "run.json"), JSON.stringify({ section, slug, created: d.toISOString() }, null, 2) + "\n");
  out({ run: dir, section, slug });
}

function cmdWrite(args) {
  const runDir = resolveRun(args.run);
  const role = args.role;
  if (!ROLES[role]) fail(`--role must be one of ${Object.keys(ROLES).join("|")}`);
  const raw = readStdin();
  if (!raw.trim()) fail("empty stdin: pipe the full JSON body");
  let body;
  try {
    body = JSON.parse(raw);
  } catch (e) {
    fail("stdin is not valid JSON", [e.message]);
  }
  const v = new V();
  VALIDATORS[role](body, v, runDir);
  if (v.errors.length) fail(`${role} body failed validation; fix every item and write again`, v.errors);
  const base = path.join(runDir, ROLES[role]);
  if (fs.existsSync(base + ".json") && !args.replace)
    fail(`${ROLES[role]}.json already exists in this run; pass --replace only if the orchestrator asked for a redo`);
  fs.writeFileSync(base + ".json", JSON.stringify(body, null, 2) + "\n");
  fs.writeFileSync(base + ".md", RENDER[role](body));
  const written = [base + ".json", base + ".md"];
  if (role === "evals") {
    const evDir = path.join(runDir, "evals");
    fs.mkdirSync(evDir, { recursive: true });
    for (const e of body.evals) {
      const p = path.join(evDir, `${e.id}__${path.basename(e.target_path)}`);
      fs.writeFileSync(p, e.code.endsWith("\n") ? e.code : e.code + "\n");
      written.push(p);
    }
  }
  const counts = {};
  for (const k of ["findings", "checks", "proposals", "items", "evals", "eval_results"])
    if (Array.isArray(body[k])) counts[k] = body[k].length;
  out({ ok: true, role, written, counts });
}

const norm = (s) => String(s).replace(/\s+/g, " ").trim();

function cmdVerifyEvidence(args) {
  const runDir = resolveRun(args.run);
  const analysis = loadRole(runDir, "analyzer");
  if (!analysis) fail("analysis.json missing");
  const root = repoRoot();
  const cache = new Map();
  const lines = (file) => {
    if (!cache.has(file)) {
      const p = path.join(root, file);
      cache.set(file, fs.existsSync(p) && fs.statSync(p).isFile() ? fs.readFileSync(p, "utf8").split(/\r?\n/) : null);
    }
    return cache.get(file);
  };
  const check = (owner, ev) => {
    const ls = lines(ev.file);
    if (!ls) return { owner, file: ev.file, line: ev.line, status: "missing_file" };
    if (ev.line > ls.length) return { owner, file: ev.file, line: ev.line, status: "line_out_of_range", file_lines: ls.length };
    const q = norm(ev.quote);
    const lo = Math.max(0, ev.line - 1 - QUOTE_WINDOW);
    const hi = Math.min(ls.length, ev.line + QUOTE_WINDOW + q.split(" ").length);
    if (norm(ls.slice(lo, hi).join("\n")).includes(q)) return { owner, file: ev.file, line: ev.line, status: "ok" };
    const anywhere = ls.findIndex((_, i) => norm(ls.slice(i, i + 40).join("\n")).includes(q));
    return anywhere >= 0
      ? { owner, file: ev.file, line: ev.line, status: "wrong_line", found_at: anywhere + 1 }
      : { owner, file: ev.file, line: ev.line, status: "quote_not_found" };
  };
  const results = [];
  analysis.flows.forEach((f, i) => f.steps.forEach((s, j) => s.evidence.forEach((ev) => results.push(check(`flow[${i}].step[${j}]`, ev)))));
  analysis.findings.forEach((f) => f.evidence.forEach((ev) => results.push(check(f.id, ev))));
  const bad = results.filter((r) => r.status !== "ok");
  const byFinding = {};
  for (const r of results) if (/^A-/.test(r.owner)) {
    byFinding[r.owner] ??= { ok: 0, bad: 0 };
    byFinding[r.owner][r.status === "ok" ? "ok" : "bad"]++;
  }
  const report = { checked: results.length, ok: results.length - bad.length, problems: bad, by_finding: byFinding };
  fs.writeFileSync(path.join(runDir, "evidence-check.json"), JSON.stringify(report, null, 2) + "\n");
  process.stderr.write(`verify-evidence: checked ${report.checked}, ok ${report.ok}, bad ${bad.length}\n`);
  out({ summary: `checked ${report.checked}, ok ${report.ok}, bad ${bad.length}`, ...report });
}

function cmdCheck(args) {
  const runDir = resolveRun(args.run);
  const stage = args.stage;
  if (!STAGES[stage]) fail(`--stage must be one of ${Object.keys(STAGES).join("|")}`);
  const missing = [];
  const invalid = [];
  for (const role of STAGES[stage]) {
    const body = loadRole(runDir, role);
    if (!body) {
      missing.push(ROLES[role] + ".json");
      continue;
    }
    if (!fs.existsSync(path.join(runDir, ROLES[role] + ".md"))) missing.push(ROLES[role] + ".md");
    const v = new V();
    VALIDATORS[role](body, v, runDir);
    if (v.errors.length) invalid.push({ role, errors: v.errors });
  }
  if (["verdict", "spec", "build"].includes(stage) && !fs.existsSync(path.join(runDir, "evidence-check.json")))
    missing.push("evidence-check.json");
  const ok = !missing.length && !invalid.length;
  out({ ok, stage, run: runDir, missing, invalid });
  if (!ok) process.exit(1);
}

function cmdLatest(args) {
  const slug = slugify(args.section ?? "");
  const dir = path.join(improvementsRoot(), slug);
  if (!slug || !fs.existsSync(dir)) fail("no runs for that section", [dir]);
  const runs = fs.readdirSync(dir).filter((d) => fs.statSync(path.join(dir, d)).isDirectory()).sort();
  if (!runs.length) fail("no runs for that section", [dir]);
  const run = path.join(dir, runs.at(-1));
  out({ run, files: fs.readdirSync(run).sort() });
}

const SCHEMAS = {
  analyzer: {
    section: "string", scope: ["repo-relative path"],
    flows: [{ name: "string", trigger: "string", steps: [{ description: "string", evidence: [{ file: "path", line: 1, quote: "exact text at/near that line" }] }] }],
    findings: [{ id: "A-01", title: "string", severity: SEVERITIES.join("|"), category: "string", description: ">=40 chars", impact: "string", suggestion: "string", evidence: [{ file: "path", line: 1, quote: "exact text" }] }],
    coverage: { files_read: ["path"], not_covered: ["what you did not inspect and why"] },
  },
  roaster: {
    section: "string", queries: [{ query: "string", why: "string" }],
    findings: [{ id: "R-01", title: "string", severity: SEVERITIES.join("|"), pain_point: "string", description: ">=40 chars", suggestion: "string",
      sources: [{ url: "https://...", title: "string", quote: "verbatim excerpt from the page" }],
      applies_here: { assessment: "does this repo have the problem? cite why", repo_refs: ["path"] } }],
  },
  verdict: {
    section: "string",
    checks: [{ id: "A-01|R-01", verdict: VERDICTS.join("|"), evidence: "what YOU checked: file:line read, URL fetched, command run", notes: "string" }],
    scores: { analyzer: { precision: 0.8, notes: "string" }, roaster: { precision: 0.5, notes: "string" } },
    proposals: [{ id: "P-01", title: "string", priority: "P0|P1|P2", effort: "S|M|L", based_on: ["A-01"], problem: "string", change: "string", risks: "string" }],
  },
  spec: {
    section: "string", approved_proposals: ["P-01"],
    items: [{ id: "S-01", proposal: "P-01", title: "string", goal: "string", files: ["path"], behavior: ["string"], acceptance: ["string"], out_of_scope: ["string"] }],
  },
  evals: {
    evals: [{ id: "E-01", spec: "S-01", title: "string", kind: "unit|cli|scenario", description: "string", target_path: "tests/test_x.py", command: "python3 -m unittest tests.test_x", code: "full file content", expected_on_master: "fail", master_run: "verbatim output of running it on master" }],
  },
  build: {
    branch: "string", worktree: "abs path", commit: "sha", pr_url: "optional",
    eval_results: [{ id: "E-01", before: "fail|pass|error", after: "fail|pass|error", output: "verbatim", eval_modified: false }],
    ci: [{ command: "string", exit: 0, output: "verbatim tail" }], deviations: ["string"],
  },
};

const USAGE = `node tools/improvements.mjs <command>

  init --section "<name>"                      create improvements/<slug>/<timestamp>/, prints {"run": "<abs path>"}
  write --run <run> --role <role> [--replace]  validate the JSON body on stdin, write <file>.json + <file>.md
                                               roles: analyzer roaster verdict spec evals build
  verify-evidence --run <run>                  check every analyzer file:line quote, writes evidence-check.json
  check --run <run> --stage <stage>            all files of a stage exist and validate (exit 1 if not)
                                               stages: research (analyzer+roaster), verdict, spec, build
  latest --section "<name>"                    newest run folder for a section
  schema --role <role>                         the JSON shape a role must write

<run> is the absolute path init printed (repo-relative improvements/... also works).
Errors: exit 1, stderr JSON {"error", "details": [...]}; fix every detail and retry.
`;

const [cmd, ...rest] = process.argv.slice(2);
if (rest.includes("--help")) {
  process.stdout.write(USAGE);
  process.exit(0);
}
const args = parseArgs(rest);
switch (cmd) {
  case "init": cmdInit(args); break;
  case "write": cmdWrite(args); break;
  case "verify-evidence": cmdVerifyEvidence(args); break;
  case "check": cmdCheck(args); break;
  case "latest": cmdLatest(args); break;
  case "schema":
    if (!SCHEMAS[args.role]) fail(`--role must be one of ${Object.keys(SCHEMAS).join("|")}`);
    out(SCHEMAS[args.role]);
    break;
  case undefined:
  case "help":
  case "--help":
    process.stdout.write(USAGE);
    break;
  default:
    fail(`unknown command ${cmd}`, USAGE.trim().split("\n"));
}
