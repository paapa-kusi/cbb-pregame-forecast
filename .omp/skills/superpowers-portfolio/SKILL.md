---
name: superpowers-portfolio
description: Use for a scoped Basketball feature or bug requiring a short approved design, a test-first implementation plan, independent review, and fresh completion evidence.
---

# Superpowers for the Basketball pilot

This is a project-local OMP adaptation of obra/superpowers at 22f0b463e7a5e579904dd6211a520321035526f7, not the upstream plugin or its hooks. Existing authorization, tools, and repo rules always win. On a read-only request stop at analysis. This skill never grants permission to delete, discard edits, change settings, install software, consume paid compute, push, open PRs, or merge.

1. **Design before edits.** Present a short spec: the problem, what success looks like, the exact non-goals, and any unresolved trade-off. Ask only questions that affect the design. If the user has not approved implementation of this behavior, stop after the spec and plan. Do not infer approval from a review request.
2. **Write an executable plan.** Give each small task exact files and interfaces, dependency order, a test command and expected red and green outcomes, and a stop condition. Reuse existing routines and fixtures. Preserve this checkout's in-progress edits. Read the existing plan-test-build skill for project conventions.
3. **Red, then green.** Run the focused new test against the current behavior and confirm it fails for the intended reason. Write the smallest implementation, rerun the focused test and the relevant suite, and refactor only with green tests. Do not delete or revert existing code to manufacture a red test.
4. **Two separate reviews.** If requested and supported, use a fresh worker for a bounded edit then fresh read-only reviewers: first check spec compliance; only then check correctness, edge cases and maintainability. Give reviewers the spec, diff and test output, not the builder's rationale. Keep one writer per worktree. If fresh delegation is unavailable or unauthorized, report that and use a clearly labeled self-review, never invent reviewer results.
5. **Finish on evidence.** Read references/verification-before-completion.md for the upstream verification checklist. Any Git or revert examples there are explanatory and not permission; verify regressions against a safe untouched baseline or controlled scratch mutation. Run the actual entry point, relevant tests and diff check, then write a handoff with observed evidence and blockers. Stop when acceptance is met, after two failed repair cycles, or when progress would require a new permission or trade-off. No publication or cleanup.

Try it with: `/skill:superpowers-portfolio Plan a fix for accepting blank scouting evidence IDs. Plan only; do not edit.`
