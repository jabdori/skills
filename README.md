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

Start with the decision you need to make and the sources the agent can use. The skill guides the agent through checking assumptions, looking for counterexamples and deciding how much testing the question warrants. The guide and templates are in Korean.

```text
Use $evidence-research to decide whether we should adopt the new intake process.
Compare both versions on the same cases. Show which cases improved or regressed,
flag missing observations and report what the data can actually support.
Keep this review read-only.
```

Use the [decision template](skills/evidence-research/assets/decision.md) to record criteria before seeing results. The [handoff template](skills/evidence-research/assets/handoff.md) tracks unresolved work and current approvals. An [optional Python tool](skills/evidence-research/references/checks.md) checks file versions, paired results and review records locally. A successful check does not establish that a claim is true or authorize an action.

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
