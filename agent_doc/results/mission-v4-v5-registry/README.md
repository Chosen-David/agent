# V4/V5 production claim inventory

Snapshot of existing Forge experiments under an isolated, zero-allocation inventory contract. The host catalog owns execution and exit status. Research acceptance lives with the original independent reviewer. An exit code or an awaiting-validation row alone does not grade a scientific claim. V4 covers current claims whose trajectory begins with persistent41-, V5 covers current claims whose run ID begins with gsim-. Other historical names require separate evidence before mapping.

[V4 human view](V4.html) · [V4 agent packet](V4.json) · [V5 human view](V5.html) · [V5 agent packet](V5.json)

Read current status for one pinned attempt from the worktree:

    python -m agent_runtime.mission_views agent_doc/results/mission-v4-v5-registry/mission.sqlite forge-universal V5 --role critic --focus gsim-full-sea-1000-c546af893d24 --training-registry ~/.local/share/chosen-agent-experiments/catalog.sqlite

To reconstruct the inventory from the currently available registry, set PYTHONPATH to the Harness worktree and run reproduce.py with the catalog path and a new output directory. The included SQLite file freezes the original attempt identities. A later registry observation can legitimately change status, heartbeat and the hash of a rendered view.

## Independent verification

Independent read-only review recomputed the request hashes and checked claim, owner, run ID, host, PID and exit code against the host catalog. All 44 references and both HTML/packet identities matched. V4 contained 31 awaiting-validation and three failed attempts. V5 contained nine awaiting-validation and one running attempt. The older deep-20261128/writeback-budget.json V4-family attempt falls outside the Persistent V4.1 trajectory filter. Acceptance is usable-with-scope for registry inventory and view consistency only.

V4 revision 33 executor context ablation, focus `host-stack-profile-admission`, baseline `cb66fcee`. Deferring historical decision summaries preserved all 33 catalog IDs and reduced the serialized session index from 9,194 to 9,007 UTF-8 bytes. Independent replay found that the omitted `v4-fairness-audit` summary carried the four-card comparison requirement. The default retains decision summaries. This CPU measurement contains no model usage or decision-quality trial.

### Guest cold-boot recovery

At runtime commit `6d83ce0e`, a Debian user-mode Linux 7.3.4 guest exercised the real continuation store on an ext4 disk. The [first boot](cold-boot/verified-control-1.log.gz) committed the external fixture session then injected an interruption before acknowledgment. The [second boot](cold-boot/verified-control-2.log.gz) found the same session, consumed the intent and passed both continuation regression tests. Independent read-only inspection of the disk confirmed one external row bearing the first boot ID and a consumed control record. The guest shut down cleanly at both boundaries. External session creation and receipt authentication used fixtures. Production service startup, sudden power loss and GPU recovery remain open.

Replay with `bash cold-boot/replay.sh /absolute/path/to/linux.uml` from this directory on an x86_64 Ubuntu host with Python 3.12, gcc, static libc and e2fsprogs. The recorded kernel package was Debian user-mode-linux_7.3um1_amd64.deb (SHA-256 `d925b3b5ba1c95d4f2d0fb9e8cbaa881f5d98c169f79ae6969a28080fbc155f5`). The replay creates a fresh disk and retains its transcripts under the printed temporary path.

For a guest kernel panic immediately after the fixture external commit, append `panic` to the replay command. The first trial lost an unsynced intent side file. After switching lookup to the canonical ledger, a second trial found an empty external session table after recovery. The fixture now explicitly uses SQLite synchronous=EXTRA on its external connection. With both changes two panic trials recovered one session; the clean-shutdown control passed as well. These observations cover this guest filesystem and fixture. The production adapter requires its own durability evidence.
