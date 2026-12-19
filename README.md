# VRAM Lab

I measure how local AI workloads use compute, memory and storage. I build small experiments on consumer hardware, record the failure cases and publish the data behind each comparison.

[All reports](https://vramlab.com/) · [Check the numbers](#check-the-numbers) · [Review the code](#review-the-code)

## Why did a model with all 29 layers on the GPU process prompts so slowly?

On an RTX 5060 Ti 8 GB, llama.cpp reported CUDA buffers for both mixed KV cache runs. To find out where Flash Attention actually ran, I traced scheduler assignments separately from the timed benchmark.

| KV cache (K/V) | All-quants | Backend¹ | Prompt tokens/s² | KV buffer |
| --- | --- | --- | ---: | ---: |
| q8_0/q8_0 · control | Off | CUDA | 11,435.4 | 238 MiB |
| q8_0/q4_0 · mixed | Off | CPU | 132.415 | 182 MiB |
| q8_0/q4_0 · mixed | On | CUDA | 11,412 | 182 MiB |

¹ All 280 assignments per configuration in a separate 64-token trace.<br>
² Median of three 4,096-token synthetic prompt runs on WSL2 with Qwen3 1.7B Q4_K_M and llama.cpp `f280b2698`.

Enabling `GGML_CUDA_FA_ALL_QUANTS` brought mixed-cache prompt processing back to the control's range. With the mixed cache, the enabled build processed the prompt **86.18×** as fast as the default build. Compared with the symmetric control, the mixed cache used **23.5% less KV buffer space**. These measurements cover prompt processing and KV allocation. I did not evaluate model quality.

[Experiment and build costs](https://vramlab.com/posts/llama-cpp-mixed-kv-cache-rtx-5060-ti/) · [Scheduler counts and individual samples](https://github.com/ljk5998/vramlab/blob/main/static/logs/llama-cpp-mixed-kv-cache-rtx-5060-ti-20260825.txt#L52-L72)

## Does streaming read the same bytes again in a new process?

I ran 60 fresh Python processes to study Hugging Face Datasets on WSL2. For the 24 local HTTP runs below, I checked that each process returned the same first 1,000 rows in the same order. The second process reused the first process's application cache. Each cell is the median of three runs.

| Completed GET bodies | Empty cache | Reused cache |
| --- | ---: | ---: |
| CSV · normal | 74.66 MiB | 0 MiB |
| CSV · streaming | 5.25 MiB | 5.25 MiB |
| Parquet · normal | 56.18 MiB | 0 MiB |
| Parquet · streaming | 36.02 MiB | 36.02 MiB |

Streaming avoided materializing the full dataset, but the next process requested the data again. The local server counted only completed GET bodies. Even when this count was zero, the logs still showed HEAD requests and aborted GETs.

[Experiment and iterator cleanup](https://vramlab.com/posts/hf-datasets-streaming-cache-wsl2/) · [CSV](https://github.com/ljk5998/vramlab/blob/main/static/data/hf-streaming-20261002.csv) · [Run records](https://vramlab.com/data/hf-streaming-20261002-records.zip) · [Reproduction toolkit](https://vramlab.com/data/hf-streaming-toolkit-20261002.zip)

## Check the numbers

From the repository root, run the [offline check](scripts/verify_results.py) with Python 3.12.

```bash
python scripts/verify_results.py
```

The script recalculates the three prompt medians, checks the recorded scheduler counts and compares the 60 CSV rows with the published process records. It totals completed and aborted GET bodies separately for all 48 HTTP runs. It needs no GPU, model weights or network access. The reports above describe how to repeat the measurements.

## Review the code

The [streaming experiment](experiments/hf-streaming-20261002/) contains the same files as the published toolkit ZIP. For a full rerun, follow the [WSL setup and measurement steps](https://vramlab.com/posts/hf-datasets-streaming-cache-wsl2/#reproduce-in-a-fresh-wsl-lab).

- [HTTP range server](experiments/hf-streaming-20261002/scripts/range_server.py) — I tracked which byte ranges the client requested and how many bytes the server wrote before each connection closed.
- [Process isolation](experiments/hf-streaming-20261002/scripts/run_matrix.py) — Each pair starts with fresh application directories and reuses them in a second Python process.
- [Iterator cleanup](experiments/hf-streaming-20261002/scripts/probe.py) — My first Parquet probe returned the right rows but hung on exit. I closed the iterator explicitly and checked process termination.
- [Row validation](experiments/hf-streaming-20261002/scripts/validate_results.py) — I decoded the input files and cached Arrow data independently to check row order and contents.

The [offline tests](tests/test_verify_results.py) check for altered measurements and compare the tracked toolkit files with the ZIP.

### Related work

- [Cache isolation](https://github.com/ljk5998/vramlab/blob/main/static/code/hf-datasets-cache/run_matrix.py) — A separate cache-location experiment runs each condition in a fresh process and records failures and timeouts.
- [Search recovery tests](https://github.com/ljk5998/vramlab/blob/main/scripts/check_search_runtime.cjs) — I test how the report search handles failed requests and retries before deployment.

## When I stopped a run

I [stopped a Qwen3-8B context test](https://vramlab.com/posts/qwen3-8b-context-wsl2-host-ram-stop/) when available host RAM fell below 2 GiB. I kept six exploratory observations separate from the planned primary trials. None of the primary trials met the final validation criteria.

## Site implementation

Hugo builds the site with the custom VRAM Lab theme (`themes/LabDraft`) and selected resources from the pinned PaperMod submodule. GitHub Actions builds the production site for GitHub Pages.

<details>
<summary>Site setup, publishing and maintenance</summary>

## Working memory

Before changing content or navigation, read [AGENTS.md](AGENTS.md),
[PROJECT_MEMORY.md](PROJECT_MEMORY.md),
[the navigation and release rules](docs/SITE_NAVIGATION.md), then
[WRITING_STYLE.md](WRITING_STYLE.md). The shared structure release ID is
`nav-2026-10-07`. These documents record the connection policy; actual validation,
commit and deployment results must be confirmed from current records.

Private experiment evidence and operating records belong in the separate memory
repository. Keep private account details, spreadsheet addresses, credentials and
raw search queries out of this public repository's memory files.

## Canonical source and deployment

- Repository: <https://github.com/ljk5998/vramlab>
- Live site: <https://vramlab.com/>
- Active local checkout: the `vramlab-main` directory.
- Deployment branch: `main`; GitHub Actions builds the published site from committed source.
- Experiment designs, private raw logs, and review records live separately in the sibling `vramlab_memory_backup-main/experiments` directory.

The older `vramlab-publish-20260824` directory and memory backups are historical material, not parallel publishing checkouts. Before editing or publishing, verify this checkout's remote, branch, and working tree:

```bash
git remote -v
git status --short --branch
git log -1 --oneline
git fetch origin
git log --oneline HEAD..origin/main
```

Preserve unrelated changes and stage reviewed paths explicitly. Do not upload a local `public/` preview: it can contain drafts or localhost URLs. The Pages workflow produces a fresh production build.

## Local setup and preview

Use Hugo **0.164.0 extended**, matching `.github/workflows/hugo.yaml`, and initialize the pinned theme:

```bash
git submodule update --init --recursive
hugo version
hugo server -D
```

The preview is at `http://localhost:1313/`. `-D` includes drafts; a production build does not.

The approved redesign is enabled by the normal build and Pages workflow.
For a visibly marked, non-indexable review preview, run
`hugo server --config hugo.yaml,hugo.draft.yaml`. See
[Design study 01](design/README.md) and the
[production promotion record](design/PRODUCTION.md) for scope and validation.

```bash
hugo --minify --baseURL "https://vramlab.com/"
```

## New reports

Read the working memory above before designing an experiment or writing a report.

```bash
hugo new content posts/my-post-slug.md
```

Keep the new report as a draft during measurement and review. Freeze the experiment inputs, retain failed attempts, compare claims with raw evidence, and execute reader-facing commands in a fresh test environment. Publish only sanitized logs and assets under `static/`.

The filename normally determines the URL. Where an existing report has an explicit `slug`, preserve that published URL. URL changes require a redirect through `aliases`.

Set `primaryHub` and `relatedReading` using actual Hugo content references, and
link the report from an appropriate existing guide. The archetype includes the
fields; [SITE_NAVIGATION.md](docs/SITE_NAVIGATION.md) defines allowed targets,
reasons and the 0–2 related-reading limit. An empty list is valid when no direct
next report exists. The homepage latest list updates from published dates.

For publication, run the content checks and production build, inspect desktop/mobile rendering, verify links and public artifacts, then commit only the reviewed files and push `main`. Confirm both Checks and the Pages deployment, followed by the live article, log, feed, and sitemap.

```bash
python scripts/lint_content.py
hugo --minify --baseURL "https://vramlab.com/"
python scripts/check_production.py public
python scripts/check_navigation.py public --report .draft-checks/navigation-result.json
```

For the original navigation release, the one-time comparison used `--baseline HEAD` with the navigation
check before committing to compare the nine report bodies and their metadata
with the starting revision. CI omits that one-time baseline
gate so later evidence-based article corrections remain possible. Static checks
and actual reader tasks have separate scopes; record browser and viewport limits
explicitly.

## Navigation and search policy

- `/start-here/` routes readers by symptom.
- `/fixes/` curates storage, cache, and environment recovery reports.
- `/compatibility/` distinguishes device detection, completed operations, and backend selection.
- `/benchmarks/` explains what each published measurement covers.
- Main navigation comes from `hugo.yaml`'s `menu.main`; it labels `/benchmarks/` as Measurements and includes All reports.
- `/posts/` remains the chronological archive; the homepage list and RSS feed contain posts only.
- `/search/` remains available for readers but has `noindex, follow` and is excluded from the sitemap.
- Generated tag/category archives, including empty categories, use the same noindex/sitemap policy through the site cascade. They are not blocked in `robots.txt`.

Curated pages and reports remain indexable. Add a new report to the relevant hub after its URL and content are final. A planned tool does not receive a navigation entry until it exists.

## Project layout

```text
AGENTS.md                        Agent entry rules and protected environments
PROJECT_MEMORY.md                Current structure and operating boundaries
docs/SITE_NAVIGATION.md           Connection metadata, publishing and validation
hugo.yaml                         Site settings, homepage, navigation, SEO cascade
content/posts/                    Experiment reports
content/start-here.md              Symptom-based reading route
content/{fixes,compatibility,benchmarks}.md
content/{about,contact,privacy-policy,search}.md
archetypes/posts.md                New report template
themes/LabDraft/                  Active design, local Three.js, generated Archify HTML
hugo.draft.yaml                   Optional non-indexable review mode
assets/css/extended/custom.css    Legacy PaperMod-only styling
layouts/_partials/               Shared SEO/analytics and legacy theme overrides
themes/PaperMod/                   Pinned submodule; do not edit in place
static/logs/                      Sanitized public evidence
.github/workflows/                 Content checks and Pages deployment
scripts/check_navigation.py        Source/build navigation contract checks
scripts/verify_results.py          Offline measurement checks
tests/test_verify_results.py       Regression tests and toolkit comparison
experiments/hf-streaming-20261002/  Source mirror of the published toolkit ZIP
static/CNAME                      Custom domain
```

The active theme's `baseof.html` owns head markup, indexing rules and preview
isolation. It reuses shared Open Graph, X cards, structured data, and analytics
partials. The old local `head.html` remains as a PaperMod fallback. The `rss.xml`
override limits the home feed to reports. The structured-data override emits
`BlogPosting` only for reports; navigation and information pages retain
breadcrumbs. Compare shared partials when updating PaperMod.

The current site and Datasets report social cards are generated by `scripts/generate_social_cards.py` using Pillow and Segoe UI/Consolas fonts. The PNG outputs are committed, so building the site does not require Pillow or those fonts. Older report cards remain unchanged.

## Hosting

GitHub repository settings must use **Pages → Build and deployment → GitHub Actions**, with custom domain `vramlab.com` and HTTPS enabled. The existing Cloudflare DNS points the apex to GitHub Pages and `www` to the GitHub Pages host. Hosting configuration is separate from article publication.

</details>
