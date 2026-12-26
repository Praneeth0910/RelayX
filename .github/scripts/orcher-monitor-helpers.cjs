"use strict";

function numericRank(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : -1;
}

function timestampRank(value) {
  if (!value) return 0;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function compareDescending(left, right) {
  if (left === right) return 0;
  if (left > right) return -1;
  return 1;
}

/**
 * Select the newest attempt for each display name.
 * Workflow identity is (run_number, run_attempt); check identity is
 * (created_at, id). Completion time is deliberately never considered.
 */
function latestPerName(items, kind) {
  const rank = kind === "workflow"
    ? item => [
        numericRank(item.run_number),
        numericRank(item.run_attempt),
        timestampRank(item.created_at),
        timestampRank(item.run_started_at),
        numericRank(item.id),
      ]
    : item => [timestampRank(item.created_at), numericRank(item.id)];

  const ordered = [...items].sort((left, right) => {
    const leftRank = rank(left);
    const rightRank = rank(right);
    for (let index = 0; index < leftRank.length; index += 1) {
      const result = compareDescending(leftRank[index], rightRank[index]);
      if (result !== 0) return result;
    }
    return 0;
  });

  const seen = new Set();
  const latest = [];
  for (const item of ordered) {
    const name = String(item.name ?? "");
    if (seen.has(name)) continue;
    seen.add(name);
    latest.push(item);
  }
  return latest;
}

/**
 * Convert untrusted metadata to one safe, single-line Markdown/HTML text node.
 */
function sanitizePlainText(value) {
  const normalized = String(value ?? "")
    .normalize("NFC")
    .replace(/[\r\n\u2028\u2029]+/g, " ")
    .replace(/[\u0000-\u001f\u007f-\u009f]/g, " ")
    .replace(/\s+/g, " ")
    .trim();

  const htmlSafe = normalized
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");

  return htmlSafe.replace(/([\\`*_{}\[\]()#+\-.!|~])/g, "\\$1");
}

/**
 * Return a Markdown link only for a plain HTTPS github.com URL inside this repo.
 * Invalid or attacker-controlled destinations become inert text.
 */
function safeGitHubLink(rawUrl, repositoryFullName) {
  const unavailable = "link unavailable";
  const raw = String(rawUrl ?? "");
  const parts = String(repositoryFullName ?? "").split("/");
  if (!raw || /[\u0000-\u0020\u007f-\u009f]/.test(raw) || /%0[ad]/i.test(raw)) {
    return unavailable;
  }
  if (parts.length !== 2 || parts.some(part => !part)) return unavailable;

  let url;
  try {
    url = new URL(raw);
  } catch {
    return unavailable;
  }

  if (
    url.protocol !== "https:" ||
    url.hostname !== "github.com" ||
    url.username ||
    url.password ||
    url.port ||
    url.search ||
    url.hash
  ) {
    return unavailable;
  }

  const expectedPrefix = `/${encodeURIComponent(parts[0])}/${encodeURIComponent(parts[1])}/`;
  if (!url.pathname.startsWith(expectedPrefix)) return unavailable;

  return `[GitHub details](<${url.href}>)`;
}

/**
 * Fingerprint only raw GitHub attempt IDs/status values and monitor state.
 * Display names and URLs are intentionally excluded so sanitization or renames
 * cannot change deduplication identity.
 */
function buildBlockerFingerprint({
  failedChecks = [],
  failedRuns = [],
  staleChecks = [],
  staleRuns = [],
  missingCi = false,
  behind = 0,
  mergeable = true,
} = {}) {
  return [
    ...failedChecks.map(item => `check:${item.id}:${item.conclusion}`),
    ...failedRuns.map(item => `run:${item.id}:${item.conclusion}`),
    ...staleChecks.map(item => `stale-check:${item.id}:${item.status}`),
    ...staleRuns.map(item => `stale-run:${item.id}:${item.status}`),
    missingCi ? "missing-ci" : "",
    Number(behind) > 0 ? `behind:${Number(behind)}` : "",
    mergeable === false ? "mergeable:false" : "",
  ].filter(Boolean).sort().join("|");
}

module.exports = {
  latestPerName,
  sanitizePlainText,
  safeGitHubLink,
  buildBlockerFingerprint,
};
