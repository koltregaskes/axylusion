// Current axylusion schedules on main. GitHub often starts these hours after
// the cron time, so each slot has a late deadline taken from recent delayed runs.
export const SCHEDULED_WORKFLOWS = [
  {
    name: "Validate Site",
    file: "validate-site.yml",
    staleAfterHours: 18,
    slots: [
      { hour: 6, minute: 15, deadlineHours: 12 },
      { hour: 18, minute: 15, deadlineHours: 12 },
    ],
  },
  {
    name: "Central news RSS freshness",
    file: "routed-feed-freshness.yml",
    staleAfterHours: 30,
    slots: [
      { hour: 6, minute: 30, deadlineHour: 23, deadlineMinute: 0 },
    ],
  },
];

function utcDate(year, month, day, hour, minute) {
  return new Date(Date.UTC(year, month, day, hour, minute, 0, 0));
}

export function slotStartOnDay(day, slot) {
  return utcDate(day.getUTCFullYear(), day.getUTCMonth(), day.getUTCDate(), slot.hour, slot.minute);
}

export function slotDeadline(slotStart, slot) {
  if (typeof slot.deadlineHours === "number") {
    return new Date(slotStart.getTime() + slot.deadlineHours * 60 * 60 * 1000);
  }
  const deadline = utcDate(
    slotStart.getUTCFullYear(),
    slotStart.getUTCMonth(),
    slotStart.getUTCDate(),
    slot.deadlineHour,
    slot.deadlineMinute,
  );
  if (deadline.getTime() <= slotStart.getTime()) {
    deadline.setUTCDate(deadline.getUTCDate() + 1);
  }
  return deadline;
}

export function latestDueSlot(now, slot) {
  const todayStart = slotStartOnDay(now, slot);
  const candidates = [todayStart, new Date(todayStart.getTime() - 24 * 60 * 60 * 1000)];
  for (const start of candidates) {
    if (now.getTime() >= slotDeadline(start, slot).getTime()) {
      return { start, deadline: slotDeadline(start, slot) };
    }
  }
  return null;
}

export function nextSlotStartAfter(workflow, start) {
  const starts = [];
  for (const slot of workflow.slots) {
    const sameDay = slotStartOnDay(start, slot);
    starts.push(sameDay, new Date(sameDay.getTime() + 24 * 60 * 60 * 1000));
  }
  return starts
    .filter((candidate) => candidate.getTime() > start.getTime())
    .sort((a, b) => a.getTime() - b.getTime())[0];
}

export function evaluateSchedule({ workflow, runs, now }) {
  const findings = [];
  const scheduled = [...runs]
    .filter((run) => run && run.event === "schedule")
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
  const latest = scheduled[0] || null;
  const latestAt = latest ? Date.parse(latest.created_at) : NaN;

  if (!latest || Number.isNaN(latestAt) || now.getTime() - latestAt > workflow.staleAfterHours * 60 * 60 * 1000) {
    const day = now.toISOString().slice(0, 10);
    findings.push({
      kind: "schedule_stale",
      eventId: `schedule-stale:${workflow.file}:${day}`,
      title: `${workflow.name} schedule is stale`,
      occurredAt: (latest && latest.created_at) || now.toISOString(),
      sourceUrl: latest?.html_url || `https://github.com/${workflow.repository || ""}/actions/workflows/${workflow.file}`,
      summary: latest
        ? `${workflow.name} has no scheduled run since ${latest.created_at}.`
        : `${workflow.name} has no scheduled run on record.`,
      metadata: {
        workflow: workflow.name,
        workflowFile: workflow.file,
        staleAfterHours: workflow.staleAfterHours,
        latestScheduleRunId: latest ? String(latest.id) : "",
        latestScheduleCreatedAt: latest?.created_at || "",
      },
    });
  }

  for (const slot of workflow.slots) {
    const due = latestDueSlot(now, slot);
    if (!due) continue;
    const nextStart = nextSlotStartAfter(workflow, due.start);
    const matched = scheduled.find((run) => {
      const created = Date.parse(run.created_at);
      return created >= due.start.getTime() && created < nextStart.getTime();
    });
    if (!matched) {
      const slotId = due.start.toISOString().slice(0, 16);
      findings.push({
        kind: "schedule_missed",
        eventId: `schedule-missed:${workflow.file}:${slotId}`,
        title: `${workflow.name} missed its ${slotId} UTC schedule`,
        occurredAt: due.deadline.toISOString(),
        sourceUrl: `https://github.com/${workflow.repository || ""}/actions/workflows/${workflow.file}`,
        summary: `${workflow.name} had no scheduled run between ${due.start.toISOString()} and ${due.deadline.toISOString()}.`,
        metadata: {
          workflow: workflow.name,
          workflowFile: workflow.file,
          slotStart: due.start.toISOString(),
          deadline: due.deadline.toISOString(),
        },
      });
    }
  }

  return findings;
}
