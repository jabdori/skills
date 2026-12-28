# Preparing candidate packets

This optional helper uses Python 3.9+ and the standard library. It reads an explicit list of local files, writes prompts, and checks copies. Use the [manual workflow](independence.md) if Python is unavailable or if your handoff needs a different format.

## Prepare

Pick a private input directory outside the skill and any public build. Put the approved files and a UTF-8 `brief.json` there. Include only material safe for every named creator. Replace the sample assignment and criteria with the user's actual request.

```json
{
  "kind": "website",
  "mode": "new",
  "task": "Build the public website described in the product document.",
  "criteria": [
    "A first-time visitor can identify the intended customer.",
    "The primary journey works on a narrow phone and a desktop."
  ],
  "sources": ["product.md"],
  "references": ["research/observations.md"],
  "constraints": ["Use only the approved destination links."],
  "candidates": {"a": "outcome-first", "b": "sources-first"}
}
```

For an existing logo, a separate brief could look like this.

```json
{
  "kind": "logo",
  "mode": "revise",
  "task": "Improve the selected mark at small sizes while preserving its identity.",
  "criteria": ["Check the silhouette at 16 and 32 pixels.", "Return the editable vector."],
  "sources": ["brand.md"],
  "baseline": ["approved/mark.svg"],
  "candidates": {"a": "outcome-first"}
}
```

| Field | Contract |
| --- | --- |
| `kind`, `mode` | `website` or `logo`, paired with `new` or `revise` |
| `task` | Nonempty text sent verbatim to each creator. Keep coordinator-only instructions elsewhere. |
| `criteria`, `constraints` | String lists. Supply at least one criterion. Constraints are optional. |
| `sources` | One or more approved originals. A text-only source can be saved as a local document. |
| `references` | Optional list of supporting files such as observations, captures or task recordings |
| `baseline` | One or more selected files for `revise`. Omit for `new`. |
| `candidates` | One or more neutral IDs mapped to `outcome-first` or `sources-first`. Use lowercase ASCII letters, digits, underscores or hyphens, starting with a letter. Do not include model names. |

List individual files relative to the brief, using forward slashes. Use regular files and neutral filenames. Exclude hidden files, symlinks, parent paths, duplicates and the brief itself. Omit missing optional inputs. Do not list a whole repository.

Run from the installed skill directory, substituting absolute paths. The output parent must exist and the run directory must be new.

```sh
python3 -B scripts/brief.py prepare /path/to/input/brief.json /path/to/private/run-01
python3 -B scripts/brief.py verify /path/to/private/run-01
```

## Hand off and verify

- Each candidate has `PROMPT.md` and `inputs/`. File bytes are preserved. The two profiles order the assignment and material inventory differently. Read the actual source files with the brief. Where an inline source is required, follow the session guide and record the actual outgoing text separately.
- Keep a trusted copy of the top-level `manifest.json` with the coordinator. Transfer only one candidate's folder to its own environment. Do not expose the parent directory. Use the exact prepared prompt. Store outputs under the candidate's `result/`.
- Re-run `verify` before dispatch and after the run. Check transferred copies against the trusted hashes if the runtime uses separate storage. A nonzero exit means the packet needs attention. Inspect the differing input, correct the original brief and prepare a new run in an unused directory. Keep prior evidence.
- Verification covers input files, prompt bytes and expected run entries. It does not evaluate outputs, authenticate the manifest, classify source contents or isolate a session. Use trusted local folders. A candidate can still learn the same idea as another from shared references.
