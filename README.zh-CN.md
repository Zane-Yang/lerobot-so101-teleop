# SO101 VLA Studio

**面向 SO101 的本地可视化工作台：连接示范采集、数据审核与策略部署。**

[English](README.md) · [交互展示页](showcase/) · [快速开始](docs/QUICKSTART.md) · [功能与集成边界](docs/INTEGRATION.md)

![SO101 采集工作台](showcase/assets/studio-live.png)

*界面使用合成演示数据，未连接真实机械臂、相机或策略模型。*

从双相机观察、主臂遥操作和 episode 录制，到逐帧审核、时序标注，再到推理时的
策略目标、实际发送目标与观测反馈对比，把机器人学习中分散的操作放进同一个界面。
本项目基于 **Hugging Face LeRobot**，贡献集中于工作台、数据工具与工程集成；
ACT、SmolVLA、RTC 的算法基础来自上游。

## 先看效果，再运行

- **浏览 GitHub：** 查看工作台截图和下面早期已公开的真机视频。
- **浏览器交互：** 下载后打开 `showcase/index.html`，体验播放、时间轴、关节按钮、标记和曲线对比。
- **本地工作台：** 用 Python 启动真实网页服务，自动生成小样例，体验审核与标注。
- **在线展示：** 已提供 GitHub Pages 手动发布工作流，启用步骤见[发布说明](docs/PUBLISHING.md)。

浏览器数据和本地演示样例均由程序生成，不代表真实任务成功率。

## 三个工作区

| 工作区 | 功能 |
| --- | --- |
| **采集控制台** | global/wrist 双相机、主臂输入、关节步进、快捷录制与追加 episode、关节曲线和设备设置 |
| **数据审核室** | 图像/曲线联动、任务与质量分开标注、子任务/阶段区间、事件、单帧目标框、裁剪导出规划 |
| **推理回放室** | 本地模型选择、任务指令、独占推理进程、在线监看、策略目标/发送目标/观测反馈对比 |

| 审核与标注 | 推理执行分析 |
| --- | --- |
| ![数据审核](showcase/assets/studio-review.png) | ![推理曲线对比](showcase/assets/studio-inference.png) |

*截图为合成样例，不能作为真实机器人性能证据。*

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

本次不包含个人数据集、权重、训练曲线、实验结果及运行日志。
Speech 与合成场景研究暂不发布，后续使用独立分支维护。

## 早期真实机械臂演示

保留仓库此前已公开的 ACT 抓糖果入盖子视频作为项目起点。
它不代表新版工作台、双任务策略或语言理解能力的成功率统计。

[![播放早期 SO101 ACT 真机演示](showcase/assets/legacy-video.svg)](media/demo.mp4)

## 文件组织

```text
vla_workbench/      网页前后端、设备、采集、审核与推理管理
showcase/          离线交互展示与精选界面截图
configs/           公共配置与训练说明
extensions/        LeRobot 遥操作与追踪集成快照
tools/             样例生成、数据检查、训练命令预览
scripts/           启动入口
docs/              快速开始、架构、集成边界与发布步骤
tests/             无硬件发布检查
media/             早期已公开真机视频
```

## 功能边界

网页没有 USB 手柄适配器，手柄代码属于 CLI。默认三维连杆是未标定示意，不输出
可信 TCP。外部模型与实物映射验证后可集成 TCP；SO101 的五轴运动链不能实现任意
六维位姿。软件停控保留设备最后目标/扭矩，不等同硬件急停。

感谢 [Hugging Face LeRobot](https://github.com/huggingface/lerobot) 与 ACT、SmolVLA 等
上游工作。许可证与归属见 [Apache-2.0](LICENSE) 和 [NOTICE](NOTICE)。
