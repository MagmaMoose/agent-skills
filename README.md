# agent-skills

Shared agent workflows for the MagmaMoose stack, packaged for Claude Code and Codex.

This repository keeps one source of truth for PR review, local diff review, PR triage, PR and issue sweeps, post-gate security and quality review, documentation sync, docs anonymisation, Kubernetes platform audit, Kubernetes observability stacks, codebase prune, architecture diagrams, tvOS SwiftUI, and context optimisation, and welcome-back report work. Claude Code uses the `.claude-plugin` marketplace plus `commands/`, Codex uses the `.codex-plugin` manifest plus `skills/`, and the actual workflow logic lives in `shared/`.

Do not fork these workflows per project. Put project-specific rules in the target repository's `CLAUDE.md`, `AGENTS.md`, `CONTRIBUTING.md`, or relevant `README.md` files. The adapters instruct agents to read those files before acting and to treat explicit hard rules as blockers.

## Workflows

Every workflow is named `{noun}-{verb}`: the thing it acts on, then what it does to it. New workflows follow the same rule.

| Workflow | Claude Code command | Codex skill |
| --- | --- | --- |
| PR review | `/mm:pr-review` | `pr-review` |
| Local diff review | `/mm:diff-review` | `diff-review` |
| PR triage | `/mm:pr-triage` | `pr-triage` |
| PR purge | `/mm:pr-purge` | `pr-purge` |
| Issue sweep | `/mm:issue-sweep` | `issue-sweep` |
| Chargate security review | `/mm:chargate-security-review` | `chargate-security-review` |
| Brimyr quality review | `/mm:brimyr-quality-review` | `brimyr-quality-review` |
| Docs sync | `/mm:docs-update` | `docs-update` |
| Docs anonymisation | `/mm:docs-anonymise` | `docs-anonymise` |
| Kubernetes audit | `/mm:k8s-audit` | `k8s-audit` |
| Kubernetes workload hardening | `/mm:k8s-workloads` | `k8s-workloads` |
| Kubernetes observability stack | `/mm:k8s-observability-stack` | `k8s-observability-stack` |
| Codebase prune | `/mm:codebase-prune` | `codebase-prune` |
| tvOS SwiftUI | `/mm:swiftui-build` | `swiftui-build` |
| macOS SwiftUI | `/mm:macos-swiftui` | `macos-swiftui` |
| Context stack | `/mm:context-optimise` | `context-optimise` |
| Global context | `/mm:global-context-optimise` | `global-context-optimise` |
| Brag profile | `/mm:brag-profile` | `brag-profile` |
| MikroTik RouterOS | `/mm:mikrotik-routeros` | `mikrotik-routeros` |
| Architecture diagram | `/mm:diagram-draw` | `diagram-draw` |
| Welcome-back report | `/mm:catchup-write` | `catchup-write` |
| Email writing | `/mm:email-write` | `email-write` |
| Photo object removal | `/mm:photo-erase` | `photo-erase` |

`pr-review` lands one consolidated review. It enforces the target repository's own rules and no one
else's, read from the base branch so a pull request cannot rewrite the rules it is graded by:
`CLAUDE.md`, `AGENTS.md`, `CONTRIBUTING.md`, and Copilot's `.github/copilot-instructions.md` and
path-scoped `.github/instructions/*.instructions.md`, so a team moving from Copilot keeps its
review rules. It checks the change against its linked issue (what was asked, what was done, what
was added that nobody asked for). The summary lists every inline finding on one line under its
bottom line. Each blocking or should-fix finding is kept only after the review has tried to refute
it. Each inline comment opens with a short bold title and stays under 100 words, a mistake repeated
across files is one comment listing the others, and what was not reviewed sits in a collapsed
Review scope block of four lines at most, with the merge risk. A collapsed walkthrough says what
changed per group of files, with a Mermaid sequence diagram when the change reroutes a flow between
three or more components, and a collapsed prompt restates the findings for a coding agent to fix
on the branch. Other reviewers' open threads get one line each saying whether the review agrees. A
re-review answers the one before it as a delta: it resolves its own threads a later commit fixed,
lists the ones still open instead of posting them again, and marks a new finding on an unchanged
line as previously missed. When Nievah gives security or quality a section of its own, the review
leaves that area to the section.

