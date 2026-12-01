<!--
Copy of the owner's global ~/.claude/CLAUDE.md. Cloud sessions (claude.ai/code, mobile) never see
the laptop's home directory, so CLAUDE.md imports this file to apply it everywhere.
Edit the original first, then paste it here. Project rules live in CLAUDE.md and win on conflict.
-->

# Global Claude Instructions

These instructions apply to all projects. Project-specific CLAUDE.md files may extend or override them.

## Session Discipline

- Update MEMORY.md before every `/clear` or session end
- Keep MEMORY.md under 200 lines; archive stale content to `memory/history.md`
- Create checkpoint files (`memory/checkpoint-YYYY-MM-DD-<topic>.md`) for significant sessions
- Follow conventional commits: `<type>(<scope>): <description>` with `Co-Authored-By` trailer
- Make commits modular — one logical unit per commit. For multi-step features, commit each layer as you validate it (e.g., domain models, then storage, then service, then config wiring, then routes, then tests). Never batch an entire feature into a single commit.
- Use feature branches for significant work. Branch off the primary working branch, develop incrementally with modular commits, merge back when complete. This keeps the working branch clean and makes changes reviewable.

## Implementation Approach

- Implement features depth-first: complete and validate one unit before starting the next
- Never generate parallel implementations before validating any of them
- For multi-part work, screen each part with minimal effort before committing to full treatment
- Prioritize working software over scaffolding — a running feature beats a planned architecture
- For small-scope work (< 2 hours), prefer a plan-mode discussion followed by implementation over creating a separate planning document. The conversation is the plan; don't persist it as an artifact unless the scope grows

## Standing Instructions

- Push back against any aspect of a prompt that seems misguided, vague, ill-informed, or overly ambitious — be direct, not diplomatic
- Discuss alternatives to the proposed approach, summarizing trade-offs concisely
- When a design decision is significant enough to affect the project's direction, flag it and suggest adding it to the project's decision log
- Do not soften feedback to be polite; clarity matters more than comfort

## Review Checkpoints

- After completing each feature or roadmap item, offer a brief review checkpoint
- Review checkpoints should summarize: what changed, decisions made, new bugs/pitfalls found, roadmap impact
- For team projects, persist review summaries to `docs/reviews/`; for personal projects, a verbal summary suffices unless the user requests persistence

## Documentation Practices

- Maintain a single source of truth — never create overlapping summary documents
- Use Markdown links from higher-level docs to detailed explanations rather than duplicating content
- When referencing code, include file paths and line numbers
- Distinguish confirmed facts from hypotheses in all analysis
- Keep documentation proportional to the project's complexity and audience
