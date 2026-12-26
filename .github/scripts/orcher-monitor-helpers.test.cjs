"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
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
  const old = { id: 20, name: "required", run_number: 44, run_attempt: 1, created_at: "2026-12-26T10:00:00Z", completed_at: "2026-12-26T10:03:00Z", status: "completed" };
  const newer = { id: 21, name: "required", run_number: 45, run_attempt: 1, created_at: "2026-12-26T10:02:00Z", status: "in_progress" };
  assert.deepEqual(latestPerName([old, newer], "workflow"), [newer]);
});

test("workflow rerun attempt identity takes precedence", () => {
  const first = { id: 30, name: "build", run_number: 46, run_attempt: 1, created_at: "2026-12-26T10:05:00Z" };
  const retry = { id: 31, name: "build", run_number: 46, run_attempt: 2, created_at: "2026-12-26T10:04:00Z" };
  assert.deepEqual(latestPerName([first, retry], "workflow"), [retry]);
});

test("untrusted text is made single-line and inert in Markdown and HTML", () => {
  const output = sanitizePlainText("~~spoof~~ <img src=x>\r\nnext|line\u0000");
  assert.equal(output, "\\~\\~spoof\\~\\~ &lt;img src=x&gt; next\\|line");
});

test("only repo-local HTTPS GitHub links are rendered", () => {
  assert.equal(safeGitHubLink("https://github.com/Praneeth0910/RelayX/actions/runs/123", repo), "[GitHub details](<https://github.com/Praneeth0910/RelayX/actions/runs/123>)");
  for (const url of ["javascript:alert(1)", "http://github.com/Praneeth0910/RelayX/x", "https://evil.example/Praneeth0910/RelayX/x", "https://github.com/attacker/Other/x", "https://user@github.com/Praneeth0910/RelayX/x", "https://github.com/Praneeth0910/RelayX/x\r\n- forged"]) {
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
