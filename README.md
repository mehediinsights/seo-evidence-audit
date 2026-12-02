# SEO Evidence Audit v0.2.1

A dependency-free Python CLI for repeatable technical SEO checks on authorized local HTML snapshots and optional, separately captured HTTP observations. It reports check-level evidence rather than an invented SEO score. Python 3.10+ (target compatibility); no accounts, API keys or network calls. Suitable for deployment QA and reproducible before/after comparisons.

## Quick start

```sh
python3 audit.py --root examples --manifest examples/manifest.csv --sitemap examples/sitemap.xml --http-evidence examples/http-evidence.json --output report.json --csv-output report.csv
python3 -m unittest discover -s tests -v
```

The supplied example is synthetic (`example.test`), not a live or customer audit. Existing reports are never overwritten. Choose unused output paths for each run. Exit code: 0 no review/error, 1 review candidates, 2 invalid input/read error. Local testing on macOS is not proof of compatibility on every version; the included CI matrix has not yet run on GitHub.

## Inputs

- Manifest CSV: `url,file`, one expected canonical URL per row. Use local UTF-8 HTML files beneath the supplied root. Maximum 1,000 pages, 10 MiB per HTML/XML/HTTP JSON input. Use a trusted manifest and files from websites you may inspect.
- Optional URL sitemap XML (not a sitemap index). DTD/entity declarations rejected.
- Optional HTTP observations JSON: `format` must be `seo-evidence-http-v1`, with an `observations` array. Each record includes `url`, `final_url`, `status` (final response status), `observed_at` (ISO timestamp with timezone), `redirects` (ordered `{url,status,target}` hops), and `headers` (name to list of values). Include `"x-robots-tag": []` only if you actually checked the header and confirmed absence. An omitted header is unknown. Capture observations independently using a permitted, rate-limited workflow. Do not include cookies, credentials, authorization headers or personal data. For comparable results, use the same URL, user-agent, device and capture window as the HTML snapshot. The CLI cannot authenticate observation provenance or establish that HTML and HTTP evidence came from the same response.

## Checks

- Title, description, H1 presence/count, declared canonical, selected HTML meta robots, JSON-LD syntax, ALT attribute presence, optional sitemap membership and duplicate titles/descriptions in the sample.
- Captured final HTTP status, direct-vs-redirect resolution, X-Robots-Tag directives and internal links with captured 404/410 or other non-200 statuses.
- Same-origin anchor coverage (scheme, host, port), including unobserved links. A URL that has no captured observation is **not** classified as broken. Fragment destinations are not checked. A redirected link with a captured final 200 is not classified as broken; review redirects separately.

## Outputs and interpretation

JSON and optional CSV (`url,rule,status,evidence_json`). PASS means the specific check passed, REVIEW requires human assessment, NA means unavailable/not applicable, ERROR means the check could not run. Intentional redirects, alternate canonicals and multiple H1s can be legitimate. Missing schema is not a failure. CSV values are quoted and potentially formula-like leading characters escaped. JSON preserves the evidence as data.

Use `examples/validation-register.csv` to record the business impact, proposed fix, owner, acceptance criteria and actual post-change evidence separately from automated checks.

## Scope and safety

No live crawler or automatic HTTP requests; no robots.txt evaluation, rendering, actual search index verification, schema.org semantic validation, performance measurement, accessibility conformance or AI recommendation prediction. HTML parsing is heuristic. Captured HTTP results can be stale, incomplete or user-agent dependent; they are not live verification. Never upload private HTML or confidential reports to a public repository. Run as a regular user. No ranking or citation guarantee.

## Release status

Local v0.2.1 release candidate. Unit tests, synthetic examples, CI workflow and MIT license included. Real-site validation completed on December 2, 2026 using the patched v0.2.0 working copy. See [validation summary](docs/real-site-validation.md). MIT-licensed; local release validation completed. Remote CI status is available in GitHub Actions after publication. No changes to existing website or repositories.
