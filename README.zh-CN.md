![SO-101 VLA Lab · ACT and SmolVLA on a 6 GB laptop GPU](media/lab.svg)

<div align="center">

**[▶ 打开真机交互回放](https://zane-yang.github.io/lerobot-so101-teleop/)**　·　[English](README.md)　·　[LoRA 对照实验](experiments/)　·　[快速开始](docs/QUICKSTART.md)

</div>

我基于 LeRobot 搭建了 SO-101 双相机工作台，用它采集示范、微调策略，并在抓取失败时对照指令与实测轨迹。上图曲线来自下方录像同一时段的肩关节水平旋转轴。

<div align="center">
<a href="https://zane-yang.github.io/lerobot-so101-teleop/"><img src="media/duck-rollout.gif" width="800" alt="同一段 11 秒真机操作的全局和腕部视角"></a>
<br>
<sub>左侧全局相机　 /　 右侧腕部相机　　|　　SmolVLA · LoRA r16 · RTC　　|　　0–11 秒 · 原速</sub>
</div>

机械臂从笔袋取出玩具鸭，约 9 秒时在垫子上方松爪。[完整 40.23 秒记录](docs/PUBLIC_REPLAY.md)还包含重复动作和人工调整，进程最终异常退出。这是一次执行样例。

[完整全局视频](showcase/recordings/rollout_20261128_133107_214ae2/global.mp4) ·
[完整腕部视频](showcase/recordings/rollout_20261128_133107_214ae2/wrist.mp4)

## 从双相机示范到真机部署

| 01 · 采集 | 02 · 审核 | 03 · 训练 | 04 · 执行分析 |
| --- | --- | --- | --- |
| 4 个任务共 512 条原始示范 | 清洗前 182,015 帧双视角数据，30 Hz | 6 GB 显存下训练 ACT、微调 SmolVLA | 对照策略输出、发送目标与关节反馈 |
| [遥操作](extensions/teleoperators/) | [画面与时间戳检查](tools/audit_dataset_media.py) | [LoRA 配置](training/hat_lora.py) | [跟踪误差](evaluation/tracking.py) |

## 红帽双任务实验 · 提高语言 LoRA 的秩有帮助吗？

红帽在盖子和垫子之间双向搬运。实验中，仅将语言骨干 LoRA rank 从 32 增至 64，视觉、连接器与动作专家维持 32。最后五个共有验证点中，放回任务平均损失从 0.21643 降至 0.21116，取出任务基本不变。每组仅一次训练，尚不能据此判断真机成功率或指令理解能力。

![各模块 LoRA 秩与全量训练的投影层](media/adapters.svg)

![分任务验证损失](experiments/hat.png)

[实验设计与局限](experiments/) · [分模块 LoRA](training/hat_lora.py) · [分任务验证](evaluation/task_loss_metrics.py)

**机械臂有没有跟上目标？** 在仓库根目录运行 `python evaluation/tracking.py --lag 1`，直接用公开鸭子记录计算六个通道的指令与观测误差。无需模型、GPU 或硬件。[查看计算方法](evaluation/tracking.py)

## VLA Studio 工作台

基于 Hugging Face LeRobot 开发遥操作适配、数据审核和真机执行分析工具。ACT、SmolVLA 和 RTC 来自上游。在线版使用真实录像，支持逐帧、曲线联动和浏览器标注。采集与模型执行需要本地服务。[公开记录说明](docs/PUBLIC_REPLAY.md)

[![VLA Studio · 交互回放](showcase/assets/studio-replay.png)](https://zane-yang.github.io/lerobot-so101-teleop/)

| 工作区 | 功能 |
| --- | --- |
| **采集控制台** | global/wrist 双相机、主臂输入、关节步进、快捷录制与追加 episode、关节曲线和设备设置 |
| **数据审核室** | 图像/曲线联动、任务与质量分开标注、子任务/阶段区间、事件、单帧目标框、裁剪导出规划 |
| **推理回放室** | 本地模型选择、任务指令、独占推理进程、在线监看、策略目标/发送目标/观测反馈对比 |

| 审核与标注 | 推理执行分析 |
| --- | --- |
| ![数据审核](showcase/assets/studio-review.png) | ![推理曲线对比](showcase/assets/studio-inference.png) |

*审核与推理截图使用上方同一条真实记录；截图不代表总体任务成功率。*

## 启动本地演示

初始演示支持 Linux、Python 3.12。无需机械臂、GPU、模型权重、npm 或云服务。

```bash
git clone https://github.com/Zane-Yang/lerobot-so101-teleop.git
cd lerobot-so101-teleop
conda create -n so101-studio python=3.12
conda activate so101-studio
python -m pip install -r requirements-demo.txt
bash scripts/start_studio.sh
```

打开 **http://127.0.0.1:8765**，终端 Ctrl+C 关闭。
已有环境可用 `SO101_PYTHON=/path/to/python bash scripts/start_studio.sh`。
首次启动会复制公共配置，并在忽略目录中生成回放样例；不会自动连接设备。

默认演示支持关节示意控制、数据回放和标注。实际录制/导出、真机、模型推理和 TCP
仍需兼容的 LeRobot 接口及额外集成。本次是**工程展示版**，没有完成完整的一键硬件
安装及跨版本适配；具体状态见 [INTEGRATION.md](docs/INTEGRATION.md)。

## 数据与训练工具

- `tools/audit_dataset_media.py`：检查数据行、时间戳、视频帧和画面异常，源数据只读。
- `tools/audit_dataset_focus.py`：采样锐度辅助人工判断，不按分数自动删数据。
- `tools/train_policy.py`：预览 ACT / SmolVLA 动作专家训练命令；只有加 `--execute` 才训练。
- `extensions/teleoperators/`：键盘、手柄 CLI 遥操作集成源码快照。
- `extensions/rollout/trace.py`：记录物理单位下的目标、发送指令和反馈，辅助网页分析。

本次公开一条可交互回放和汇总验证指标。训练数据集、模型权重及运行日志保留在本地。

## 早期真实机械臂演示

保留仓库此前已公开的 ACT 抓糖果入盖子视频作为项目起点。
它不代表新版工作台、双任务策略或语言理解能力的成功率统计。

[![播放早期 SO101 ACT 真机演示](showcase/assets/legacy-video.svg)](media/demo.mp4)

## 文件组织

```text
vla_workbench/      网页前后端、设备、采集、审核与推理管理
training/          SmolVLA LoRA
evaluation/        分任务损失与跟踪误差
experiments/       对照实验与图表
showcase/          静态回放适配器、公开单条记录与界面截图
configs/           公共配置与训练说明
extensions/        LeRobot 遥操作与追踪集成快照
tools/             样例生成、数据检查、训练命令预览
scripts/           启动入口
docs/              快速开始、架构、集成边界与发布步骤
tests/             无硬件发布检查
media/             README 循环动图及早期已公开视频
```

## 功能边界

网页没有 USB 手柄适配器，手柄代码属于 CLI。默认三维连杆是未标定示意，不输出
可信 TCP。外部模型与实物映射验证后可集成 TCP；SO101 的五轴运动链不能实现任意
六维位姿。软件停控保留设备最后目标/扭矩，不等同硬件急停。

感谢 [Hugging Face LeRobot](https://github.com/huggingface/lerobot) 与 ACT、SmolVLA 等
上游工作。许可证与归属见 [Apache-2.0](LICENSE) 和 [NOTICE](NOTICE)。
