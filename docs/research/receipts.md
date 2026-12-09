# Research receipts

Round opened December 8, 2026. Public baseline `85fd23d`. All runs use the [pinned research-depth skill](https://github.com/vtrivedy/skills/blob/0bfbf8cbc5f4f3d91c00c9a6d037879c20c8265b/skills/research-depth/SKILL.md). The branch was held locally through the individual defenses. It is now published for review.

| Idea | Research provider and model | Thread ID | Defense |
| --- | --- | --- | --- |
| Women’s Elo advantage on a common matchup mix | Claude · Claude Opus 5.5, high effort | `thread:delegated-task:command%3Amcp%3A84032628-ac1c-4f18-a9e1-98aa713323e3%3Adelegate-task%3Ae5b9696e-2f84-467d-9a68-716adb44bf21` | Codex GPT-6.2 Astra · `thread:delegated-task:command%3Amcp%3A84032628-ac1c-4f18-a9e1-98aa713323e3%3Adelegate-task%3A84055164-5f5d-40cd-919d-c028627576fe` · primary result reproduced. Review identified a registered sensitivity formula error. [Corrected replay](womens-elo-gap-correction.md) verified that only the affected sensitivity changed. |
| Phase-conditional conformal intervals | Gemini via Antigravity · Gemini 4 Neon, high thought | `thread:delegated-task:command%3Amcp%3A84032628-ac1c-4f18-a9e1-98aa713323e3%3Adelegate-task%3A48f4fdae-c06e-423f-bd0d-37891eb49715` | Claude Sonnet 5.5 · `thread:delegated-task:command%3Amcp%3A84032628-ac1c-4f18-a9e1-98aa713323e3%3Adelegate-task%3Adac88413-b804-4c9f-84b2-7c0e1bb3408f` · confirmed both gate failures. Exact real reruns and independent reconstruction. [Disclosures](phase-conformal-defense.md) |
| Preseason conference prior | Codex · GPT-6.2 Astra, high effort | `thread:delegated-task:command%3Amcp%3A84032628-ac1c-4f18-a9e1-98aa713323e3%3Adelegate-task%3A32021c24-d263-45b4-87a3-b6849f66e209` | Claude Sonnet 5.5 · `thread:delegated-task:command%3Amcp%3A84032628-ac1c-4f18-a9e1-98aa713323e3%3Adelegate-task%3Ac70d37d3-ac53-4843-baeb-b3e372cbec23` · confirmed. Exact real rerun, independent forecast and interval reconstruction. Disclosures recorded in the report. |

The shared holdout is seasons ending 2022–2025. The registered controls are in the [season report](../season-results.md), [ordinal panel](../ordinal-panel.md), and [ablation report](../model-ablations.md). Research reports will record their own pre-run protocol, exact command and source digest, real aggregate results, and review verdict.

Approved competition ZIP SHA-256: `f22cfbdebc4be247fe7182c9d7e831aed85e60f304d77a25afb7bebc53aa7fb3`. Only aggregate results may leave the private input directory.


## Public reproduction references

The source reports cite isolated research commits. The following commits on this branch carry the same research content and preserve the original author dates. Use these branch references for Git reproduction commands.

| Original reference | Reference on this branch |
| --- | --- |
| Women’s protocol `3a624fa` | `017c9c2` |
| Women’s result `e939515` | `8512f5d` |
| Phase conformal `6290592` | `35ed6a9` |
| Conference-prior protocol `fa7c547` | `ea063be` |
| Conference-prior result `28052e7` | `e773e58` |

The integrated review at `112eb60` verified all three defense resolutions and reproduced 16 research tests. The frozen aggregate files are unchanged. The correction note rounds the primary gap lower bound to 0.404 and the composition lower bound to 0.204 directly from the original JSON.
