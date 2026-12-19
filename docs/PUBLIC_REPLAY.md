# 真实公开回放 / Real public replay

在线地址：https://zane-yang.github.io/lerobot-so101-teleop/

## 本次公开什么

只公开 `rollout_20261128_133107_214ae2`：一个 episode，1207 帧，30 FPS，约
40.23 秒，任务指令 `Pick Up The Duck To The Mat`。模型元信息为 SmolVLA 双任务
联合 LoRA r16 的 030000 checkpoint；权重没有公开，也不需要权重来回放。

文件位于 `showcase/recordings/rollout_20261128_133107_214ae2/`：

- `global.mp4` / `wrist.mp4`：原 AV1 录像转为兼容浏览器的 H.264。640×480，保留全部帧和 30 FPS 时间轴；有损转码，不是原始视频字节副本。
- `episode.json`：关节观测、模型目标、实际发送目标、插值参考目标和时间戳。绝对进程时钟已平移至本段起点，时间间隔不变。
- `manifest.json`：任务、公开标注、信号语义、来源校验值、进程结束状态。

未复制整个实验目录。未公开权重、其他运行、日志、USB/串口配置、本机绝对路径或进程号。
源记录不改写，公开样例也不会被网页访问者改写。

## 如何理解效果

README 的 GIF 是全局视角的连续 `[0, 11)` 秒，原速、400×300、10 FPS、无限循环。
开头已经在抓取阶段；约 9 秒可以看见物体释放到垫子。GIF 没有拼接不同尝试。

完整记录之后还有重复动作，约 28 秒有人手调整物体。运行元信息为
`status=failed`、`returncode=-6`、`finalized=false`。这说明进程异常结束，不能从中
推断异常的具体原因，也不能把这一条作为总体任务成功率。记录虽未正常结束，两路
视频各 1207 帧与表格行数、名义 30 FPS 时间轴相符；这不等同于相机硬同步认证。

策略目标是动作后处理后的选中目标；发送目标是 `send_action` 返回值，不是到位证明。
观测先于当帧命令读取；曲线的观测偏移与 RMSE 只用于诊断。公开样例无已验证 FK 模型，
不提供伪造的 TCP 曲线。

## 在线与本地的关系

`tools/build_showcase.py` 从 `vla_workbench/static/` 复制同一份 HTML/CSS/JS，
为资源改成相对路径，并加入 `showcase/public.js` 静态数据适配器。
不再维护一套近似工作台的展示 UI。Python 后端不部署到 Pages。

| 功能 | 在线版 | 本地版 |
| --- | --- | --- |
| 双视角播放、暂停、倍速、逐帧、时间轴 | 同一界面；原生 H.264 视频播放 | Python 按帧读取源视频 |
| 策略／发送／观测曲线、关节选择、观测偏移 | 同一计算与绘图代码 | 相同 |
| 相机卡片选择、质量／结果、裁剪、区间、事件、目标框、撤销／重做 | 同一审核界面 | 相同 |
| 保存标注 | 当前浏览器 localStorage；可下载 JSON | 本地 sidecar 文件 |
| 访问其他数据路径 | 仅内置这一条公开记录 | 配置允许的本地路径 |
| 导出规划、重编码成训练数据 | 明确禁用；只下载标注／完整动作 JSON | 本地 Python，实际数据写入需 LeRobot |
| TCP 曲线 | 无已验证模型，禁用 | 外部已验证模型可用 |
| 真机连接、实时相机、采集、模型推理 | 明确禁用；保留本地界面供了解流程 | 兼容 LeRobot 环境与设备 |

在线标注不会提交到 GitHub。可点击“恢复公开样例标注”清除本浏览器编辑。
下载的 JSON 保留公开来源 ID／指纹；迁回本地数据时须核对来源并映射，不直接覆盖
任意本地标注。在线导出的是标注，不是假装已生成的训练数据。

## 本地预览在线版本

构建无需额外包，只用 Python 标准库：

```bash
python tools/build_showcase.py
python -m http.server 8879 --bind 127.0.0.1 --directory .site
```

打开 http://127.0.0.1:8879 。不要直接以 `file://` 打开 HTML，浏览器需要 HTTP
加载 JSON 与视频。这不会启动模型或连接机械臂。

## 检查与重新制作

```bash
python -m unittest discover -s tests -v
# 以下检查需已安装 Firefox，会开启临时本机服务，结束后自动关闭。
python tools/check_public_replay.py
```

`tools/publish_rollout.py --source ... --output ...` 只接收显式指定的单 episode
记录，检查源行与两路视频帧数，发布字段白名单并转码，不递归复制实验目录。
README GIF 是媒体处理输出；其生成参数和本次来源详见此文档。
