# Agent skills

[한국어 사용법](README.ko.md)

| Skill | When to use it |
| --- | --- |
| [Evidence Research](skills/evidence-research/SKILL.md) | Compare alternatives, check claims against the original evidence and verify that a change worked in practice. |
| [Independent Production](skills/independent-production/SKILL.md) | Have independent creators build websites or logos from the same brief and compare the results in context. |

## Install

Run the [skills.sh CLI](https://skills.sh/docs/cli) in your project. Choose the command for the skill you want.

```sh
npx skills add jabdori/skills --skill evidence-research
```

```sh
npx skills add jabdori/skills --skill independent-production
```

Preview both with `npx skills add jabdori/skills --list`. To target a particular agent, append `-a codex` or `-a claude-code` to the install command. The CLI can also install for the current user with `-g`.

## Evidence Research

Start with the decision and the sources the agent can use. A research plan shows how the first observations would change the design and which work could be dropped. When competing explanations call for different actions, the agent tests a smaller question and brings the result back to the original decision. If you ask for implementation, the agent also checks the change in use and reopens assumptions that fail there. The guide and templates are in Korean.

```text
Use $evidence-research to decide whether we should adopt the new intake process.
Compare both versions on the same cases. Show which cases improved or regressed,
flag missing observations and report what the data can actually support.
Keep this review read-only.
```

To plan research and implementation together, try a planning request.

```text
Use $evidence-research to plan how to shorten the wait at intake.
Show what we would change for each outcome and which assumption we would
revisit if the change failed in practice. Stop at the plan.
```

Use the [decision template](skills/evidence-research/assets/decision.md) to record criteria before seeing results. The [handoff template](skills/evidence-research/assets/handoff.md) tracks unresolved work and current approvals. An [optional Python tool](skills/evidence-research/references/checks.md) checks file versions, paired results and review records locally. A successful check does not establish that a claim is true or authorize an action.

### Choosing the next action in the 3.2.0 candidate

[Evidence Research](skills/evidence-research/SKILL.md) starts from the user's goal and the last supported decision. Defer work that depends on a pending result. When several workstreams fail, compare where they first diverge before choosing a shared or local fix. The [decision examples](skills/evidence-research/references/framing.md) and [handoff template](skills/evidence-research/assets/handoff.md) help preserve what was skipped, why, and what could reopen it.

### Keeping earlier work in scope in 3.1.0

An additional request can change one task while the rest of a study stays open. [Check the work before and after the change](skills/evidence-research/references/continuity.md) with `study.py next`. It shows who can continue, which reports need a decision and which tasks are paused or awaiting evidence. Compare current editions and [estimate unreserved work](skills/evidence-research/references/coordination.md) in the project's own units, including staff time, equipment time, storage and cost. No rates or permissions are inferred.

### Independent acceptance in 3.0.0

[Acceptance rules and migration](skills/evidence-research/references/acceptance.md) separate an author's report from an independent review. Comparative experiments and products require at least two formal reviewers, a critic and a separate auditor. Earlier records remain readable. Preserve the original, then use `lead.py upgrade` on a copy to reopen the relevant work for review. Missing reviewers or authority leave that work unresolved. A local check does not grant permission to publish or run a paid service.

### Coordinate and recover a research project

The [project workflow](skills/evidence-research/references/pipeline.md) connects each original instruction to the decisions it informed. The working document brings together a lead's own narrative, the current goals and the full evidence history. Use the [coverage guide](skills/evidence-research/references/coverage.md) when opening, resuming or handing over the project.

| Question | Procedure |
|---|---|
| Who owns the work, who actually responded and what can they do? | [Assignments, review and authority](skills/evidence-research/references/coordination.md) |
| Can another reviewer reconstruct the counts and identify reused cases? | [Study-specific checks](skills/evidence-research/references/reproduction.md) |
| Was that exact edition used, and can the team recover it? | [Deployment, acceptance and recovery](skills/evidence-research/references/release.md) |

New studies use `start` and a separately retained goal inventory. Existing histories remain readable and can adopt the project workflow. Host actions require separate permission. Installing the skill or writing a record does not launch a worker.

Preserve the original request, corrections, failed trials, rejected alternatives, decisions and observations in use. Short studies keep the same evidence as longer ones for every step that took place. Use an existing authoritative record or, when writing is allowed, create a [private study directory](skills/evidence-research/references/operations.md). Keep evidence outside the skill and public deliverables.

The [local study tool](skills/evidence-research/scripts/study.py) uses Python 3.9+ and the standard library. It updates a readable `RESEARCH.md` from the history, checks earlier revisions and open requirements, and supports backups and restoration to a new location. Read-only reviews leave the workspace intact.

### Maintain a single source

Edit `skills/evidence-research` in this repository. The [local installer](tools/sync_research.py) compares one or more destinations with that source. Standard user installs keep the default policy. Standalone projects get the same content, a distinct display label and explicit invocation.

```sh
python3 -IB tools/sync_research.py --user "$HOME/.codex/skills/evidence-research" --project "./my-project/.codex/skills/evidence-research"
```

Use only the destinations you need. The command reports a match (0), proposed changes (1) or errors (2). Review changes, then repeat with `--apply` followed by the returned `seal` value. Compare again after installation. The tool does not sync study data or remove unrelated files. If two skills share a name, select the intended location in the picker.

## Independent Production

[Website guide](skills/independent-production/references/website.md) · [Logo guide](skills/independent-production/references/logo.md)

### Try it

Start with a product document or a short description of the audience, the problem and what success means. Add any confirmed facts, required assets, destinations and allowed reference materials. The agent should reuse answers already in the sources.

**Website**

```text
Use $independent-production to build two independent versions of our
launch website from the attached product brief and reference captures.
Use English and Korean. Test the main journey on desktop and mobile.
Show both versions locally with editable source. Keep the site private.
```

**Logo**

```text
Use $independent-production to commission a standalone brand symbol
from our brief. Compare the candidates at 16px, in one color and in
the same header. Include the vector masters and app icons.
```

**Revision**

```text
Use $independent-production to revise the selected website.
Keep the approved mark and page content. Fix the navigation issue in
the attached recording and show the same interaction before and after.
```

Use your agent's own skill invocation syntax if it differs.

### How it works

| Phase | What you get |
| --- | --- |
| Intake | An assignment grounded in the supplied sources. New work excludes prior attempts. Revisions include the selected baseline. |
| Commission | Separate handoffs with equivalent requirements. The coordinator can order the goal or the source inventory first. |
| Production | A working site or editable logo assets, with the designer's own decisions and documented limitations. |
| Comparison | Anonymous side-by-side checks, evidence for each revision, and separate original files. You decide which direction to use. |

The skill runs in the coordinating agent. Separate models and workspaces require support from your host. Without that support, ask for portable briefs, or work with one creator and label the result accordingly. Installation does not start model runs, change account settings or publish anything.

### Optional local tool

The [packet guide](skills/independent-production/references/packets.md) includes working JSON examples for both kinds. The Python helper uses the standard library to prepare prompts, copy only listed materials and verify their SHA-256 digests. Keep your project files outside this repository.

```text
run-01/
├── manifest.json        # coordinator only
├── a/
│   ├── PROMPT.md
│   └── inputs/
└── b/
    ├── PROMPT.md
    └── inputs/
```

Give each creator access to only their own copy. Filesystem isolation and model access are managed by the host. Never commit a client brief, generated packet or private handoff to a public repository.

## Development

Run the tests for both skills from the repository root with Python 3.9 or later.

```sh
python3 -B -m unittest discover -s tests -v
```
