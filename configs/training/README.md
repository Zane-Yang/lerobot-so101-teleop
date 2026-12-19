# Training templates

`tools/train_policy.py` previews native LeRobot commands for ACT or a pretrained
SmolVLA action-expert run. It never starts training without `--execute`.

Choose a real, reviewed dataset and its matching camera schema. The startup demo
is a synthetic reader fixture, not a training dataset. Match preprocessing,
normalization and camera keys when deploying a checkpoint.

These are command templates, not published experiment results or a claim that
every upstream LeRobot revision is compatible. Joint visual/language/action LoRA
and custom validation runners from the private laboratory workspace are outside
this showcase release. See `docs/INTEGRATION.md` before hardware or training use.
