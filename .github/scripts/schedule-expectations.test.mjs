import assert from "node:assert/strict";
import { test } from "node:test";
import { SCHEDULED_WORKFLOWS, evaluateSchedule } from "./schedule-expectations.mjs";

const freshness = SCHEDULED_WORKFLOWS.find((workflow) => workflow.file === "routed-feed-freshness.yml");
const validate = SCHEDULED_WORKFLOWS.find((workflow) => workflow.file === "validate-site.yml");

test("freshness is current when yesterday's delayed run exists and today's deadline has not passed", () => {
  const findings = evaluateSchedule({
    workflow: { ...freshness, repository: "koltregaskes/axylusion" },
    now: new Date("2026-12-30T10:30:00Z"),
    runs: [
      { id: 1, event: "schedule", created_at: "2026-12-29T15:16:08Z", html_url: "https://example.invalid/1" },
    ],
  });
  assert.deepEqual(findings, []);
});

test("freshness records a missed slot after the late deadline", () => {
  const findings = evaluateSchedule({
    workflow: { ...freshness, repository: "koltregaskes/axylusion" },
    now: new Date("2026-12-30T23:05:00Z"),
    runs: [
      { id: 1, event: "schedule", created_at: "2026-12-29T15:16:08Z", html_url: "https://example.invalid/1" },
    ],
  });
  assert.equal(findings.some((finding) => finding.kind === "schedule_missed"), true);
  assert.equal(findings.find((finding) => finding.kind === "schedule_missed").eventId, "schedule-missed:routed-feed-freshness.yml:2026-12-30T06:30");
});

test("freshness records stale when the last scheduled run is older than 30 hours", () => {
  const findings = evaluateSchedule({
    workflow: { ...freshness, repository: "koltregaskes/axylusion" },
    now: new Date("2026-12-31T00:00:00Z"),
    runs: [
      { id: 1, event: "schedule", created_at: "2026-12-29T15:16:08Z", html_url: "https://example.invalid/1" },
    ],
  });
  assert.equal(findings.some((finding) => finding.kind === "schedule_stale"), true);
});

test("validate site is current when the delayed evening run landed before the next deadline", () => {
  const findings = evaluateSchedule({
    workflow: { ...validate, repository: "koltregaskes/axylusion" },
    now: new Date("2026-12-30T10:30:00Z"),
    runs: [
      { id: 2, event: "schedule", created_at: "2026-12-29T23:40:28Z", html_url: "https://example.invalid/2" },
      { id: 1, event: "schedule", created_at: "2026-12-29T15:02:11Z", html_url: "https://example.invalid/1" },
    ],
  });
  assert.deepEqual(findings, []);
});

test("validate site records a missed morning slot after its 12 hour deadline", () => {
  const findings = evaluateSchedule({
    workflow: { ...validate, repository: "koltregaskes/axylusion" },
    now: new Date("2026-12-30T18:20:00Z"),
    runs: [
      { id: 1, event: "schedule", created_at: "2026-12-29T23:40:28Z", html_url: "https://example.invalid/1" },
    ],
  });
  assert.equal(
    findings.some((finding) => finding.eventId === "schedule-missed:validate-site.yml:2026-12-30T06:15"),
    true,
  );
});

test("an evening Validate Site run does not satisfy the missed morning slot", () => {
  const findings = evaluateSchedule({
    workflow: { ...validate, repository: "koltregaskes/axylusion" },
    now: new Date("2026-12-30T18:20:00Z"),
    runs: [
      { id: 2, event: "schedule", created_at: "2026-12-30T18:16:00Z", html_url: "https://example.invalid/2" },
      { id: 1, event: "schedule", created_at: "2026-12-29T18:16:00Z", html_url: "https://example.invalid/1" },
    ],
  });
  assert.equal(
    findings.some((finding) => finding.eventId === "schedule-missed:validate-site.yml:2026-12-30T06:15"),
    true,
  );
});
