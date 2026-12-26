![SO-101 VLA Lab · ACT 与 SmolVLA 真机实验](media/lab.svg)

**[▶ 双视角真机回放](https://zane-yang.github.io/lerobot-so101-teleop/)**　·　[English](README.md)　·　[实验报告](experiments/)　·　[本地运行](docs/QUICKSTART.md)

我在 SO-101 上搭建了一套双相机遥操作系统，采集了 **512 条示范**，并在 **6 GB 显存**的笔记本上训练 ACT、微调 SmolVLA。为了定位抓取偏差，我开发了 VLA Studio，把相机画面、策略输出、下发指令和关节反馈放在同一条时间轴上。

## 真机演示 · 从笔袋取出玩具鸭

![SO-101 从笔袋取出玩具鸭并放到垫子上，左侧为全局视角，右侧为腕部视角](media/so101-dual.gif)

**SmolVLA · LoRA r16 · RTC**　左侧为全局视角，右侧为腕部视角。动图为原速前 11 秒，约第 9 秒松爪。

[交互回放 · 40.23 秒](https://zane-yang.github.io/lerobot-so101-teleop/) · [查看动图](media/so101-dual.gif) · [录像与信号说明](docs/PUBLIC_REPLAY.md) · [早期 ACT 演示 · 抓取糖果](media/demo.mp4)

## 数据采集与审核

我将两组桌面操作分别拆成取出和放回两个任务。全局相机记录物体和目标区域的位置，腕部相机记录夹爪接近、接触和释放的过程。

| 任务 | 原始示范 | 训练集 | 验证集 |
| --- | ---: | ---: | ---: |
| 玩具鸭 · 笔袋 ↔ 垫子 | 256 | 203 | 46 |
| 红帽 · 盖子 ↔ 垫子 | 256 | 204 | 51 |

原始数据共 **182,015 帧**，双路相机均为 640 × 480、30 Hz。划分前先[核对视频帧数和时间戳](tools/audit_dataset_media.py)，再结合[清晰度抽检](tools/audit_dataset_focus.py)与逐条回放筛选示范。

## SmolVLA · 语言模块 LoRA 对照实验

红帽双任务训练中，模型在两个搬运方向上的表现不同。我固定视觉编码器、连接器和动作专家的 LoRA 秩，将语言模块的秩从 32 提到 64，分别跟踪两个方向的验证损失。

![SmolVLA 各模块的 LoRA 秩和全量训练的投影层](media/adapters.svg)

| 语言模块秩 | 可训练参数 | 盖子 → 垫子 ↓ | 垫子 → 盖子 ↓ |
| ---: | ---: | ---: | ---: |
| 32 | 10.28 M | 0.20700 | 0.21643 |
| 64 | 13.55 M | 0.20704 | **0.21116** |

按最后五个共同验证点（27,500–37,500 步）取平均，**放回方向的验证损失下降约 2.4%**，取出方向基本持平。

![红帽两个搬运方向的验证损失曲线](experiments/hat.png)

[实验设计与统计方法](experiments/) · [分模块 LoRA 配置](training/hat_lora.py) · [分任务损失计算](evaluation/task_loss_metrics.py)

## VLA Studio · 真机执行分析

[![VLA Studio 双相机回放与关节轨迹](showcase/assets/studio-replay.png)](https://zane-yang.github.io/lerobot-so101-teleop/)

在[在线工作台](https://zane-yang.github.io/lerobot-so101-teleop/)点击曲线即可定位视频帧。以玩具鸭录像中的底座旋转关节为例，我把执行误差分成两段检查。

| 对比信号 | 指标 | 测量值 |
| --- | --- | ---: |
| 插值参考与实际下发目标 | 平均绝对误差（MAE） | 0.172° |
| 下发目标与下一帧关节反馈 | 均方根误差（RMSE） | 2.644° |

在仓库根目录运行以下命令，即可用公开记录复算六个通道的指标。脚本仅依赖 Python 标准库。

```bash
python evaluation/tracking.py --lag 1
```

| [数据审核](showcase/assets/studio-review.png) | [推理分析](showcase/assets/studio-inference.png) |
| --- | --- |
| ![区间、事件与单帧标注](showcase/assets/studio-review.png) | ![策略、指令与实测轨迹对照](showcase/assets/studio-inference.png) |
| 裁剪片段、划分子任务、标注事件和目标框 | 切换关节、调整观测偏移、逐帧对照动作 |

## 本地运行

Linux · Python 3.12。演示模式内置关节示意、合成回放样例和标注工具。

```bash
git clone https://github.com/Zane-Yang/lerobot-so101-teleop.git
cd lerobot-so101-teleop
conda create -n so101-studio python=3.12
conda activate so101-studio
python -m pip install -r requirements-demo.txt
bash scripts/start_studio.sh
```

打开 [localhost:8765](http://127.0.0.1:8765)。接入主从臂、相机或本地策略前，请按[真机集成指南](docs/INTEGRATION.md)核对设备、标定和依赖。软件停控会保留舵机目标与扭矩，不能替代硬件急停。

[工作台架构](docs/ARCHITECTURE.md) · [遥操作扩展](extensions/teleoperators/) · [训练命令生成](tools/train_policy.py) · [执行信号记录](extensions/rollout/trace.py)

本项目基于 [Hugging Face LeRobot](https://github.com/huggingface/lerobot)，沿用上游 ACT、SmolVLA 与 RTC 实现。我的工作集中在遥操作适配、数据审核、分模块微调和真机诊断。仓库提供一条双视角推理记录和汇总验证指标，训练数据与权重保留在本地。

[Apache-2.0](LICENSE) · [NOTICE](NOTICE)
