# Publishing

Inside your clone, review the changed files before staging:

```bash
git status --short
git pull --ff-only
git switch -c update/studio-showcase
git add README.md README.zh-CN.md vla_workbench configs extensions tools scripts docs showcase tests .github .gitignore requirements-demo.txt requirements-extra.txt LICENSE NOTICE media/duck-rollout.gif
git diff --cached --stat
git diff --cached
git commit -m "Publish SO101 VLA Studio showcase and local demo"
git push -u origin update/studio-showcase
```

Open a pull request and merge it, or push your reviewed commit to `main` when
appropriate. Do not force-push over remote changes. For an agent-created release
worktree, run these commands inside that worktree, not the laboratory folder.

Do not stage local configs, calibration, weights, unrelated recordings, experiment
output, backups or caches. The only authorized public run lives in
`showcase/recordings/rollout_20261128_133107_214ae2/`; its README GIF is in `media/`.
Review and inference screenshots use that run. The older capture screenshot is synthetic.
Avoid uploading the whole workspace with `git add .`.

## GitHub Pages

1. Repository **Settings → Pages → Build and deployment**: choose **GitHub Actions**.
2. **Actions → Deploy Studio showcase → Run workflow**, select `main`.
3. On success: `https://zane-yang.github.io/lerobot-so101-teleop/`.

The workflow runs `python tools/build_showcase.py` and deploys `.site/`: the same
local workbench frontend plus static data transport and the authorized recording.
The Python controller is not hosted. Pushes to main trigger deployment automatically. Use the manual workflow to retry. Do not add a second Pages template workflow.
See PUBLIC_REPLAY.md to preview locally over HTTP.

## Checks

```bash
python -m unittest discover -s tests -v
node --check showcase/public.js
node --check vla_workbench/static/app.js
```

Hardware/training compatibility is a separate effort; demo checks do not certify
calibration, arbitrary LeRobot revisions or physical task success.
