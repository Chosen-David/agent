# V4/V5 production claim inventory

Snapshot of existing Forge experiments under an isolated, zero-allocation inventory contract. The host catalog owns execution and exit status. Research acceptance lives with the original independent reviewer. An exit code or an awaiting-validation row alone does not grade a scientific claim. V4 covers current claims whose trajectory begins with persistent41-, V5 covers current claims whose run ID begins with gsim-. Other historical names require separate evidence before mapping.

[V4 human view](V4.html) · [V4 agent packet](V4.json) · [V5 human view](V5.html) · [V5 agent packet](V5.json)

Read current status for one pinned attempt from the worktree:

    python -m agent_runtime.mission_views agent_doc/results/mission-v4-v5-registry/mission.sqlite forge-universal V5 --role critic --focus gsim-full-sea-1000-c546af893d24 --training-registry ~/.local/share/chosen-agent-experiments/catalog.sqlite

To reconstruct the inventory from the currently available registry, set PYTHONPATH to the Harness worktree and run reproduce.py with the catalog path and a new output directory. The included SQLite file freezes the original attempt identities. A later registry observation can legitimately change status, heartbeat and the hash of a rendered view.
