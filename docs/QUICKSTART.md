# Quickstart / 本地演示

Use Linux and Python 3.12. Reuse an environment or create a conda environment:

```bash
conda create -n so101-studio python=3.12
conda activate so101-studio
python -m pip install -r requirements-demo.txt
bash scripts/start_studio.sh
```

Open http://127.0.0.1:8765. Ctrl+C stops the backend. Choose another port with
`bash scripts/start_studio.sh --port 8766`. Override the interpreter with
`SO101_PYTHON=/path/to/python` if desired.

1. **采集：** 默认演示设备；启用页面控制后轻点 A/D 或 −/+，观察示意与曲线。Esc 停止。
2. **审核：** 载入自动生成的 `studio_demo`，播放、逐帧、添加区间/事件/目标框并保存标注。
3. **推理回放：** 使用同一演示目录，选择离线分析，查看合成 policy/command/state 信号。
4. **真实设备：** 先阅读 INTEGRATION.md；演示模式不代表已连接机械臂。

| Ignored local path | Purpose |
| --- | --- |
| `vla_workbench/config.json` | Your copy of `configs/studio.example.json` |
| `vla_workbench/data/demo/studio_demo/` | Automatically generated synthetic fixture |
| `vla_workbench/data/annotations/` | Review sidecars |
| `vla_workbench/data/raw/`, `clean/`, `inference/` | Your own recordings/exports |
| `vla_workbench/data/models/` | Optional local model discovery root |

The sample is a v3 reader fixture, not a trainable demonstration or verified
policy rollout. Recording and actual export additionally need a compatible
native LeRobot writer. The export planner can be explored without that writer.

Your configuration is never silently overwritten. Restart after backend/config
changes and use Ctrl+Shift+R for frontend changes. Camera keys are `global` and
`wrist`; swapping screen cards does not rename dataset fields.
