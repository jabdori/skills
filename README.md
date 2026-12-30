# Agent skills

[한국어 사용법](README.ko.md)

| Skill | When to use it |
| --- | --- |
| [Evidence Research](skills/evidence-research/SKILL.md) | Delegate an open-ended research project, carry it through implementation, or ask for advice on its direction. |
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

[The instructions](skills/evidence-research/SKILL.md) give the agent responsibility for keeping the original goal in view as the work evolves. You can delegate the outcome and let the agent decide when existing evidence is sufficient and when a closer look would change the decision.

```text
$evidence-research We changed the application form, but people keep asking the same questions.
Find where they get stuck and fix what we can on our side.
```

For advice alone, say so.

```text
$evidence-research We keep revising the same part. Is it time to reconsider the approach?
Give me your opinion only.
```

The skill contains a natural-language brief in Korean and its launcher settings. The [3.x tools and templates](archive/research-v3) remain available for older research records outside the installation.

### Maintain a single source

Edit `skills/evidence-research` in this repository. The [local installer](tools/sync_research.py) compares one or more destinations with that source. Standard user installs keep the default policy. Standalone projects get the same content, a distinct display label and explicit invocation.

```sh
python3 -IB tools/sync_research.py --user "$HOME/.codex/skills/evidence-research" --project "./my-project/.codex/skills/evidence-research"
```

Use only the destinations you need. The command reports a match (0), proposed changes (1) or errors (2). Review changes, then repeat with `--apply` followed by the returned `seal` value. Compare again after installation. The tool does not sync study data or remove unrelated files. If two skills share a name, select the intended location in the picker.

If a previous installation contains older tools or personal files, the installer stops. Keep the whole old directory outside skill discovery paths before installing in a fresh location.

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

Use Python 3.9 or later at the repository root to check the installer, the production utility and the archived research tools.

```sh
python3 -B -m unittest discover -s tests -v
```
