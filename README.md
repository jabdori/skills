# Independent Production

[한국어 사용법](README.ko.md) · [Website guide](skills/independent-production/references/website.md) · [Logo guide](skills/independent-production/references/logo.md)

An agent skill for creating and comparing **websites and brand logos**. Give independent creators the same evidence and let them decide what to make. Compare the finished work in the places people will actually use it.

## Install

From the project where you want to use the skill, run the [skills.sh CLI](https://skills.sh/docs/cli).

```sh
npx skills add jabdori/skills --skill independent-production
```

To inspect the available skill first, run `npx skills add jabdori/skills --list`. To target a particular agent, append `-a codex` or `-a claude-code` to the install command. The CLI can also install for the current user with `-g`.

## Try it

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

## How it works

| Phase | What you get |
| --- | --- |
| Intake | An assignment grounded in the supplied sources. New work excludes prior attempts. Revisions include the selected baseline. |
| Commission | Separate handoffs with equivalent requirements. The coordinator can order the goal or the source inventory first. |
| Production | A working site or editable logo assets, with the designer's own decisions and documented limitations. |
| Comparison | Anonymous side-by-side checks, evidence for each revision, and separate original files. You decide which direction to use. |

The skill runs in the coordinating agent. Separate models and workspaces require support from your host. Without that support, ask for portable briefs, or work with one creator and label the result accordingly. Installation does not start model runs, change account settings or publish anything.

## Optional local tool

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

The installable directory is [skills/independent-production](skills/independent-production/SKILL.md). Test the helper from the repository root with Python 3.9 or later.

```sh
python3 -B -m unittest discover -s tests -v
```
