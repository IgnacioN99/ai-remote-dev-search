import { apiGet, extractSlug, numericSuffix, toResult, writeError, type ArbeitnowJob, type JobResult } from "../helpers.js"

export interface DetailOpts {
  id: string
  format: "json" | "plain"
}

const MAX_PAGES = 15

function renderPlain(job: JobResult): string {
  return [
    job.title,
    `${job.company ?? "—"} · ${job.location ?? "—"}${job.remote ? " (remote)" : ""}`,
    job.date ? `Posted: ${job.date}` : "",
    job.type ? `Type: ${job.type}` : "",
    job.tags.length > 0 ? `Tags: ${job.tags.join(", ")}` : "",
    "",
    job.description || "(no description)",
    "",
    `URL: ${job.url}`,
    `ID: ${job.id}`,
  ]
    .filter((l, i, a) => l !== "" || (i > 0 && a[i - 1] !== ""))
    .join("\n")
}

export async function runDetail(opts: DetailOpts): Promise<number> {
  const slug = extractSlug(opts.id)
  if (!slug) {
    writeError(`Could not parse a job id from "${opts.id}"`, "BAD_ID")
    return 1
  }
  const suffix = numericSuffix(slug)
  const isMatch = (j: ArbeitnowJob) => {
    const s = (j.slug || "").toLowerCase()
    return s === slug || (suffix !== null && numericSuffix(s) === suffix)
  }

  try {
    // The API has no single-job endpoint: scan the listing (newest first) until found.
    let found: ArbeitnowJob | undefined
    for (let p = 1; p <= MAX_PAGES && !found; p++) {
      const data = await apiGet({ page: p })
      const jobs = data?.data ?? []
      found = jobs.find(isMatch)
      if (!data?.links?.next || jobs.length === 0) break
    }
    if (!found) {
      writeError(
        `Job "${opts.id}" not found in the newest ${MAX_PAGES} API pages (it may have expired or been removed)`,
        "NOT_FOUND",
      )
      return 1
    }
    const result = toResult(found)
    process.stdout.write((opts.format === "plain" ? renderPlain(result) : JSON.stringify(result, null, 2)) + "\n")
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "DETAIL_FAILED")
    return 1
  }
}
