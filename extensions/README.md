# LeRobot integration snapshots

`teleoperators/keyboard` and `teleoperators/gamepad` contain keyboard/gamepad joint
teleoperation integration code. `rollout/trace.py` records physical-unit selected
policy targets, sent targets and observations for the Studio replay view.

These are source snapshots for review and manual integration into a compatible
LeRobot checkout. They are not an automatically installed plugin. Keep upstream
license headers; these files include upstream interfaces as well as local work.
Do not copy whole directories over an arbitrary upstream release without checking
its registry, API signatures and camera/action semantics.

The Studio's web joint controls are implemented separately in `vla_workbench`.
Web gamepad control is not implemented; the gamepad module is a CLI integration.
RTC algorithm foundations are upstream work. This release does not claim a new
policy architecture, and does not include private RTC experiment logs or results.