`diff-review` gives the change on your machine the review `pr-review` would give its pull request,
before you push it. By default it covers everything since the branch left the base branch: commits,
staged and unstaged edits, and new files git doesn't track yet; `--uncommitted`, `--staged`,
`--base <ref>` and paths narrow it. It uses the same dimensions, repository rules and severities, and
adds what only shows before a push: a file the change needs that git won't take along, leftovers,
secrets, and files that shouldn't be in the repository. It prints its findings and stops. Nothing is
edited, staged or posted, and it needs no pull request and no network beyond the model.

`pr-purge` clears every open pull request in a GitHub organisation, so none is left to worry
about: each ends merged, or closed with a reason, or open with the exact thing only the owner
can do. It inventories them in one query and fixes the causes many PRs share before touching any
single one (a runner pool that claims jobs it cannot run, a gate Dependabot runs cannot pass), then
works each PR: rebases and triages the keepers, closes duplicates, and checks an agent-written PR's
premise against reality before merging it, because a green PR can still fix something that is not
there. PRs that apply infrastructure on merge are merged only after their plan has been read, and
the issues that would make an issue-to-PR agent re-open a closed PR are settled too.

`issue-sweep` does the same for issues: by default the ones assigned to you, across every
repository on the host. Each ends closed with a reason (done, superseded, not planned, or moved
to the team that owns it) or open with a dated state comment and the board column that matches
it. It decides from the default branch and the live system rather than the column a card sits in,
because boards drift: a "To Do" card can be shipped work and an "In progress" card can be a PR
that merged last week. It sorts issues before verifying them (PR-tracking issues, agent-stuck
issues, work streams, audits, old backlog, requests someone is waiting on), looks for the one
cause behind many stuck issues, and can fan the read-only verification out to agents while
posting every comment itself, so the voice stays the owner's.

`chargate-security-review` runs once the Chargate gate has finished and reviews the same diff Chargate
just scanned — for the things a scanner structurally cannot find. Chargate matches patterns; this reads the
change. Anything Chargate already reported is suppressed as a duplicate, so what it posts is by construction
the additive half: the finding with no rule id behind it. It replies to Chargate's own PR summary comment, in
a comment carrying its own hidden marker so a re-run patches that comment instead of dribbling a second one,
and it carries its findings in a machine-readable block that `pr-triage` reads. In section mode it posts
nothing and writes the Security section of Nievah's review instead, one line when it has nothing to add, and
on a repository without Chargate it reviews on its own rather than stopping.

`brimyr-quality-review` does the same job after the Brimyr gate. Brimyr measures two things: whether the
lines a PR changed are covered, and — optionally, report-only unless a threshold is set — how many net-new
quality findings the change introduced. The review reads whether the tests covering those lines actually
assert anything, whether the change is one a maintainer would want to maintain, and which of the net-new
findings the gate counted but blocked on none of are worth acting on here. Brimyr posts its consolidated
comment only when the calling workflow asks it to, so the review degrades on purpose: it finds the gate
comment by marker where there is one and posts its own standalone comment where there is not, and says which
of the two happened rather than assuming. In section mode it writes the Quality section of Nievah's review
instead of a comment, the same way the security review does.

`docs-update` brings a repository's `./docs` (MkDocs) into agreement with the code. It does both
halves of the job: fixing what the recent changes made wrong, and sweeping the whole codebase
against a 32-surface checklist so gaps that were never documented stop being invisible. It also
holds the pages to an explain-first bar: a landing page that says what problem the tool solves,
who it's for and what a first run looks like, one job per page, and a stranger test that fails
the run when a fresh reader can't answer those three questions. For a suite member it writes
integration pages, one per sibling tool, and for a house tool it keeps `capability.json`, the
declaration the MagmaMoose docs MCP's `find_capability` answers from. Every run ends with a
coverage matrix that gives each surface a status, so "we didn't look there" can't hide.

