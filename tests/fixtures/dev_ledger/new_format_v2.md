## T3 record formats

- task=record-import agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=n
- Legacy standalone: agent=mx-feature model=sonnet fix-rounds=0 gates-first-pass=y
- task=A agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=0 gates-first-pass=y; task=B agent=mx-scaffold route=codex/gpt-6-luna/medium/fast fix-rounds=2 gates-first-pass=y; Legacy inline: agent=mx-feature model=pro fix-rounds=2 gates-first-pass=n
