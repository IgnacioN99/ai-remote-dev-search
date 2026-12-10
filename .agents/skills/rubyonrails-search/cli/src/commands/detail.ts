import { extractId, getJson, toDetail, writeError, type JobDetail, type RorJob } from "../helpers.js"

export interface DetailOpts {
  id: string
  format: "json" | "plain"
}

function renderPlain(job: JobDetail): string {
  return [
    job.title,
    `${job.company ?? "-"} · ${job.location ?? "-"}${job.arrangement ? ` (${job.arrangement})` : ""}`,
    job.date ? `Posted: ${job.date}` : "",
    [job.type, job.level].filter(Boolean).length ? `Type: ${[job.type, job.level].filter(Boolean).join(" · ")}` : "",
    job.salary ? `Salary: ${job.salary}${job.salary_currency ? ` ${job.salary_currency}` : ""}${job.salary_period ? ` (${job.salary_period})` : ""}` : "",
    "",
    job.description || "(no description)",
    "",
    job.apply_url ? `Apply: ${job.apply_url}` : job.apply_email ? `Apply by email: ${job.apply_email}` : "",
    `URL: ${job.url}`,
    `ID: ${job.id}`,
  ]
    .filter((l, i, a) => l !== "" || (i > 0 && a[i - 1] !== ""))
    .join("\n")
}

export async function runDetail(opts: DetailOpts): Promise<number> {
  const id = extractId(opts.id)
  if (!id) {
    writeError(`Could not parse a job id from "${opts.id}" (expected a number, "<id>-<slug>" or a job URL)`, "BAD_ID")
    return 1
  }
  try {
    const job = await getJson<RorJob>(`/jobs/${id}.json`)
    if (!job || typeof job !== "object" || (job as { error?: string }).error || job.id === undefined) {
      writeError(`Job "${opts.id}" not found (it may have expired or been removed)`, "NOT_FOUND")
      return 1
    }
    const detail = toDetail(job)
    process.stdout.write((opts.format === "plain" ? renderPlain(detail) : JSON.stringify(detail, null, 2)) + "\n")
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "DETAIL_FAILED")
    return 1
  }
}