`docs-anonymise` is the human half of
[docs-distributor](https://github.com/MagmaMoose/docs-distributor), which publishes private
documentation into a public docs site through a private mapping and a deterministic leak gate.
The tool never decides what is sensitive; this workflow does. It holds the replace-or-keep
policy and the placeholder scheme, triages a sync the novelty gate blocked (read the private
proposal, decide each term, write rules that survive the gate, prove them with an offline plan),
and onboards a new source. Its first rule is that a real value never reaches public text, and
neither does a pointer to where a leak is: not a commit, a PR body, an issue or a comment.

`k8s-audit` audits a Kubernetes platform against a world-class bar. It is built on one rule that
most audits get wrong: a repository audit and a live-cluster audit find different things, so it does
both. The repository describes intent, the cluster describes reality, and the gap between them is
where the severe findings live. A repo can be clean, reviewed and fully GitOps-managed while
production has had no alert delivery for a week. The run starts with a single read-only harvest per
cluster so every agent reads the same instant of state, then verifies the load-bearing facts by hand
before fanning out across thirteen dimensions, each found and then adversarially refuted. It ends
with a ranked deliverable that leads with what is genuinely world-class, classifies every finding
(including `falsely-claimed-fixed`, for the ones a document says are done and the cluster says are
not), and lists the merge-ordering hazards among the open remediation PRs.

`k8s-workloads` hardens and right-sizes the Kubernetes workloads one repository deploys, by editing
the manifests it owns. It checks each workload against the Pod Security Standards' `restricted`
profile, health probes, disruption budgets, spread and graceful shutdown, and sizes resources from
measured usage the way KRR's `simple` strategy does: the CPU request at the 95th percentile, and
memory at the peak plus 15%, from at least a week of data for that environment. Its rule is that a
running workload is never traded for a tidier manifest. A setting changes only when the repository
or the cluster evidence shows it is safe, such as a numeric non-root `USER` before `runAsNonRoot` or
an endpoint that exists before a probe, and everything else goes in the report. Nievah runs it as a
scheduled maintenance skill, with the cluster evidence from HolmesGPT.

`k8s-observability-stack` deploys, reviews or scaffolds an HA metrics, logs and traces stack on any
Kubernetes cluster from one fixed reference architecture: Prometheus with Thanos, Loki, Tempo,
OpenTelemetry collectors, Alertmanager and Grafana, with pluggable object storage (Azure Blob, S3,
GCS, OCI, SeaweedFS or any S3-compatible store) and notification sinks (Teams, Slack, PagerDuty,
Opsgenie, email, webhook). Output is Flux `HelmRelease` and `Kustomization` manifests by default, or
plain Helm values with an install order. It is built on the observation that this kind of stack looks
healthy on day one whether or not it is configured correctly, so the core of the workflow is sixteen
invariants that each cost real data or a real outage when broken: one Thanos compactor per bucket,
no offline deduplication, sidecar-safe Prometheus retention, discovery of every replica, a Watchdog
that reaches an external heartbeat, a stateless Grafana, and the rest. It refuses to generate config
that breaks one, sizes every PersistentVolume as working state because history lives in object
storage, verifies chart versions and version-dependent behaviour upstream during the run (Tempo 3
dropped multi-replica monolithic mode; Loki, Tempo and Grafana charts moved to grafana-community),
and always writes an operator README with the node drain procedure, upgrade order and a post-deploy
validation checklist.

`swiftui-build` covers changes to a tvOS SwiftUI target. Roughly a quarter of SwiftUI is
`@available(tvOS, unavailable)`, so the workflow is built around a `swiftc -typecheck` sweep
against the tvOS SDK that runs in seconds with no simulator: a change gets proven to compile
instead of asserted. It then covers the quieter tier, where an API compiles on tvOS and no D-pad
gesture can ever reach it.

`mikrotik-routeros` covers any code that touches a MikroTik router — a script that runs on the
device, a service that collects from one, a check that scores it, or an operation performed on it.
It exists because RouterOS punishes plausible guesses in a way that is hard to catch: the scripting
language returns `nil` rather than raising, so a wrong property name yields an empty string and
reads as "the device did not report that"; `/tool fetch` truncates at 64 KB, and at 4 KB for a
response read on RouterOS 6; concatenating an array-valued property with `.` distributes across the
elements instead of joining, silently corrupting whatever payload was being built; and
`check-certificate` defaults to `no`, so a fetch that omits it hands its bearer token to whoever
answers. The reference was researched against MikroTik's own documentation and changelogs and then
independently fact-checked, which found roughly one claim in four to be wrong — invented property
names, invented command flags, version gates with nothing behind them — all of them plausible
enough to ship. Those corrections are inline. The skill also carries the rules that keep a remote
router reachable: every mutating command gets a lockout rating, the commit-confirm pattern is
preferred over an instruction to be careful, and nothing the network sends is ever executed.

`macos-swiftui` covers changes to a macOS SwiftUI target, and exists because the tvOS workflow's
hard-won rules are the wrong ones here: there is no focus engine, and almost nothing is
unavailable. What bites on macOS instead is the frozen window. `Task.detached` does not detach when
its closure is written inside a `@MainActor` method under the Swift 5 language mode, so filesystem
work runs on the main thread with no error and no warning — measured at 1722 of 1722 samples parked
in `contentsOfDirectory`. Underneath that sits a permission model that denies by hanging: a read of
a TCC-protected folder blocks inside `open(2)` and never returns, so there is nothing to catch. The
workflow pairs the `swiftc -typecheck` sweep with `sample <pid>` as the cheap proof that the main
thread is free, and carries the permission keys, the signing rules that make grants evaporate on
every ad-hoc rebuild, and the native-app expectations an iOS habit skips.

`codebase-prune` reduces the amount of code a maintainer has to hold in their head, in a repository
that has accumulated years of it, without changing what the software does. It is built on the rule
every cleanup gets wrong: **"unused" is a hypothesis, not a finding.** A dead-code tool only answers
"is this reachable from the entrypoints I was told about, through the edges I can see", and in a
legacy repo both halves are wrong. The entrypoint list misses cron entries, queue consumers, webhook
targets, Dockerfile `CMD` and CI-only scripts; the edges are invisible wherever the system dispatches
on strings, which is every DI container, decorator, dynamic import, ORM hook and handler name stored
in a database. So tool output is a candidate list, and every candidate climbs an evidence ladder,
from the compiler through a full-text sweep of *every* tracked file to git history and external
consumers, before anything is deleted. The run is judged on its false-positive rate rather than its
coverage, because four wrong findings out of thirty means nobody reads the other twenty-six and the
real dead code then survives forever.

Its highest-value output is not a deletion at all. `wiring-bug` is the verdict for code that was
*meant* to be reachable and is not: a route never registered, a flag branch that can never be true,
an authorisation check nothing calls. Those are bugs, sometimes vulnerabilities, and they only turn
up because someone went looking for dead code. The workflow also refuses the usual scoreboard: lines
deleted is never the headline, because deleting a test file wins on that metric and collapsing a
four-file indirection chain into one direct call often adds lines while being worth far more. It
reports hop chains per flow instead, carries the list of abstractions it deliberately did **not**
collapse (test seams, vendor boundaries, security boundaries), and ships everything as ranked,
independently revertible slices with the restore recipe in each commit body.

`context-optimise` installs a five-layer context stack in a repository so later agent sessions
there start with more signal and fewer wasted tokens: a `PROJECT_INDEX.json` structural map loaded
on demand, a `CLAUDE.md` tier held under a measured token budget, noise and access control that
acts before output reaches the context window, somewhere for session memory to land, and a `./docs`
skeleton that `docs-update` fills later. It is built on the distinction most context cleanups miss:
the goal is signal per token, not fewer tokens. Deleting the footguns file measures as a win in the
current session and costs the same bug three more times next month, so an existing `CLAUDE.md` is
never trimmed away, only folded in, and the run reports line by line what moved where. A re-run on
a repository whose stack is still accurate changes nothing, not even the index's `generated` date,
so a scheduled refresh has nothing to commit.

`global-context-optimise` does the same job for the user-level setup that every session on a
machine inherits: global instructions and rules, the skill and command listing, plugins, MCP
servers and account connectors, hook output, and per-project memory indexes. It installs nothing.
It measures the default context with the agent's own report, once from an empty directory and once
from each directory where most sessions start, then moves procedures out of the always-loaded tier
behind a pointer, archives duplicates, and rewrites memory indexes into pointers. Every removal of
a skill, plugin, server, connector or hook goes back to the user as their call, with its measured
cost. Rules the user wrote are never dropped, and anything that authenticates, signs or fetches
secrets is left exactly as it is.

`brag-profile` puts a cache in front of the launch-video workflow so a repository pays for brand
and product discovery once rather than on every run. A launch video needs a narrow, slow-moving
set of facts: the palette, the faces, the marketing copy word for word, which two or three
screens carry the product's flow, and which sentences the product is allowed to say out loud.
`scripts/brag-harvest.sh` extracts those read-only into seven small files, and the run writes
`.claude/brag/profile.md` into the target repository beside a saved composition template and an
append-only ledger of the failures that cost round trips.

The section that pays for it is the design tokens. A mature house token file can carry a
paragraph of rationale per token, so the obvious grep returns tens of thousands of tokens of
prose to recover fifteen hex values; the harvest strips the comments and keeps the values. The
section that matters most is the other one: `50-constraints.txt` collects the claim modules and
the copy rules, because a launch video is public and permanent and the rule about what a product
may assert is usually written in exactly one file that a run reading only the landing page would
never open. The claimed saving is deliberately modest, about a third off a repeat run, and none
of it comes from skipping verification — on the run it was measured against, the visual pass
caught four defects that no automated gate reported.

`catchup-write` writes the report a colleague wants on their first morning back from leave:
what shipped, what was discussed, what is waiting for them, opening with a short animated recap.
It drives the [catchup](https://github.com/MagmaMoose/catchup) CLI rather than the connector
tools, because one calendar search alone returns tens of thousands of characters of attendee
lists. The CLI filters and counts in code and hands the writer a pack cut to about 28k tokens.
Privacy is enforced where the data is collected, not in the prompt. Only meetings the colleague
was invited to, chats they are in and channels they post in are read, so the user's own
one-to-ones never reach the page. Meeting notes come from Grimoire, including Teams transcripts
downloaded by hand where a tenant blocks transcript access.

`email-write` drafts an email, chat message or letter for the user to send, in their own voice.
It starts from a sample they have approved, kept in their global agent instructions, a personal
voice skill or memory, and otherwise falls back to short, polite defaults: specific thanks, the
facts the reader can't know, the professional call left with the reader, one ask with "please",
and their questions answered with exact facts. Messages that ask for something or push back get a
planning pass first, and every draft gets a de-AI pass when those tools are installed. It never
sends anything itself.

`photo-erase` removes people or objects from a photo and fills the gap from the rest of the same
photo. The agent reads coordinates off zoomed, gridded crops and writes a small JSON spec: what to
remove, what to keep, what never to copy into the gap, which straight lines must carry through it,
and any soft cast shadow to lift. It checks the masks painted over the photo before filling, then
inspects every fill zoomed in next to the original and fixes the spec, not the pixels, until
nothing is left behind. The fill copies texture rather than generating it, so it can't invent what
the object hid, such as a face or text, and the workflow says so instead of handing over a smear.
It writes a new file and never touches the original.

### Renamed workflows

`update-docs` is now `docs-update` and `tvos-swiftui` is now `swiftui-build`, so every workflow reads `{noun}-{verb}`. `pr-sweep` is now `pr-purge`. The old names still resolve as deprecated aliases that forward to the new ones, so existing headless installs and scripts keep working. They will be removed in a future release; move to the new names.

The Claude plugin itself is now `mm` (it was `claude-skills`), so every command is `/mm:{workflow}`. An existing install has to be swapped:

```bash
claude plugin uninstall claude-skills@magmamoose
claude plugin marketplace update magmamoose
claude plugin install mm@magmamoose
```

Headless images and CLAUDE.md files that call `/claude-skills:...` need the same change.

## Compatibility

| Agent | Uses | Install source |
| --- | --- | --- |
| Claude Code | `.claude-plugin` + `commands/` | `claude plugin marketplace add magmamoose/agent-skills` |
| Codex | `.codex-plugin` + `skills/` | `codex plugin marketplace add magmamoose/agent-skills` |
| Shared logic | `shared/*.md` | same repo |

If you installed this repository before it was renamed from `claude-skills`, update your marketplace reference to `magmamoose/agent-skills`.

## Install

### Claude local install

```bash
claude plugin marketplace add magmamoose/agent-skills
claude plugin install mm@magmamoose
```

Invoke the Claude commands with:

```text
/mm:diff-review
/mm:pr-review 123
/mm:pr-triage 123
/mm:chargate-security-review 123
/mm:brimyr-quality-review 123
/mm:docs-update
/mm:k8s-audit
/mm:codebase-prune
/mm:swiftui-build 42
/mm:context-optimise
```

### Claude headless / in-cluster install

The same two CLI calls work non-interactively at image-build time, after the `claude` CLI is installed:

```Dockerfile
RUN npm install -g @anthropic-ai/claude-code \
 && claude plugin marketplace add magmamoose/agent-skills \
 && claude plugin install mm@magmamoose
```

Then the worker can run, for example:

```bash
claude -p "/mm:pr-review 123"
```

`diff-review` works the same way from a terminal or a script. Its report starts with
`Verdict: blocking`, `Verdict: should-fix` or `Verdict: clean`, so a hook can act on it. As
`.git/hooks/pre-push`, this stops a push with a blocking finding, and lets it through when the
review could not run:

```bash
#!/bin/sh
# Nothing to review when the push only deletes branches or tags.
pushing=
while read -r _ local_sha _ _; do
  case "$local_sha" in *[!0]*) pushing=1 ;; esac
done
[ -n "$pushing" ] || exit 0
report=$(claude -p "/mm:diff-review") || exit 0
echo "$report"
case "$report" in "Verdict: blocking"*) exit 1 ;; esac
```

The hook reviews what is on your machine, not what the push carries: uncommitted edits in the
working tree are reviewed too, so an unrelated edit can block a push. It also runs a model on
every push, tag pushes included, so expect each push to wait for the review. Pass `--base <ref>`
if the repository has no `origin/HEAD`, `main` or `master`, or commits are left out (the script
warns when that happens).

### Codex marketplace install

```bash
codex plugin marketplace add magmamoose/agent-skills
codex plugin add agent-skills@magmamoose
```

Codex invocation examples:

```text
Use the diff-review skill on my uncommitted changes.
Use the pr-review skill on PR 123.
Use the pr-triage skill on PR 123.
Use the chargate-security-review skill on PR 123.
Use the brimyr-quality-review skill on PR 123.
Use the docs-update skill to sync ./docs with the code.
Use the k8s-audit skill to audit the production cluster.
Use the codebase-prune skill on this repo.
Use the swiftui-build skill on issue 42.
Use the context-optimise skill to set up the context stack in this repo.
```

## Repository layout

```text
.
├── .claude-plugin/
├── .codex-plugin/
├── commands/
├── skills/
├── shared/
├── scripts/
├── README.md
├── LICENSE
└── .gitignore
```

Every script is resolved by its workflow under `${CLAUDE_PLUGIN_ROOT}/scripts/`, `.claude/scripts/`,
or `scripts/`, with a documented fallback when it isn't present. `build-review-payload.py`,
`reply-to-threads.py`, `local-diff.py` and `docs-audit.py` are stdlib-only Python 3. `photo-erase.py` is the one
exception: image work needs NumPy, SciPy, Numba and Pillow, so it declares them inline (PEP 723)
and runs with `uv run`, which fetches them into a throwaway environment and installs nothing.

`scripts/build-review-payload.py` assembles and validates the single GitHub review payload
for `pr-review`, so review bodies and inline comments are written as plain Markdown instead of
hand-escaped JSON. It adds the one-line findings list under the bottom line and refuses an
inline comment over 100 words of prose. `pr-review` falls back to a hand-written payload when
it's missing.

`scripts/reply-to-threads.py` posts `pr-triage`'s replies: once per review thread, never as a
new thread, skipping threads that are gone, resolved or already answered.

`scripts/local-diff.py` collects the change for `diff-review` and writes it to a file inside the
git directory. It adds new files through a copy of the index, so what you have staged stays as it is,
names credential files without showing them, and doesn't run the repository's diff drivers, since one
that decrypts would put the secret in the diff.

```bash
python3 scripts/local-diff.py --staged
```

`scripts/docs-audit.py` does the mechanical half of `docs-update`: nav and page parity, broken
relative links, dead heading anchors, source-anchor staleness (pages whose code moved on without
them), stub pages, missing code-fence languages, banned filler phrases and em-dashes, and
credential-shaped strings that must never reach a published page.

```bash
python3 scripts/docs-audit.py audit --root . --strict
```

`scripts/k8s-harvest.sh` does the evidence half of `k8s-audit`: one read-only dump of a cluster to
files, covering nodes and their capacity-versus-allocatable gap, pod state and container-level
failure reasons, rendered placement, requests/limits/QoS, networking, storage, backups, admission
webhooks and their failure policies, RBAC, GitOps reconciliation, running images, and an
object-count-per-kind table for spotting datastore bloat. Absent CRDs are recorded rather than
fatal, and secret values are never harvested.

```bash
scripts/k8s-harvest.sh <kube-context> ./harvest/prod
```

`scripts/cruft-harvest.sh` does the evidence half of `codebase-prune`: one read-only dump of a
repository to files, covering the inventory and entrypoint set, churn and the date each file was
last touched, unused dependencies and unreferenced symbols from whichever analysers are installed,
duplication and complexity, TODO and commented-out-code markers, skipped tests and tests that assert
nothing, env vars read but never declared (and declared but never read), feature-flag references,
a public-symbol snapshot to diff after the prune, and committed build artefacts. The file universe
is `git ls-files`, so `.gitignore`, vendored trees and build output are excluded for free. It never
writes inside the repo, never installs anything, and never runs a `--fix`; a missing tool is
recorded in `90-tooling.txt` rather than being fatal, because which dimensions had a real analyser
and which had only grep is itself a finding.

```bash
scripts/cruft-harvest.sh . ./harvest/cruft
```

`scripts/brag-harvest.sh` does the evidence half of `brag-profile`: one read-only dump of a
product's brand and copy facts, covering identity, CSS custom properties with their rationale
comments stripped, `@font-face` families and the local files behind them, verbatim marketing copy
read as whole text nodes rather than single lines, the screen inventory as names only, and the
claim modules and copy rules a public video must not contradict. The file universe is
`git ls-files`. It never writes inside the repo, never installs anything and never starts the
app; a missing `python3` is recorded in `90-tooling.txt` and the extraction falls back to grep,
which is noisier, so the reader can tell how much to trust each section.

```bash
scripts/brag-harvest.sh . ./harvest/brag
```

`scripts/photo-erase.py` does the pixel work of `photo-erase`. `grid` writes a zoomed crop with a
labelled pixel grid and, given a spec, paints its masks and the fill window over the photo. `fill`
is multi-scale PatchMatch with EM voting, guided by position and by the spec's straight edges, with
an optional lift for a soft cast shadow and a tone match at the border of the gap. It works at any
size (about ten seconds at 12 MP), keeps the EXIF data and colour profile, bakes in the rotation and
refuses to overwrite the original. `selftest` fills a synthetic photo and checks that the fill stays
on the right side of an edge, never changes a kept pixel, copies nothing marked avoid and lifts the
shadow.

```bash
uv run scripts/photo-erase.py selftest
```

## License

MIT © Caleb Sargeant
