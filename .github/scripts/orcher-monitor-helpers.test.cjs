"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {
  latestPerName,
  sanitizePlainText,
  safeGitHubLink,
  buildBlockerFingerprint,
} = require("./orcher-monitor-helpers.cjs");

const repo = "Praneeth0910/RelayX";

test("new queued check wins over older check that completes later", () => {
  const old = { id: 10, name: "backend", created_at: "2026-12-26T10:00:00Z", completed_at: "2026-12-26T10:03:00Z", status: "completed" };
  const newer = { id: 11, name: "backend", created_at: "2026-12-26T10:02:00Z", completed_at: null, status: "queued" };
  assert.deepEqual(latestPerName([old, newer], "check"), [newer]);
});

test("new workflow run wins over older run that completes later", () => {
  const old = { id: 20, name: "required", workflow_id: 5, run_number: 44, run_attempt: 1, created_at: "2026-12-26T10:00:00Z", completed_at: "2026-12-26T10:03:00Z", status: "completed" };
  const newer = { id: 21, name: "required", workflow_id: 5, run_number: 45, run_attempt: 1, created_at: "2026-12-26T10:02:00Z", status: "in_progress" };
  assert.deepEqual(latestPerName([old, newer], "workflow"), [newer]);
});

test("workflow rerun attempt identity takes precedence", () => {
  const first = { id: 30, name: "build", workflow_id: 6, run_number: 46, run_attempt: 1, created_at: "2026-12-26T10:05:00Z" };
  const retry = { id: 31, name: "build", workflow_id: 6, run_number: 46, run_attempt: 2, created_at: "2026-12-26T10:04:00Z" };
  assert.deepEqual(latestPerName([first, retry], "workflow"), [retry]);
});

test("same-name workflows are selected independently by workflow_id", () => {
  const workflowA = {
    id: 40, workflow_id: 100, name: "CI", run_number: 120, run_attempt: 1,
    created_at: "2026-12-26T10:05:00Z", status: "completed", conclusion: "success",
  };
  const workflowB = {
    id: 41, workflow_id: 200, name: "CI", run_number: 3, run_attempt: 1,
    created_at: "2026-12-26T10:04:00Z", status: "completed", conclusion: "failure",
  };

  const latest = latestPerName([workflowB, workflowA], "workflow");
  assert.equal(latest.length, 2);
  assert.deepEqual(new Set(latest.map(item => item.workflow_id)), new Set([100, 200]));
  assert.ok(latest.some(item => item.workflow_id === 200 && item.conclusion === "failure"));
});

test("same-name checks from different GitHub Apps remain independent", () => {
  const appA = { id: 50, name: "lint", app: { id: 1 }, created_at: "2026-12-26T10:01:00Z", status: "completed" };
  const appB = { id: 51, name: "lint", app: { id: 2 }, created_at: "2026-12-26T10:02:00Z", status: "queued" };
  assert.deepEqual(latestPerName([appA, appB], "check"), [appB, appA]);
});

test("untrusted text is made single-line and inert in Markdown and HTML", () => {
  const output = sanitizePlainText("~~spoof~~ <img src=x>\r\nnext|line\u0000");
  assert.equal(output, "\\~\\~spoof\\~\\~ &lt;img src=x&gt; next\\|line");
});

test("only repo-local HTTPS GitHub links are rendered", () => {
  assert.equal(safeGitHubLink("https://github.com/Praneeth0910/RelayX/actions/runs/123", repo), "[GitHub details](<https://github.com/Praneeth0910/RelayX/actions/runs/123>)");
  for (const url of [
    "javascript:alert(1)",
    "http://github.com/Praneeth0910/RelayX/x",
    "https://evil.example/Praneeth0910/RelayX/x",
    "https://github.com.evil.example/Praneeth0910/RelayX/x",
    "https://github.com/attacker/Other/x",
    "https://user@github.com/Praneeth0910/RelayX/x",
    "https://github.com/Praneeth0910/RelayX/x?next=https://evil.example",
    "https://github.com/Praneeth0910/RelayX/x#fragment",
    "https://github.com/Praneeth0910/RelayX/x\r\n- forged",
  ]) {
    assert.equal(safeGitHubLink(url, repo), "link unavailable");
  }
});

test("fingerprint ignores display names and URLs but tracks raw attempt identity", () => {
  const before = buildBlockerFingerprint({ failedChecks: [{ id: 10, conclusion: "failure", name: "original", url: "https://evil.example" }], behind: 2 });
  const same = buildBlockerFingerprint({ failedChecks: [{ id: 10, conclusion: "failure", name: "**crafted**", url: "javascript:alert(1)" }], behind: 2 });
  const different = buildBlockerFingerprint({ failedChecks: [{ id: 11, conclusion: "failure" }], behind: 2 });
  assert.equal(before, same);
  assert.notEqual(before, different);
});

test("ORCHER monitor grants PR comment permission without unrelated write scopes", () => {
  const workflowPath = path.join(__dirname, "..", "workflows", "orcher-monitor.yml");
  const workflow = fs.readFileSync(workflowPath, "utf8");
  const permissionBlock = workflow.match(
    /^permissions:\\r?\\n((?:[ \\t]+[a-z-]+:[ \\t]*(?:read|write|none)[ \\t]*\\r?\\n)+)/m
  );

  assert.ok(permissionBlock, "workflow-level GITHUB_TOKEN permissions must be explicit");
  const permissions = Object.fromEntries(
    permissionBlock[1]
      .trim()
      .split(/\\r?\\n/)
      .map(line => line.trim().split(/:[ \\t]*/))
  );

  assert.deepEqual(permissions, {
    actions: "read",
    checks: "read",
    contents: "read",
    "pull-requests": "write",
  });
  assert.deepEqual(
    Object.entries(permissions)
      .filter(([, access]) => access === "write")
      .map(([permission]) => permission),
    ["pull-requests"],
    "PR comment capability must be the only write permission"
  );
});
