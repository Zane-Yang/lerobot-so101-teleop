# Publishing

Inside your clone, review the changed files before staging:

```bash
git status --short
git pull --ff-only
git switch -c update/studio-showcase
git add README.md README.zh-CN.md vla_workbench configs extensions tools scripts docs showcase tests .github .gitignore requirements-demo.txt requirements-extra.txt LICENSE NOTICE
git diff --cached --stat
git diff --cached
git commit -m "Publish SO101 VLA Studio showcase and local demo"
git push -u origin update/studio-showcase
```

Open a pull request and merge it, or push your reviewed commit to `main` when
appropriate. Do not force-push over remote changes. For an agent-created release
worktree, run these commands inside that worktree, not the laboratory folder.

Do not stage local configs, calibration, recordings, weights, experiment output,
backups or caches. The presentation screenshots are fresh synthetic UI demos.
Avoid uploading the whole workspace with `git add .`.

## GitHub Pages

1. Repository **Settings → Pages → Build and deployment**: choose **GitHub Actions**.
2. **Actions → Deploy Studio showcase → Run workflow**, select `main`.
3. On success: `https://zane-yang.github.io/lerobot-so101-teleop/`.

Only `showcase/` is deployed; the Python controller is not hosted there. This
workflow is manual so a repository without Pages enabled does not get a failing
deploy on every push. The presentation also works by opening its HTML locally.

## Checks

```bash
python -m unittest discover -s tests -v
node --check showcase/app.js
node --check vla_workbench/static/app.js
```

Hardware/training compatibility is a separate effort; demo checks do not certify
calibration, arbitrary LeRobot revisions or physical task success.
