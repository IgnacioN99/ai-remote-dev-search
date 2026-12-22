import { fetchPage, parseDetail, parseJobRef, writeError, type JobDetail, type Source } from "../helpers.js"

export interface DetailOpts {
  id: string
  format: "json" | "plain"
}

function renderPlain(job: JobDetail): string {
  return [
    job.title,
    `${job.company ?? (job.source === "arc" ? "(client hidden, via Arc)" : "-")} · ${job.location}`,
    job.date ? `Posted: ${job.date}` : "",
    [job.type, job.level].filter(Boolean).length ? `Type: ${[job.type, job.level].filter(Boolean).join(" · ")}` : "",
    job.salary_text ? `Salary: ${job.salary_text}` : "",
    job.timezone ? `Time zone: ${job.timezone}${job.overlap_hours ? ` (${job.overlap_hours}h overlap)` : ""}` : "",
    job.tags.length ? `Tags: ${job.tags.join(", ")}` : "",
    "",
    job.description || "(no description)",
    "",
    job.apply_url ? `Apply: ${job.apply_url}` : "",
    `URL: ${job.url}`,
    `ID: ${job.id}`,
  ]
    .filter((l, i, a) => l !== "" || (i > 0 && a[i - 1] !== ""))
    .join("\n")
}

export async function runDetail(opts: DetailOpts): Promise<number> {
  const ref = parseJobRef(opts.id)
  if (!ref) {
    writeError(`Could not parse an Arc job id from "${opts.id}" (expected "<slug>-<key>" or an arc.dev/remote-jobs/details|j/... URL)`, "BAD_ID")
    return 1
  }
  try {
    // Arc-vetted jobs live under /details/, aggregated ones under /j/; the wrong namespace 404s or
    // redirects to the listing, so a bare id tries both.
    const sources: Source[] = ref.source ? [ref.source] : ["arc", "external"]
    for (const source of sources) {
      const res = await fetchPage(`/remote-jobs/${source === "arc" ? "details" : "j"}/${ref.id}`)
      if (!res.html) continue
      const detail = parseDetail(res.html, source)
      if (!detail) continue
      process.stdout.write((opts.format === "plain" ? renderPlain(detail) : JSON.stringify(detail, null, 2)) + "\n")
      return 0
    }
    writeError(`Job "${opts.id}" not found on Arc (it may have closed or been removed)`, "NOT_FOUND")
    return 1
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "DETAIL_FAILED")
    return 1
  }
}
