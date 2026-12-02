# hiringcafe-cli

Zero-dependency Bun CLI for searching and inspecting live job postings on **HiringCafe** (`https://hiring.cafe` / `https://hiringcafe.com`).

## How it works

1. **Search (`POST https://hiringcafe.com/api/mcp`)**: Calls HiringCafe's official public Model Context Protocol (MCP) JSON-RPC 2.0 endpoint (`search_jobs`), which indexes millions of openings directly from employer ATS career pages (Greenhouse, Ashby, Lever, Workday, etc.).
2. **Detail (`GET https://hiringcafe.com/job/<id>`)**: Extracts `<script id="__NEXT_DATA__">` (`props.pageProps.job`) for the complete HTML job description, structured `v5_processed_job_data`, and the direct employer ATS `apply_url` (with automatic fallback to `POST https://hiringcafe.com/api/mcp` `get_job_details`).
3. **No external dependencies or Cloudflare bypass proxies needed**: While `curl` (OpenSSL TLS fingerprint) can trigger a Cloudflare challenge on HTML routes, `bun`'s native `fetch` (BoringSSL TLS stack) with the honest `Mozilla/5.0 (compatible; hiringcafe-cli/1.0)` User-Agent succeeds directly on both `/api/mcp` and `/job/<id>`.

## Usage

```bash
# Install dev types and typecheck
bun install && bun run typecheck

# Search remote Ruby on Rails jobs
bun run src/cli.ts search -q "Ruby on Rails" --workplace remote --jobage 14 --format table

# Search Software Engineer jobs in Argentina
bun run src/cli.ts search -q "Software Engineer" -l "Argentina" --format table

# Fetch full job details
bun run src/cli.ts detail 128a54ilqcj0qf9a --format plain

# Run tests
bun run test
```
