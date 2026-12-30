import {
  insertAlertEvent,
  redact,
  requireDatabaseUrl,
  writeSummary,
} from "./record-alert-event.mjs";
import { SCHEDULED_WORKFLOWS, evaluateSchedule } from "./schedule-expectations.mjs";

async function listScheduleRuns(repository, file, token) {
  const url = new URL(`https://api.github.com/repos/${repository}/actions/workflows/${file}/runs`);
  url.searchParams.set("event", "schedule");
  url.searchParams.set("per_page", "20");
  const response = await fetch(url, {
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${token}`,
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "axylusion-schedule-watchdog",
    },
  });
  if (!response.ok) {
    throw new Error(`GitHub workflow runs request failed with HTTP ${response.status}`);
  }
  const body = await response.json();
  return Array.isArray(body.workflow_runs) ? body.workflow_runs : [];
}

requireDatabaseUrl();

const repository = process.env.GITHUB_REPOSITORY || "";
const token = process.env.GITHUB_TOKEN || "";
if (!repository || !token) {
  writeSummary("NOT DELIVERED: missed schedule alert", [
    "Reason: GITHUB_REPOSITORY or GITHUB_TOKEN is not set.",
  ]);
  process.exit(1);
}

const now = process.env.ALERT_NOW ? new Date(process.env.ALERT_NOW) : new Date();
if (Number.isNaN(now.getTime())) {
  writeSummary("NOT DELIVERED: missed schedule alert", [
    "Reason: ALERT_NOW is not a valid timestamp.",
  ]);
  process.exit(1);
}

const findings = [];
try {
  for (const workflow of SCHEDULED_WORKFLOWS) {
    const runs = await listScheduleRuns(repository, workflow.file, token);
    findings.push(...evaluateSchedule({
      workflow: { ...workflow, repository },
      runs,
      now,
    }));
  }
} catch (error) {
  writeSummary("NOT DELIVERED: missed schedule alert", [
    `Reason: ${redact(error)}`,
  ]);
  process.exit(1);
}

if (findings.length === 0) {
  writeSummary("OK: scheduled workflows are current", [
    `Checked ${SCHEDULED_WORKFLOWS.map((workflow) => workflow.name).join(", ")}.`,
    "No missed or stale schedule was found.",
  ]);
  process.exit(0);
}

const delivered = [];
try {
  for (const finding of findings) {
    const result = await insertAlertEvent({
      repository,
      eventId: finding.eventId,
      kind: finding.kind,
      title: finding.title,
      summary: finding.summary,
      sourceRefType: "github_actions_schedule",
      sourceUrl: finding.sourceUrl,
      occurredAt: finding.occurredAt,
      metadata: {
        ...finding.metadata,
        repository,
        linearIssue: "KOL-6328",
        route: "rooms_os_alert_events",
        producer: "schedule-watchdog",
        issuesEnabled: false,
      },
    });
    delivered.push({ finding, result });
  }
} catch (error) {
  writeSummary("NOT DELIVERED: missed schedule alert", [
    `Reason: database error ${redact(error)}`,
    `Findings: ${findings.map((finding) => finding.eventId).join(", ")}`,
  ]);
  process.exit(1);
}

writeSummary("DELIVERED: missed or stale schedule alert", [
  ...delivered.map(({ finding, result }) => (
    `${finding.kind} ${finding.eventId} alert ${result.alertId}${result.deduped ? " (deduped)" : ""}`
  )),
  "",
  "Route: public.rooms_os_alert_events. Reader: public.rooms_os_alert_feed_v.",
]);
