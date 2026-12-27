# Publish to PyPI

> **Publishing is on hold.** `.github/workflows/publish-python.yml` is in `.gitignore`, so it is not in the repository and a pushed tag uploads nothing. Before the first release, remove its line from `.gitignore` and commit the file. This section describes the workflow for that time.

`publish-python.yml` uploads the [pip package](python.md). It uses [trusted publishing](https://docs.pypi.org/trusted-publishers/): the index trusts this repository, the file name of the workflow and the environment of the job. There is no token to store or to renew.

| Start | Upload to | Job and environment |
|---|---|---|
| **Actions → Publish the Python package → Run workflow** | TestPyPI, as a rehearsal | `testpypi` |
| a pushed tag `v<version>`, for example `v1.11.1` | PyPI | `pypi` |

Both start with the `build` job. It runs [publish_check.py](../../scripts/ci/publish_check.py), which stops while `LICENSE` has its placeholder or when the tag is not `v` and the version of the package. Then it builds the wheel and the source package, checks that PyPI can show their page (`twine check --strict`), and runs [wheel_test.py](python.md#check-the-python-package) with `--with-lsp`. The upload job uploads the two files that this job built, and nothing else.

The workflow does not run the other tests. Tag a commit of `main` whose Validate run passed.

## Set up PyPI (one time)

1. Check that `LICENSE` names the copyright holder ([Replace the placeholders](releases.md#replace-the-placeholders-one-time)).
2. Make an account on **https://test.pypi.org** and one on **https://pypi.org**. They are separate. On each, open **Your account → Publishing** and add a pending publisher for GitHub:

    | Field | Value |
    |---|---|
    | PyPI project name | `python-memory-guardian` |
    | Owner | `AashishTangnami` |
    | Repository name | `python-memory-guardian` |
    | Workflow name | `publish-python.yml` |
    | Environment name | `testpypi` on TestPyPI, `pypi` on PyPI |

   A pending publisher does not reserve the name. The first upload makes the project, and until then another account can take the name.
3. In the GitHub repository, open **Settings → Environments** and make `testpypi` and `pypi`. For `pypi`, add yourself as a required reviewer: each upload then waits for your approval.

## Rehearse on TestPyPI

**Run workflow** shows only when the workflow file is on the default branch. You can then select another branch to run it on.

```bash
python -m venv /tmp/pmg-try && /tmp/pmg-try/bin/pip install --index-url https://test.pypi.org/simple/ python-memory-guardian
/tmp/pmg-try/bin/pmg --version
```

Look at `https://test.pypi.org/project/python-memory-guardian/`. The links of the page go to the tag of the version, so they do not work before the release. TestPyPI also keeps each version for ever: a second run for the same version stops at the upload with "File already exists".

## Release to PyPI

1. Do the [release steps](releases.md#release-steps) and merge them to `main`.
2. Tag that commit and push the tag:

   ```bash
   git tag v<version>
   git push origin v<version>
   ```

3. Approve the `pypi` job, if the environment has a reviewer.
4. Open `https://pypi.org/project/python-memory-guardian/`. In a new environment, run `pip install python-memory-guardian==<version>` and `pmg --version`.

An upload is permanent. You can yank a version or delete it, and its number stays used. To correct a release, publish the next patch version.

`npx vsce publish <version>` (method B) makes the same tag `v<version>` in your clone. Push it only when the pip package of that version is to go to PyPI.

The workflow names each action by the commit of a release, because the upload jobs can publish under the project's name. To update an action, take the commit of its new release tag.
