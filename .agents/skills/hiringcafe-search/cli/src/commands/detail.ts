import {
  JOB_PAGE_URL,
  callMcpTool,
  htmlFetch,
  normalizeId,
  parseJobDetailFromHtml,
  parseJobDetailFromMcpMarkdown,
  writeError,
  type JobDetail,
} from "../helpers.js"

export interface DetailOpts {
  id: string
  format: "json" | "plain"
}

export async function runDetail(opts: DetailOpts): Promise<number> {
  const norm = normalizeId(opts.id)
  if (!norm) {
    writeError(`Could not parse a HiringCafe job ID from "${opts.id}"`, "BAD_ID")
    return 1
  }

  try {
    let job: JobDetail | null = null

    // Primary: fetch `/job/<slugOrId>` and extract `__NEXT_DATA__.props.pageProps.job`
    const html = await htmlFetch(`${JOB_PAGE_URL}/${encodeURIComponent(norm.slugOrId)}`)
    if (html) {
      job = parseJobDetailFromHtml(html, norm.reqId)
    }

    // Fallback: call MCP `get_job_details` with the 16-char requisition ID
    if (!job) {
      const mcpRes = await callMcpTool("get_job_details", { job_id: norm.reqId }).catch(() => undefined)
      const md = mcpRes?.content?.[0]?.text || ""
      if (md) {
        job = parseJobDetailFromMcpMarkdown(md, norm.reqId)
      }
    }

    if (!job) {
      writeError("Job not found", "NOT_FOUND")
      return 1
    }

    if (opts.format === "plain") {
      const lines = [
        job.title,
        `${job.company || "—"} · ${job.location || "—"}${job.date ? ` · ${job.date}` : ""}`,
        "",
        job.compensation ? `Compensation: ${job.compensation}` : "",
        job.employmentType ? `Employment: ${job.employmentType}` : "",
        job.seniority ? `Seniority: ${job.seniority}` : "",
        job.roleType ? `Role type: ${job.roleType}` : "",
        job.category ? `Category: ${job.category}` : "",
        job.yearsExperience !== null ? `Min YOE: ${job.yearsExperience}` : "",
        job.technicalTools.length > 0 ? `Tools: ${job.technicalTools.join(", ")}` : "",
        job.workplaceCountries.length > 0 ? `Countries: ${job.workplaceCountries.join(", ")}` : "",
        job.workplaceContinents.length > 0 ? `Continents: ${job.workplaceContinents.join(", ")}` : "",
        job.languageRequirements.length > 0 ? `Languages: ${job.languageRequirements.join(", ")}` : "",
        `Status: ${job.isActive ? "ACTIVE" : "CLOSED / EXPIRED"}`,
        "",
        job.requirementsSummary ? `Summary: ${job.requirementsSummary}\n` : "",
        job.description || "(no description)",
        "",
        `URL: ${job.url}`,
        job.applyUrl ? `Apply URL: ${job.applyUrl}` : "",
      ].filter((l) => l !== "")
      process.stdout.write(lines.join("\n") + "\n")
    } else {
      process.stdout.write(JSON.stringify(job, null, 2) + "\n")
    }
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "DETAIL_FAILED")
    return 1
  }
}
