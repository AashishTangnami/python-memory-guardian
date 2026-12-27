# Work on the documentation

The site uses Material for MkDocs. Its dependencies are separate from PMG, the VSIX and the Python package. Run these commands at the repository root with Python 3.13 and uv. They also work from a local branch before any changes are committed.

## Preview locally

```bash
uv run --no-project --with-requirements requirements-docs.txt mkdocs serve
```

Visit [localhost:8000](http://127.0.0.1:8000/). The server reloads after a Markdown edit. Restart it after you edit a hook. You can also use a virtual environment with `python -m pip install -r requirements-docs.txt` and run `python -m mkdocs serve`.

## Check a change

```bash
python scripts/check_docs.py
uv run --no-project --with-requirements requirements-docs.txt mkdocs build --strict
```

The first command checks the tutorial, CLI, editor settings and rule examples against the checkout. The strict build checks navigation, images, links, anchors and unmatched code fences. The result goes to `.validation/docs-site/`. Serve that directory with `python -m http.server 8000 --bind 127.0.0.1 --directory .validation/docs-site` to test the static files.

## Publish to GitHub Pages

1. In the repository, open [Settings → Pages](https://github.com/AashishTangnami/python-memory-guardian/settings/pages). Under **Build and deployment**, set **Source** to **GitHub Actions**. Do this once.
2. Merge the change into `main`. Pull requests and manual **Validate** runs check the site and skip publication.
3. Open [Actions → Validate](https://github.com/AashishTangnami/python-memory-guardian/actions/workflows/validate.yml) and select the push to `main`. The **documentation** job reads the Pages URL, builds the site and checks that `index.html` is present and nonempty. It uploads the contents of `.validation/docs-site/` as the `github-pages` artifact.
4. When **Publish documentation** succeeds, open the deployment URL from the run. Check the home page and follow a link to a guide.

If the URL returns 404, check the latest push to `main` for a successful **Publish documentation** job. If the job is absent, check that [the workflow](../../.github/workflows/validate.yml) on that commit includes it. If the job failed, review the deployment log and the Pages source, then rerun the failed workflow after correcting the issue.

The build uses `PMG_DOCS_SITE_URL` from GitHub Pages for the project path and canonical links. Leave it unset for local previews at `/`.

## Choose the right page

- Use a tutorial for a reproducible sequence. Give inputs, expected output and one next step.
- Use a guide for a task. Link to [command options](../reference/cli/index.md) and [VS Code settings](../reference/settings.md) for defaults and limits.
- For each new rule, add `reference/rules/<code>.md`, link it from the [index](../06-rules.md) and register it in [mkdocs.yml](../../mkdocs.yml). Include a reported Python example, an alternative, evidence and fix safety, a policy example and a reason the change might be unsafe.
- Keep field descriptions beside the [format reference](../reference/formats.md) and validate both schemas after a contract change.
- Keep detailed implementation links and diagrams in the [feature map](../feature-map.md). Keep the old guide indexes and their anchor IDs when moving sections.

## Shared files and links

[The build hook](../../scripts/docs_site.py) includes the root changelog and extension icon directly. Use relative links to Markdown sources and repository files. The build checks outside-site paths and points those links to GitHub on `main`. A source link to a change in a local branch can therefore differ until it reaches `main`.

The local plans and scratch notes stay out of the site. Search runs in the browser. Material loads Mermaid from `unpkg.com` on pages with diagrams. Without a connection the diagram source remains available. When reviewing those pages, check the diagrams in a browser as well as the surrounding Markdown.
