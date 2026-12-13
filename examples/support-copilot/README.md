# Example: Support Copilot

An agentic customer-support platform that touches all four layers. A chat web app and BFF
sit in front of Java services. An agent runtime with MCP tools works behind a model gateway,
and a human-approved refund flow calls an existing Orders API.

| File | What it is |
|---|---|
| `model.yaml` | v0.4 at LLD level: 18 components, 17 flows, 14 threats, 4 ADRs, 2 journeys |
| `baseline-v0.3.yaml` | v0.3, before the model gateway (ADR-002). Used for the delta demo |

```bash
S=../../plugins/archway/skills/archway/scripts
python $S/render.py model.yaml --baseline baseline-v0.3.yaml --out out/
python $S/serve.py model.yaml --baseline baseline-v0.3.yaml   # live editing
```

Things to try on the map:
1. Play **Customer asks for a refund**.
2. Switch Compare to **Before**, then **After**: the gateway appears, and so do the redaction and budget controls.
3. Turn on **💥 Failure sim** and click *Conversation DB*.
