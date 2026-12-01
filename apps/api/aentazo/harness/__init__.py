"""The harness every agent runs inside.

    manifest.py    the agent manifest (YAML) and its validation
    registry.py    discovery of config/agents, config/subagents, config/teams; cross-checks; queries
    budgets.py     model/token/tool/item budgets with BudgetExceeded before a call that would exceed them
    context.py     AgentCall: tools, model, prompts, approvals and logging for a runner
    teams.py       the team runner: a primary agent executes as its sub-agent steps (nested run rows, checkpoints)
    contracts.py   typed I/O contracts (packages/contracts/schemas/agents/<key>.json)
    tools.py       harness tools added to the platform tool registry (image.upload, repo.*, dataset.query, …)
    repo_rules.py  allowlist / deny list / size limits for code patches
    bridge.py      registered primary agents become platform agent kinds (validation, forms, runs, versions)
    install.py     activate a team in a workspace: datasets, agents and workflows (idempotent)

Kept import-light on purpose: import the submodule you need."""
