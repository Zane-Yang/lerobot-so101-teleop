# Public replay assets

The online page is built from the real local workbench frontend, not a separate
synthetic UI. `public.js` supplies a static data transport and browser-only labels;
`recordings/` contains exactly one authorized, sanitized rollout, without weights.

```bash
python tools/build_showcase.py
python -m http.server 8879 --bind 127.0.0.1 --directory .site
```

See [public replay details](../docs/PUBLIC_REPLAY.md) for provenance, limitations,
annotations, alignment and the continuous README GIF excerpt.
