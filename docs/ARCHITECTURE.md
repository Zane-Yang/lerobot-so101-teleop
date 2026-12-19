# Architecture

```mermaid
flowchart LR
  Browser[Browser Studio] <--> HTTP[Local Python service]
  HTTP --> Device[Device ownership and bounded control]
  Device --> Input[Keyboard / leader adapter]
  Device --> Camera[Global / wrist]
  Device --> Record[Native LeRobot recorder]
  HTTP --> Review[V3 reader and annotation sidecars]
  Review --> Plan[Crop / export plan]
  HTTP --> Infer[Exclusive rollout subprocess]
  Infer --> Trace[Policy / command / feedback]
  Trace --> Browser
```

Frontend: plain HTML/CSS/JavaScript, Canvas charts and a line schematic; no npm or
CDN. Backend: standard-library HTTP, control leases/sequences, camera threads,
recording/append lifecycle, annotation revisions and inference ownership.

Source data is separated from review sidecars and exported copies. Recording
quality is distinct from task success. Intervals may be nested; export planning
checks their bounds and group/split assignments.

Selected policy targets, actually sent targets and observations carry explicit
semantics. Their timing is diagnostic, not proof of task success or hard sensor
synchronization. In demo mode every signal is synthetic.

Hardware, native writer, optional TCP and policy execution are explicit
integrations. Models and upstream learning code are not bundled.


## Static public replay

Pages uses the **same frontend files** copied at build time. An optional
`WorkbenchTransport` supplies JSON data, native H.264 video replay and browser-local
annotation storage. Local operation uses the original HTTP API when no transport
is present. The browser video clock drives the shared timeline and curves.
A single sanitized real run is public; hardware calls and native data export are disabled.
See [PUBLIC_REPLAY.md](PUBLIC_REPLAY.md).
