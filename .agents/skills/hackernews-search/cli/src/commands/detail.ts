import { API, jsonFetch, parseAd, parseItemId, writeError } from "../helpers.js"

export interface DetailOpts {
  id: string
  format: "json" | "plain"
}

export async function runDetail(opts: DetailOpts): Promise<number> {
  const id = parseItemId(opts.id)
  if (!id) {
    writeError(`"${opts.id}" is not a Hacker News item id or item URL`, "BAD_ID")
    return 1
  }
  try {
    const item = await jsonFetch<any>(`${API}/items/${id}`)
    const ad = item ? parseAd(item) : null
    if (!ad) {
      writeError(`item ${id} not found or has no text (deleted/dead comment?)`, "NOT_FOUND")
      return 1
    }
    if (opts.format === "plain") {
      process.stdout.write(
        `${ad.title || "(untitled)"} — ${ad.company || "—"}\n${ad.location || "—"} · ${ad.date || "—"}${ad.salary ? ` · ${ad.salary}` : ""}${ad.restriction ? ` · ⚠ ${ad.restriction}` : ""}\n${ad.url}\n\n${ad.text}\n`,
      )
    } else {
      process.stdout.write(JSON.stringify(ad, null, 2) + "\n")
    }
    return 0
  } catch (e) {
    writeError(e instanceof Error ? e.message : String(e), "DETAIL_FAILED")
    return 1
  }
}
