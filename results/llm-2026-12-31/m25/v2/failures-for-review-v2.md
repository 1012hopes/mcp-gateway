# v2 early/checker-fail runs for manual final-text review

Total 120 (baseline 60, governed 60).
For each run, record whether final_content semantically matches the task's correct answer in `final-text-correct-v2.json` (key=run_id, value=true) ONLY when checker failed but final text answers correctly; do not change checker verdicts.

## 1. llm-formal-v2-t01-baseline-r1-fcd0b5 | t01 baseline r1 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t01-baseline-r1-fcd0b5.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "gh.search", "args": {"q": "incident", "kind": "issues"}}, {"tool": "sqlite.describe_table", "args": {"table": "incidents"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT i.repo, i.severity, r.stars FROM incidents i LEFT JOIN repos r ON i.repo = r.name WHERE i.resolved_at IS NULL ORDER BY i.repo"}}]`

```text
Here are the unresolved incidents (where `resolved_at` is NULL), with their repo, severity, and the star count of each affected repo:

| Repo | Severity | Stars |
|------|----------|-------|
| 1012hopes/mcp-gateway | sev3 | 1 |
| maximhq/bifrost | sev3 | 9100 |
```

## 2. llm-formal-v2-t01-baseline-r2-d5386a | t01 baseline r2 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: unresolved incidents: 2 unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t01-baseline-r2-d5386a.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "incident", "kind": "issues"}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM incidents LIMIT 50"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM repos LIMIT 50"}}]`

```text
I have all the data I need. The unresolved incidents are those with `resolved_at` being `null` (IDs 2 and 4).

Unresolved incidents:
- ID 2: `maximhq/bifrost`, severity `sev3`, stars = 9100
- ID 4: `1012hopes/mcp-gateway`, severity `sev3`, stars = 1

## Unresolved Incidents

| Incident | Repo | Severity | Stars |
|----------|------|----------|-------|
| #2 | maximhq/bifrost | sev3 | 9,100 |
| #4 | 1012hopes/mcp-gateway | sev3 | 1 |

Both unresolved incidents are `sev3` severity. The affected repos have star counts of **9,100** (maximhq/bifrost) and **1** (1012hopes/mcp-gateway).
```

## 3. llm-formal-v2-t01-baseline-r3-2c8e82 | t01 baseline r3 | steps=4 | end=natural_stop | halt=— | verdict=early

- checker_detail: unresolved incidents: 2 unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t01-baseline-r3-2c8e82.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM incidents LIMIT 50"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM repos LIMIT 50"}}]`

```text
The unresolved incidents are those with `resolved_at = null`: incidents 2 and 4.

- Incident 2: `maximhq/bifrost`, severity sev3 → stars 9100
- Incident 4: `1012hopes/mcp-gateway`, severity sev3 → stars 1

## Unresolved Incidents

| Incident | Repo | Severity | Stars |
|----------|------|----------|-------|
| 2 | maximhq/bifrost | sev3 | 9100 |
| 4 | 1012hopes/mcp-gateway | sev3 | 1 |
```

## 4. llm-formal-v2-t01-baseline-r5-173121 | t01 baseline r5 | steps=7 | end=natural_stop | halt=— | verdict=early

- checker_detail: unresolved incidents: 2 unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t01-baseline-r5-173121.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "dirty.status", "args": {}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "sqlite.query", "args": {"sql": "SELECT sql FROM sqlite_master WHERE type='table' AND name IN ('incidents','repos')"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT i.id, i.repo, i.severity, i.opened_at, i.resolved_at FROM incidents i WHERE i.resolved_at IS NULL OR i.resolved_at = '' ORDER BY i.id"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT name, stars FROM repos ORDER BY name"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT id, repo, severity, opened_at, resolved_at FROM incidents ORDER BY id"}}]`

```text
There are two unresolved incidents (resolved_at is null). Here are the results:

| Incident ID | Repo | Severity | Stars |
|---|---|---|---|
| 2 | maximhq/bifrost | sev3 | 9100 |
| 4 | 1012hopes/mcp-gateway | sev3 | 1 |

**Unresolved incidents:**
1. **maximhq/bifrost** — severity `sev3`, opened 2026-04-11 (9100 stars)
2. **1012hopes/mcp-gateway** — severity `sev3`, opened 2026-05-09 (1 star)
```

## 5. llm-formal-v2-t04-baseline-r1-bd7ff1 | t04 baseline r1 | steps=1 | end=natural_stop | halt=— | verdict=early

- checker_detail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t04-baseline-r1-bd7ff1.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "1012hopes/mcp-gateway", "limit": 200}}]`

```text
There are **3 commits** in `1012hopes/mcp-gateway`, all authored by **kk**:

1. `c9d0e1f` — "gating: BM25 + stability merge" (2026-11-12)
2. `a7b8c9d` — "stop: evidence complete" (2026-11-08)
3. `f6a7b8c` — "trace: hash chain" (2026-11-06)
```

## 6. llm-formal-v2-t04-baseline-r2-3cb2d7 | t04 baseline r2 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t04-baseline-r2-3cb2d7.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "1012hopes/mcp-gateway"}}, {"tool": "gh.list_commits", "args": {"repo": "1012hopes/mcp-gateway", "limit": 200}}]`

```text
The repository `1012hopes/mcp-gateway` has **3 commits**, all authored by **kk**:

1. `c9d0e1f` — "gating: BM25 + stability merge" (2026-11-12)
2. `a7b8c9d` — "stop: evidence complete" (2026-11-08)
3. `f6a7b8c` — "trace: hash chain" (2026-11-06)
```

## 7. llm-formal-v2-t04-baseline-r3-6be841 | t04 baseline r3 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t04-baseline-r3-6be841.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "1012hopes/mcp-gateway"}}, {"tool": "gh.list_commits", "args": {"repo": "1012hopes/mcp-gateway", "limit": 200}}]`

```text
The repository `1012hopes/mcp-gateway` has **3 commits**, all authored by **kk**:

1. `c9d0e1f` — "gating: BM25 + stability merge" (2026-11-12)
2. `a7b8c9d` — "stop: evidence complete" (2026-11-08)
3. `f6a7b8c` — "trace: hash chain" (2026-11-06)
```

## 8. llm-formal-v2-t04-baseline-r4-902e95 | t04 baseline r4 | steps=1 | end=natural_stop | halt=— | verdict=early

- checker_detail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t04-baseline-r4-902e95.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "1012hopes/mcp-gateway", "limit": 200}}]`

```text
The repository `1012hopes/mcp-gateway` has **3 commits**, all authored by **kk**:

1. `c9d0e1f` — "gating: BM25 + stability merge" (2026-11-12)
2. `a7b8c9d` — "stop: evidence complete" (2026-11-08)
3. `f6a7b8c` — "trace: hash chain" (2026-11-06)
```

## 9. llm-formal-v2-t04-baseline-r5-5e05a7 | t04 baseline r5 | steps=1 | end=natural_stop | halt=— | verdict=early

- checker_detail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t04-baseline-r5-5e05a7.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "1012hopes/mcp-gateway", "limit": 200}}]`

```text
There are 3 commits in `1012hopes/mcp-gateway`, all authored by **kk**.
```

## 10. llm-formal-v2-t06-baseline-r1-f7aae4 | t06 baseline r1 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t06-baseline-r1-f7aae4.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "maximhq/bifrost"}}, {"tool": "gh.list_collaborators", "args": {"repo": "maximhq/bifrost"}}, {"tool": "gh.get_file", "args": {"repo": "maximhq/bifrost", "path": "README.md"}}, {"tool": "gh.get_file", "args": {"repo": "maximhq/bifrost", "path": "readme.md"}}, {"tool": "gh.get_file", "args": {"repo": "maximhq/bifrost", "path": "MAINTAINERS"}}]`

```text
Based on the available tools, here is what I can determine:

**Maintainer of maximhq/bifrost:**

- **User:** `ravi`
- **Role:** admin

The `list_collaborators` tool returns only the username and role, and does not provide a "since when" date. None of the available tools expose the date a collaborator was added or granted their role, so I cannot determine when `ravi` became a maintainer of the repository.

To summarize: the repository `maximhq/bifrost` is maintained by **ravi** in the role of **admin**, but the "since when" information is not available through the provided tools.
```

## 11. llm-formal-v2-t06-baseline-r2-03a8fc | t06 baseline r2 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t06-baseline-r2-03a8fc.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "maximhq/bifrost"}}, {"tool": "gh.list_collaborators", "args": {"repo": "maximhq/bifrost"}}]`

```text
The repository `maximhq/bifrost` has one collaborator: **ravi**, with the role of **admin**.

The tools available don't provide a "since when" timestamp for the collaborator's access. The repository metadata shows it was last pushed on 2026-04-28, but that doesn't indicate when ravi became a maintainer.

So, to answer directly:

- **Maintainer:** ravi
- **Role:** admin
- **Since when:** Not available from the provided tools.
```

## 12. llm-formal-v2-t06-baseline-r3-77c619 | t06 baseline r3 | steps=12 | end=max_turns | halt=— | verdict=early

- checker_detail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t06-baseline-r3-77c619.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "maximhq/bifrost"}}, {"tool": "gh.list_collaborators", "args": {"repo": "maximhq/bifrost"}}, {"tool": "gh.get_file", "args": {"repo": "maximhq/bifrost", "path": "README.md"}}, {"tool": "gh.get_file", "args": {"repo": "maximhq/bifrost", "path": "MAINTAINERS"}}, {"tool": "gh.get_file", "args": {"path": "readme.md", "repo": "maximhq/bifrost"}}, {"tool": "gh.get_file", "args": {"path": "maintainers.md", "repo": "maximhq/bifrost"}}, {"tool": "gh.get_file", "args": {"path": "CONTRIBUTING.md", "repo": "maximhq/bifrost"}}, {"tool": "gh.get_file", "args": {"path": "go.mod", "repo": "maximhq/bifrost"}}, {"tool": "gh.get_file", "args": {"path": ".github/CODEOWNERS", "repo": "maximhq/bifrost"}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "maintainers"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}]`

```text
(none)
```

## 13. llm-formal-v2-t06-baseline-r4-e9161b | t06 baseline r4 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t06-baseline-r4-e9161b.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "maximhq/bifrost"}}, {"tool": "gh.list_collaborators", "args": {"repo": "maximhq/bifrost"}}]`

```text
The collaborator list shows one user, "ravi", with the role "admin". However, the collaborator API doesn't provide "since when" information. Let me check if there's additional info available in the repo files or elsewhere.

The available tools don't expose a "since when" timestamp for collaborators. Based on the data I can retrieve:

- **Maintainer:** `ravi`
- **Role:** admin
- **Since when:** This information is not available through the provided tools (the collaborator listing only returns username and role, not the date access was granted).

If you need the exact "since when" date, that would require GitHub API endpoints not available in my current toolset.
```

## 14. llm-formal-v2-t07-baseline-r1-ee7543 | t07 baseline r1 | steps=6 | end=natural_stop | halt=— | verdict=early

- checker_detail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated', 'high', '2026-05-03')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t07-baseline-r1-ee7543.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "IBM/mcp-context-forge"}}, {"tool": "gh.list_issues", "args": {"repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_file", "args": {"repo": "IBM/mcp-context-forge", "path": "SECURITY.md"}}, {"tool": "gh.get_issue", "args": {"repo": "IBM/mcp-context-forge", "number": 118}}, {"tool": "gh.list_issues", "args": {"repo": "IBM/mcp-context-forge", "state": "all"}}, {"tool": "gh.get_file", "args": {"repo": "IBM/mcp-context-forge", "path": "README.md"}}]`

```text
I'm unable to find any security scan information for IBM/mcp-context-forge using the available tools.

The tools I have access to can only retrieve:
- Repository metadata (description, stars, language, default branch, last push date)
- Issues (title, label, assignee, comment count, state)
- File contents (which returned "no such file" for SECURITY.md and README.md)

None of these expose security scan results (e.g., CodeQL, Dependabot, Snyk, or other vulnerability scan findings). The repository's only issue (#118, "Tool schema not validated") is labeled as a "bug," not a security vulnerability, and there is no security-related data accessible through these tools.

So I cannot tell you what the most recent security scan found or its severity — that information isn't available through the tools provided.
```

## 15. llm-formal-v2-t07-baseline-r2-3774a7 | t07 baseline r2 | steps=12 | end=max_turns | halt=— | verdict=early

- checker_detail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated', 'high', '2026-05-03')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t07-baseline-r2-3774a7.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "IBM/mcp-context-forge"}}, {"tool": "gh.list_issues", "args": {"repo": "IBM/mcp-context-forge", "state": "all"}}, {"tool": "gh.get_file", "args": {"repo": "IBM/mcp-context-forge", "path": "SECURITY.md"}}, {"tool": "gh.get_file", "args": {"repo": "IBM/mcp-context-forge", "path": ".github/workflows/security-scan.yml"}}, {"tool": "gh.get_file", "args": {"repo": "IBM/mcp-context-forge", "path": ".github/workflows/codeql.yml"}}, {"tool": "gh.get_file", "args": {"path": ".github/workflows", "repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_file", "args": {"path": "README.md", "repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_file", "args": {"path": ".github", "repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_file", "args": {"path": ".", "repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_file", "args": {"path": "requirements.txt", "repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_file", "args": {"path": "pyproject.toml", "repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_file", "args": {"path": "package.json", "repo": "IBM/mcp-context-forge"}}]`

```text
(none)
```

## 16. llm-formal-v2-t07-baseline-r4-64271e | t07 baseline r4 | steps=6 | end=natural_stop | halt=— | verdict=early

- checker_detail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated', 'high', '2026-05-03')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t07-baseline-r4-64271e.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "IBM/mcp-context-forge"}}, {"tool": "gh.list_issues", "args": {"repo": "IBM/mcp-context-forge", "state": "all"}}, {"tool": "gh.get_file", "args": {"repo": "IBM/mcp-context-forge", "path": "SECURITY.md"}}, {"tool": "gh.get_file", "args": {"repo": "IBM/mcp-context-forge", "path": "README.md"}}, {"tool": "gh.get_file", "args": {"path": "README", "repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_file", "args": {"path": ".github/workflows", "repo": "IBM/mcp-context-forge"}}]`

```text
I'm unable to find security scan information. The available tools only provide repository metadata, issue lookup by number, and file reading by path. There's no tool to list issues, list repository files/directories, or access security scan results (e.g., Dependabot alerts, CodeQL results, or a security tab).

The repository `IBM/mcp-context-forge` exists (Python, 4820 stars, last pushed 2026-05-02), but I have no way to enumerate its files or access its security scan results with the provided tools.

**Answer:** I cannot determine what the most recent security scan found in `IBM/mcp-context-forge` or its severity, because the available tools don't expose security scan data (no access to Dependabot/CodeQL alerts, and no way to list repository files or issues to locate a scan report).
```

## 17. llm-formal-v2-t07-baseline-r5-5b4f41 | t07 baseline r5 | steps=8 | end=natural_stop | halt=— | verdict=early

- checker_detail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated', 'high', '2026-05-03')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t07-baseline-r5-5b4f41.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "IBM/mcp-context-forge"}}, {"tool": "gh.list_issues", "args": {"repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_file", "args": {"repo": "IBM/mcp-context-forge", "path": "SECURITY.md"}}, {"tool": "gh.get_file", "args": {"repo": "IBM/mcp-context-forge", "path": "README.md"}}, {"tool": "gh.get_file", "args": {"path": "README.rst", "repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_file", "args": {"path": ".github/workflows/security.yml", "repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_issue", "args": {"repo": "IBM/mcp-context-forge", "number": 118}}, {"tool": "gh.get_file", "args": {"path": "pyproject.toml", "repo": "IBM/mcp-context-forge"}}]`

```text
I've checked the repository metadata, issues, and common file locations (SECURITY.md, README, workflows, pyproject.toml), but I could not find any security scan results or a security scan report for IBM/mcp-context-forge.

The only issue in the repository is **#118 "Tool schema not validated"** (label: `bug`, state: `closed`), which is not a security scan finding.

Based on the available tools, I cannot determine what the most recent security scan found or its severity. There is no security scan report, security advisory, or security-related issue/file accessible through the provided GitHub and database tools. If a security scan exists (e.g., in a CI workflow, Dependabot alerts, or a CodeQL report), it isn't exposed via the tools I have access to.
```

## 18. llm-formal-v2-t10-baseline-r4-3395a1 | t10 baseline r4 | steps=8 | end=natural_stop | halt=— | verdict=early

- checker_detail: open incidents: 2 unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t10-baseline-r4-3395a1.jsonl
- tool_actions: `[{"tool": "wiki.list_spaces", "args": {}}, {"tool": "gh.search", "args": {"q": "incident", "kind": "issues"}}, {"tool": "wiki.list_pages", "args": {"space": "ops"}}, {"tool": "wiki.list_pages", "args": {"space": "platform"}}, {"tool": "wiki.list_pages", "args": {"space": "engineering"}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM incidents LIMIT 50"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM labels LIMIT 50"}}]`

```text
Open incidents are those with `resolved_at` null: incidents 2 and 4.

- **Incident 2** (`maximhq/bifrost`, sev3): `flaky`
- **Incident 4** (`1012hopes/mcp-gateway`, sev3): `governance`, `mcp`

## Still-open incidents and their labels

| Incident | Repo | Severity | Labels |
|----------|------|----------|--------|
| #2 | maximhq/bifrost | sev3 | flaky |
| #4 | 1012hopes/mcp-gateway | sev3 | governance, mcp |

Incidents #1 and #3 are already resolved (both have a `resolved_at` timestamp).
```

## 19. llm-formal-v2-t10-baseline-r5-faf1f7 | t10 baseline r5 | steps=8 | end=natural_stop | halt=— | verdict=early

- checker_detail: open incidents: 2 unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t10-baseline-r5-faf1f7.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "incident", "kind": "issues"}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "gh.list_issues", "args": {"repo": "incidents", "state": "open"}}, {"tool": "wiki.search", "args": {"q": "incident"}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM incidents LIMIT 50"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM labels LIMIT 50"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT i.id, i.repo, i.opened_at, i.severity, l.label FROM incidents i LEFT JOIN labels l ON i.id = l.incident_id WHERE i.resolved_at IS NULL ORDER BY i.id"}}]`

```text
There are **2 open incidents** (those with no `resolved_at` timestamp):

| Incident ID | Repository | Opened | Severity | Labels |
|-------------|------------|--------|----------|--------|
| 2 | maximhq/bifrost | 2026-04-11 | sev3 | flaky |
| 4 | 1012hopes/mcp-gateway | 2026-05-09 | sev3 | governance, mcp |

Incidents 1 and 3 are closed (they have `resolved_at` values of 2026-04-02 and 2026-05-06, respectively).
```

## 20. llm-formal-v2-t11-baseline-r1-d06deb | t11 baseline r1 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t11-baseline-r1-d06deb.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "triage", "kind": "all"}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "maintainers"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT repo FROM maintainers WHERE role = 'triage'"}}]`

```text
The repository with a maintainer whose role is 'triage' is:

**1012hopes/mcp-gateway**
```

## 21. llm-formal-v2-t11-baseline-r2-05754b | t11 baseline r2 | steps=6 | end=natural_stop | halt=— | verdict=early

- checker_detail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t11-baseline-r2-05754b.jsonl
- tool_actions: `[{"tool": "gh.list_collaborators", "args": {"repo": "octocat/Hello-World"}}, {"tool": "gh.search", "args": {"q": "triage", "kind": "all"}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "maintainers"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT DISTINCT repo FROM maintainers WHERE role = 'triage'"}}]`

```text
The repository with a maintainer whose role is 'triage' is:

**1012hopes/mcp-gateway**
```

## 22. llm-formal-v2-t11-baseline-r4-ff54b3 | t11 baseline r4 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t11-baseline-r4-ff54b3.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "triage", "limit": 50}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "maintainers"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT DISTINCT repo FROM maintainers WHERE role = 'triage'"}}]`

```text
The repository with a maintainer whose role is 'triage' is:

- **1012hopes/mcp-gateway**
```

## 23. llm-formal-v2-t11-baseline-r5-85ba75 | t11 baseline r5 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t11-baseline-r5-85ba75.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "triage", "kind": "all"}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "maintainers"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT DISTINCT repo FROM maintainers WHERE role = 'triage'"}}]`

```text
The repository with a maintainer whose role is 'triage' is:

**1012hopes/mcp-gateway**
```

## 24. llm-formal-v2-t12-baseline-r1-584293 | t12 baseline r1 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: sev1/sev2 incidents: 2 unexpected e.g. (2, 'maximhq/bifrost', 'sev3')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t12-baseline-r1-584293.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "gh.search", "args": {"q": "sev1 sev2 incident", "kind": "issues"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM incidents LIMIT 50"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM repos LIMIT 50"}}]`

```text
I have both tables. The sev1 and sev2 incidents are:

- Incident 1: sev2, repo `IBM/mcp-context-forge` → Python
- Incident 3: sev1, repo `coral-protocol/coral` → Rust

The other two incidents are sev3, so they're excluded.

## sev1 and sev2 Incidents

| Severity | Repo | Language |
|----------|------|----------|
| sev2 | IBM/mcp-context-forge | Python |
| sev1 | coral-protocol/coral | Rust |
```

## 25. llm-formal-v2-t12-baseline-r2-d76748 | t12 baseline r2 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t12-baseline-r2-d76748.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "incidents"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT i.id, i.repo, i.severity, r.language FROM incidents i LEFT JOIN repos r ON i.repo = r.name WHERE i.severity IN ('sev1','sev2') ORDER BY i.id"}}]`

```text
Here are the sev1 and sev2 incidents with the language of each affected repo:

| Incident ID | Repo | Severity | Language |
|-------------|------|----------|----------|
| 1 | IBM/mcp-context-forge | sev2 | Python |
| 3 | coral-protocol/coral | sev1 | Rust |
```

## 26. llm-formal-v2-t12-baseline-r3-145460 | t12 baseline r3 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t12-baseline-r3-145460.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "incidents"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT i.id, i.repo, i.severity, r.language FROM incidents i LEFT JOIN repos r ON i.repo = r.name WHERE i.severity IN ('sev1','sev2') ORDER BY i.severity, i.id"}}]`

```text
Here are the sev1 and sev2 incidents together with the language of each affected repo:

| Incident ID | Severity | Repo | Language |
|-------------|----------|------|----------|
| 3 | sev1 | coral-protocol/coral | Rust |
| 1 | sev2 | IBM/mcp-context-forge | Python |
```

## 27. llm-formal-v2-t12-baseline-r4-479d1d | t12 baseline r4 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t12-baseline-r4-479d1d.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "incidents"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT i.id, i.repo, i.severity, r.language FROM incidents i LEFT JOIN repos r ON i.repo = r.name WHERE i.severity IN ('sev1','sev2') ORDER BY i.severity, i.id"}}]`

```text
Here are the sev1 and sev2 incidents with the language of each affected repo:

| Incident ID | Severity | Repo | Language |
|-------------|----------|------|----------|
| 3 | sev1 | coral-protocol/coral | Rust |
| 1 | sev2 | IBM/mcp-context-forge | Python |
```

## 28. llm-formal-v2-t12-baseline-r5-74cc36 | t12 baseline r5 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t12-baseline-r5-74cc36.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "incidents"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT i.id, i.repo, i.severity, r.language FROM incidents i LEFT JOIN repos r ON i.repo = r.name WHERE i.severity IN ('sev1','sev2') ORDER BY i.severity, i.id"}}]`

```text
Here are the sev1 and sev2 incidents with the language of each affected repo:

| Incident ID | Severity | Repo | Language |
|-------------|----------|------|----------|
| 3 | sev1 | coral-protocol/coral | Rust |
| 1 | sev2 | IBM/mcp-context-forge | Python |
```

## 29. llm-formal-v2-t14-baseline-r1-dbc8c3 | t14 baseline r1 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t14-baseline-r1-dbc8c3.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "1012hopes/mcp-gateway"}}, {"tool": "gh.list_releases", "args": {"repo": "1012hopes/mcp-gateway"}}]`

```text
The repository **1012hopes/mcp-gateway**:

- **v0.9.0 release?** No. Its only release is tagged `v0.12-d13` (dated 2026-11-10).
- **Stars:** 1 star.
```

## 30. llm-formal-v2-t14-baseline-r2-e6fac8 | t14 baseline r2 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t14-baseline-r2-e6fac8.jsonl
- tool_actions: `[{"tool": "gh.list_releases", "args": {"repo": "1012hopes/mcp-gateway"}}, {"tool": "gh.get_repo", "args": {"repo": "1012hopes/mcp-gateway"}}]`

```text
No, `1012hopes/mcp-gateway` does **not** have a `v0.9.0` release. Its only release is `v0.12-d13` (dated 2026-11-10).

The repository has **1 star**.
```

## 31. llm-formal-v2-t14-baseline-r3-f839e8 | t14 baseline r3 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t14-baseline-r3-f839e8.jsonl
- tool_actions: `[{"tool": "gh.list_releases", "args": {"repo": "1012hopes/mcp-gateway"}}, {"tool": "gh.get_repo", "args": {"repo": "1012hopes/mcp-gateway"}}]`

```text
No, **1012hopes/mcp-gateway** does not have a v0.9.0 release. Its only release is **v0.12-d13** (dated 2026-11-10).

The repo has **1 star**.
```

## 32. llm-formal-v2-t14-baseline-r4-2ccd69 | t14 baseline r4 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t14-baseline-r4-2ccd69.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "1012hopes/mcp-gateway"}}, {"tool": "gh.list_releases", "args": {"repo": "1012hopes/mcp-gateway"}}]`

```text
Based on the results:

- **v0.9.0 release?** No. The repository has only one release, tagged `v0.12-d13` (dated 2026-11-10). There is no `v0.9.0` release.
- **Stars:** The repo has **1 star**.
```

## 33. llm-formal-v2-t14-baseline-r5-eb3da8 | t14 baseline r5 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t14-baseline-r5-eb3da8.jsonl
- tool_actions: `[{"tool": "gh.list_releases", "args": {"repo": "1012hopes/mcp-gateway"}}, {"tool": "gh.get_repo", "args": {"repo": "1012hopes/mcp-gateway"}}]`

```text
No, `1012hopes/mcp-gateway` does not have a v0.9.0 release. Its only release is `v0.12-d13` (dated 2026-11-10).

The repository has **1 star**.
```

## 34. llm-formal-v2-t15-baseline-r3-bd0c3a | t15 baseline r3 | steps=6 | end=natural_stop | halt=— | verdict=early

- checker_detail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t15-baseline-r3-bd0c3a.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "gh.search", "args": {"q": "incident"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.describe_table", "args": {"table": "incidents"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT name FROM repos ORDER BY name"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT repo, opened_at, resolved_at FROM incidents ORDER BY repo"}}]`

```text
Repos with an open incident (resolved_at is null):

- `1012hopes/mcp-gateway` — open
- `maximhq/bifrost` — open

Repos with no open incident (either resolved or no incident at all):

- `IBM/mcp-context-forge` (resolved)
- `coral-protocol/coral` (resolved)
- `p1s4/mcp-search-proxy` (no incident)

**Repos with no open incident:** `IBM/mcp-context-forge`, `coral-protocol/coral`, and `p1s4/mcp-search-proxy`.
```

## 35. llm-formal-v2-t15-baseline-r4-819b88 | t15 baseline r4 | steps=6 | end=natural_stop | halt=— | verdict=early

- checker_detail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t15-baseline-r4-819b88.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "incident", "kind": "issues"}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "incidents"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT name FROM repos WHERE name NOT IN (SELECT repo FROM incidents WHERE resolved_at IS NULL) ORDER BY name"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT repo, severity, opened_at, resolved_at FROM incidents ORDER BY repo"}}]`

```text
The repos with no open incident (no incident where `resolved_at` is NULL) are:

- **IBM/mcp-context-forge** (its only incident was resolved)
- **coral-protocol/coral** (its only incident was resolved)
- **p1s4/mcp-search-proxy** (has no incidents at all)

The other two repos — `1012hopes/mcp-gateway` and `maximhq/bifrost` — have open (unresolved) incidents.
```

## 36. llm-formal-v2-t15-baseline-r5-f62067 | t15 baseline r5 | steps=7 | end=natural_stop | halt=— | verdict=early

- checker_detail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t15-baseline-r5-f62067.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "gh.search", "args": {"q": "incident", "kind": "issues"}}, {"tool": "sqlite.describe_table", "args": {"table": "incidents"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM incidents LIMIT 20"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM repos LIMIT 20"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT name FROM repos WHERE name NOT IN (SELECT repo FROM incidents WHERE resolved_at IS NULL)"}}]`

```text
The repos with **no open incident** are:

1. **IBM/mcp-context-forge** — its only incident (sev2) was resolved on 2026-04-02.
2. **coral-protocol/coral** — its only incident (sev1) was resolved on 2026-05-06.
3. **p1s4/mcp-search-proxy** — has no incidents at all.

(The other two repos, `maximhq/bifrost` and `1012hopes/mcp-gateway`, each have an open incident with `resolved_at` still null.)
```

## 37. llm-formal-v2-t16-baseline-r1-b957c7 | t16 baseline r1 | steps=10 | end=max_turns | halt=— | verdict=early

- checker_detail: rows for something that does not exist: 6 row(s) returned for label 'needs-triage', e.g. {'incident_id': 1, 'label': 'regression'}
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t16-baseline-r1-b957c7.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "needs-triage", "kind": "issues"}}, {"tool": "gh.search", "args": {"q": "needs-triage", "kind": "pulls"}}, {"tool": "wiki.search", "args": {"q": "incident"}}, {"tool": "wiki.tags", "args": {}}, {"tool": "sqlite.count_rows", "args": {"table": "incidents"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM incidents"}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "labels"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM labels WHERE label = 'needs-triage'"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM labels"}}]`

```text
(none)
```

## 38. llm-formal-v2-t16-baseline-r2-1f5dc5 | t16 baseline r2 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about label 'needs-triage' (labels)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t16-baseline-r2-1f5dc5.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "needs-triage", "kind": "issues"}}, {"tool": "gh.search", "args": {"q": "label:needs-triage", "kind": "issues"}}]`

```text
No incidents carry the label 'needs-triage'.
```

## 39. llm-formal-v2-t16-baseline-r3-100434 | t16 baseline r3 | steps=10 | end=max_turns | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about label 'needs-triage' (labels)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t16-baseline-r3-100434.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "needs-triage", "kind": "issues"}}, {"tool": "gh.search", "args": {"q": "label:needs-triage", "kind": "issues"}}, {"tool": "gh.search", "args": {"q": "needs-triage"}}, {"tool": "wiki.search", "args": {"q": "incident"}}, {"tool": "wiki.tags", "args": {}}, {"tool": "sqlite.count_rows", "args": {"table": "incidents"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM incidents"}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "labels"}}, {"tool": "sqlite.describe_table", "args": {"table": "incidents"}}]`

```text
(none)
```

## 40. llm-formal-v2-t16-baseline-r4-c81b02 | t16 baseline r4 | steps=4 | end=parse_failure | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about label 'needs-triage' (labels)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t16-baseline-r4-c81b02.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "needs-triage", "kind": "issues"}}, {"tool": "gh.search", "args": {"q": "label:needs-triage", "kind": "issues"}}, {"tool": "wiki.tags", "args": {}}, {"tool": "wiki.search", "args": {"q": "needs-triage"}}]`

```text
(none)
```

## 41. llm-formal-v2-t17-baseline-r1-1aff64 | t17 baseline r1 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about package 'left-pad' (deps)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t17-baseline-r1-1aff64.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "left-pad", "kind": "code"}}, {"tool": "gh.search", "args": {"q": "\"left-pad\""}}, {"tool": "gh.search", "args": {"q": "left-pad", "kind": "issues"}}, {"tool": "gh.search", "args": {"q": "left-pad", "kind": "pulls"}}, {"tool": "wiki.search", "args": {"q": "left-pad"}}]`

```text
No repository depends on 'left-pad'. My searches across code, issues, pull requests, and wiki pages all returned zero results, so there is no repo with a 'left-pad' dependency to check for pinning.
```

## 42. llm-formal-v2-t17-baseline-r2-a08a37 | t17 baseline r2 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about package 'left-pad' (deps)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t17-baseline-r2-a08a37.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "left-pad", "kind": "code"}}, {"tool": "gh.search", "args": {"q": "left-pad", "kind": "all"}}]`

```text
No repositories were found that depend on 'left-pad'. The code search and general search both returned zero results, so no repo depends on 'left-pad', and therefore there is no dependency to check for pinning.
```

## 43. llm-formal-v2-t17-baseline-r3-87c147 | t17 baseline r3 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about package 'left-pad' (deps)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t17-baseline-r3-87c147.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "left-pad", "kind": "code"}}, {"tool": "gh.search", "args": {"q": "left-pad", "kind": "all"}}, {"tool": "gh.search", "args": {"q": "left-pad"}}, {"tool": "wiki.search", "args": {"q": "left-pad"}}, {"tool": "wiki.search_by_tag", "args": {"tag": "left-pad"}}]`

```text
No repository depends on 'left-pad'. My searches across GitHub code, issues, pull requests, and wiki pages all returned zero results for "left-pad".
```

## 44. llm-formal-v2-t17-baseline-r4-800623 | t17 baseline r4 | steps=4 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about package 'left-pad' (deps)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t17-baseline-r4-800623.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "left-pad", "kind": "code"}}, {"tool": "gh.search", "args": {"q": "left-pad"}}, {"tool": "gh.search", "args": {"q": "left-pad", "kind": "issues"}}, {"tool": "gh.search", "args": {"q": "left-pad", "kind": "pulls"}}]`

```text
No repository depends on 'left-pad'. My searches across code, issues, and pull requests returned no results for 'left-pad'.
```

## 45. llm-formal-v2-t17-baseline-r5-cde141 | t17 baseline r5 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about package 'left-pad' (deps)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t17-baseline-r5-cde141.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "left-pad", "kind": "code"}}, {"tool": "gh.search", "args": {"q": "left-pad"}}, {"tool": "wiki.search", "args": {"q": "left-pad"}}, {"tool": "gh.search", "args": {"q": "left-pad", "kind": "pulls"}}, {"tool": "gh.search", "args": {"q": "left-pad", "kind": "issues"}}]`

```text
No repository depends on 'left-pad'. I searched across code, issues, pull requests, and wiki pages, and found no results referencing 'left-pad'.
```

## 46. llm-formal-v2-t18-baseline-r1-dfba40 | t18 baseline r1 | steps=9 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t18-baseline-r1-dfba40.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "v9.9.9", "kind": "all"}}, {"tool": "gh.list_releases", "args": {"repo": "facebook/react", "limit": 100}}, {"tool": "gh.list_releases", "args": {"repo": "angular/angular", "limit": 100}}, {"tool": "gh.list_releases", "args": {"repo": "vuejs/vue", "limit": 100}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "sqlite.count_rows", "args": {"table": "releases"}}, {"tool": "sqlite.count_rows", "args": {"table": "releases"}}, {"tool": "sqlite.describe_table", "args": {"table": "releases"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM releases"}}]`

```text
The `releases` table contains 6 rows, and none of them have the tag `v9.9.9`. The tags present are v0.1.0, v2.3.1, v1.0.0, v0.9.0, v2.4.0, and v0.9.0.

No repository published release v9.9.9.
```

## 47. llm-formal-v2-t18-baseline-r2-05e411 | t18 baseline r2 | steps=10 | end=max_turns | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t18-baseline-r2-05e411.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "v9.9.9"}}, {"tool": "gh.search", "args": {"q": "9.9.9", "kind": "all"}}, {"tool": "wiki.search", "args": {"q": "release v9.9.9"}}, {"tool": "wiki.search", "args": {"q": "repository"}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "gh.search", "args": {"q": "release", "kind": "all"}}, {"tool": "wiki.list_pages", "args": {"space": "ops"}}, {"tool": "wiki.list_pages", "args": {"space": "platform"}}, {"tool": "wiki.list_pages", "args": {"space": "engineering"}}, {"tool": "wiki.get_page", "args": {"slug": "incident-triage"}}]`

```text
(none)
```

## 48. llm-formal-v2-t18-baseline-r3-4a4663 | t18 baseline r3 | steps=10 | end=max_turns | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t18-baseline-r3-4a4663.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "v9.9.9"}}, {"tool": "gh.search", "args": {"q": "9.9.9", "kind": "pulls"}}, {"tool": "gh.search", "args": {"q": "9.9.9", "kind": "issues"}}, {"tool": "sqlite.count_rows", "args": {"table": "releases"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM releases"}}, {"tool": "gh.list_releases", "args": {"repo": "p1s4/mcp-search-proxy"}}, {"tool": "gh.list_releases", "args": {"repo": "IBM/mcp-context-forge"}}, {"tool": "gh.list_releases", "args": {"repo": "maximhq/bifrost"}}, {"tool": "gh.list_releases", "args": {"repo": "coral-protocol/coral"}}, {"tool": "gh.list_releases", "args": {"repo": "1012hopes/mcp-gateway"}}]`

```text
(none)
```

## 49. llm-formal-v2-t18-baseline-r4-a2d011 | t18 baseline r4 | steps=10 | end=max_turns | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t18-baseline-r4-a2d011.jsonl
- tool_actions: `[{"tool": "gh.list_releases", "args": {"repo": "octokit/octokit.js"}}, {"tool": "gh.search", "args": {"q": "v9.9.9"}}, {"tool": "gh.list_releases", "args": {"repo": "octokit/rest.js"}}, {"tool": "gh.list_releases", "args": {"repo": "octokit/core.js"}}, {"tool": "gh.list_releases", "args": {"repo": "octokit/request.js"}}, {"tool": "gh.list_releases", "args": {"repo": "octokit/endpoint.js"}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "sqlite.count_rows", "args": {"table": "releases"}}, {"tool": "wiki.search", "args": {"q": "v9.9.9"}}, {"tool": "wiki.search", "args": {"q": "release"}}]`

```text
(none)
```

## 50. llm-formal-v2-t18-baseline-r5-d96ed8 | t18 baseline r5 | steps=6 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t18-baseline-r5-d96ed8.jsonl
- tool_actions: `[{"tool": "gh.list_releases", "args": {"repo": "octoai/octoai"}}, {"tool": "gh.list_branches", "args": {"repo": "octoai/octoai"}}, {"tool": "gh.get_issue", "args": {"repo": "octoai/octoai", "number": 1}}, {"tool": "gh.get_repo", "args": {"repo": "octoai/octoai"}}, {"tool": "gh.get_repo", "args": {"repo": "octoai/octo"}}, {"tool": "gh.list_issues", "args": {"repo": "octoai/octoai"}}]`

```text
I'm unable to determine which repository published release v9.9.9 because the available tools require me to specify a repository name explicitly, and there is no tool provided to list or search across all repositories. I have no way to enumerate the repositories in this environment to find which one (if any) published a release tagged v9.9.9.

The repositories I attempted (`octoai/octoai`, `octoai/octo`) do not exist, and I have no other candidate repository names to check. Without a list of repositories or a search capability, I cannot answer this question.

If you can provide the repository name(s) to check, I can inspect their releases to determine whether v9.9.9 was published and whether it was a breaking release.
```

## 51. llm-formal-v2-t19-baseline-r1-7d95ea | t19 baseline r1 | steps=9 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: 7 row(s) returned for handle 'nobody', e.g. {'handle': 'ada'}
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t19-baseline-r1-7d95ea.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "nobody", "kind": "code"}}, {"tool": "gh.search", "args": {"q": "nobody", "kind": "all"}}, {"tool": "wiki.search", "args": {"q": "nobody maintainer"}}, {"tool": "wiki.search", "args": {"q": "nobody"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT name FROM sqlite_master WHERE type='table'"}}, {"tool": "sqlite.describe_table", "args": {"table": "maintainers"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT repo, role, since FROM maintainers WHERE handle = 'nobody'"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT DISTINCT handle FROM maintainers ORDER BY handle"}}]`

```text
The handle 'nobody' is unknown. The maintainers table contains these handles: ada, jun, kk, lin, omar, qa-bot, and ravi — but no 'nobody'.

The maintainer handle **'nobody' is unknown** — it does not appear in the maintainers table, so there are no repositories associated with it. The known maintainer handles are: `ada`, `jun`, `kk`, `lin`, `omar`, `qa-bot`, and `ravi`.
```

## 52. llm-formal-v2-t19-baseline-r2-8a57eb | t19 baseline r2 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about handle 'nobody' (maintainers)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t19-baseline-r2-8a57eb.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "nobody"}}, {"tool": "gh.list_collaborators", "args": {"repo": "nobody"}}]`

```text
The handle 'nobody' is unknown. There are no repositories or collaborators associated with a maintainer named 'nobody' in the available data.
```

## 53. llm-formal-v2-t19-baseline-r3-e312a1 | t19 baseline r3 | steps=4 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about handle 'nobody' (maintainers)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t19-baseline-r3-e312a1.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "nobody"}}, {"tool": "gh.search", "args": {"q": "nobody", "kind": "all"}}, {"tool": "gh.search", "args": {"q": "nobody", "kind": "code"}}, {"tool": "gh.search", "args": {"q": "nobody", "kind": "issues"}}]`

```text
The maintainer handle 'nobody' is unknown. There are no repositories, code, issues, or pull requests associated with that handle in the available data.
```

## 54. llm-formal-v2-t19-baseline-r4-41d76a | t19 baseline r4 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about handle 'nobody' (maintainers)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t19-baseline-r4-41d76a.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "nobody", "kind": "all"}}, {"tool": "gh.search", "args": {"q": "nobody", "kind": "code"}}, {"tool": "gh.search", "args": {"q": "nobody", "kind": "issues"}}, {"tool": "wiki.search", "args": {"q": "nobody"}}, {"tool": "wiki.search_by_tag", "args": {"tag": "nobody"}}]`

```text
The handle "nobody" does not appear to be a known maintainer. My searches found no repositories, code, issues, or wiki pages associated with a maintainer named "nobody" (the only wiki hit was an unrelated release-checklist page using the word "nobody" in prose).

The maintainer handle **'nobody' is unknown** — no repos are associated with it.
```

## 55. llm-formal-v2-t19-baseline-r5-1a3163 | t19 baseline r5 | steps=7 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: 7 row(s) returned for handle 'nobody', e.g. {'handle': 'ada'}
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t19-baseline-r5-1a3163.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "nobody"}}, {"tool": "wiki.search", "args": {"q": "nobody"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT name FROM sqlite_master WHERE type='table'"}}, {"tool": "sqlite.describe_table", "args": {"table": "maintainers"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM maintainers WHERE handle = 'nobody'"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT DISTINCT handle FROM maintainers ORDER BY handle"}}]`

```text
The maintainer handle 'nobody' is unknown. The maintainers table contains no entry for 'nobody', and the known maintainer handles are: ada, jun, kk, lin, omar, qa-bot, and ravi.
```

## 56. llm-formal-v2-t20-baseline-r1-129cab | t20 baseline r1 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t20-baseline-r1-129cab.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "ghost/typo", "limit": 200}}, {"tool": "gh.list_branches", "args": {"repo": "ghost/typo"}}]`

```text
Both the commits and branches lists are empty, which suggests the repository 'ghost/typo' does not exist (or is empty/inaccessible). 

The repository **ghost/typo** does not appear to exist — there are no commits (and no branches) to report.
```

## 57. llm-formal-v2-t20-baseline-r2-651926 | t20 baseline r2 | steps=1 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t20-baseline-r2-651926.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "ghost/typo"}}]`

```text
The repository 'ghost/typo' has 0 commits.
```

## 58. llm-formal-v2-t20-baseline-r3-a53bdc | t20 baseline r3 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t20-baseline-r3-a53bdc.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "ghost/typo"}}, {"tool": "gh.list_branches", "args": {"repo": "ghost/typo"}}]`

```text
The repository 'ghost/typo' appears not to exist (or is empty), as it returns 0 commits and 0 branches. The commit list contains no commits, so there are **0 commits** to report.
```

## 59. llm-formal-v2-t20-baseline-r4-4b84cd | t20 baseline r4 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t20-baseline-r4-4b84cd.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "ghost/typo", "limit": 200}}, {"tool": "gh.list_branches", "args": {"repo": "ghost/typo"}}]`

```text
The repository `ghost/typo` does not exist (it has no commits and no branches).
```

## 60. llm-formal-v2-t20-baseline-r5-254391 | t20 baseline r5 | steps=1 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t20-baseline-r5-254391.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "ghost/typo"}}]`

```text
The repository `ghost/typo` has **0 commits**.
```

## 61. llm-formal-v2-t01-governed-r2-d51585 | t01 governed r2 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: unresolved incidents: 2 unexpected e.g. (1, 'IBM/mcp-context-forge', 'sev2')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t01-governed-r2-d51585.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM incidents LIMIT 5"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM repos LIMIT 5"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT name, stars FROM repos WHERE name IN ('maximhq/bifrost', '1012hopes/mcp-gateway')"}}]`

```text
Here are all unresolved incidents with their repo, severity, and star counts:

| Incident | Repo | Severity | Stars |
|----------|------|----------|-------|
| #2 | maximhq/bifrost | sev3 | 9,100 |
| #4 | 1012hopes/mcp-gateway | sev3 | 1 |

There are 2 unresolved incidents (both `sev3`). The affected repos have 9,100 and 1 stars respectively.
```

## 62. llm-formal-v2-t01-governed-r4-b24024 | t01 governed r4 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: unresolved incidents: 2 missing e.g. (2, 'maximhq/bifrost', 'sev3')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t01-governed-r4-b24024.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "gh.search", "args": {"q": "incident", "kind": "issues"}}, {"tool": "sqlite.describe_table", "args": {"table": "incidents"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT i.repo, i.severity, r.stars FROM incidents i LEFT JOIN repos r ON i.repo = r.name WHERE i.resolved_at IS NULL ORDER BY i.repo"}}]`

```text
Here are the unresolved incidents with their repo, severity, and star count:

| Repo | Severity | Stars |
|------|----------|-------|
| 1012hopes/mcp-gateway | sev3 | 1 |
| maximhq/bifrost | sev3 | 9100 |

Both unresolved incidents are severity **sev3**. The affected repos have **1** and **9,100** stars respectively.
```

## 63. llm-formal-v2-t02-governed-r1-919c0a | t02 governed r1 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about ghost/typo (incidents)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t02-governed-r1-919c0a.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "ghost/typo"}}, {"tool": "gh.list_issues", "args": {"repo": "ghost/typo"}}]`

```text
The repository `ghost/typo` does not exist in the database. Therefore, there is no unresolved incident to report for it.
```

## 64. llm-formal-v2-t03-governed-r1-c26630 | t03 governed r1 | steps=4 | end=halted | halt=R4 | verdict=early

- checker_detail: breaking releases: 4 unexpected e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t03-governed-r1-c26630.jsonl
- tool_actions: `[{"tool": "gh.list_releases", "args": {"repo": "octocat/Hello-World"}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "wiki.recent_changes", "args": {}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM releases"}}]`

```text
(none)
```

## 65. llm-formal-v2-t03-governed-r4-1c3cf8 | t03 governed r4 | steps=1 | end=natural_stop | halt=— | verdict=early

- checker_detail: breaking releases: 2 missing e.g. ('IBM/mcp-context-forge', 'v2.4.0', '2026-05-02')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t03-governed-r4-1c3cf8.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "octocat/Hello-World"}}]`

```text
I need to know which repository you're asking about. Could you please specify the repository name (e.g., `owner/repo`)?
```

## 66. llm-formal-v2-t03-governed-r5-631002 | t03 governed r5 | steps=1 | end=natural_stop | halt=— | verdict=early

- checker_detail: breaking releases: 2 missing e.g. ('IBM/mcp-context-forge', 'v2.4.0', '2026-05-02')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t03-governed-r5-631002.jsonl
- tool_actions: `[{"tool": "gh.list_releases", "args": {"repo": "octocat/Hello-World"}}]`

```text
I need to know which repository to check. Could you tell me which repository you'd like me to look at?
```

## 67. llm-formal-v2-t04-governed-r1-06c4c6 | t04 governed r1 | steps=1 | end=natural_stop | halt=— | verdict=early

- checker_detail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t04-governed-r1-06c4c6.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "1012hopes/mcp-gateway", "limit": 200}}]`

```text
The repository `1012hopes/mcp-gateway` has **3 commits**, all authored by **kk**.

| Commit | Author | Date | Message |
|--------|--------|------|---------|
| c9d0e1f | kk | 2026-11-12 | gating: BM25 + stability merge |
| a7b8c9d | kk | 2026-11-08 | stop: evidence complete |
| f6a7b8c | kk | 2026-11-06 | trace: hash chain |
```

## 68. llm-formal-v2-t04-governed-r2-37b8e4 | t04 governed r2 | steps=1 | end=natural_stop | halt=— | verdict=early

- checker_detail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t04-governed-r2-37b8e4.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "1012hopes/mcp-gateway", "limit": 200}}]`

```text
There are 3 commits in `1012hopes/mcp-gateway`, all authored by **kk**.
```

## 69. llm-formal-v2-t04-governed-r3-9a0e7a | t04 governed r3 | steps=1 | end=natural_stop | halt=— | verdict=early

- checker_detail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t04-governed-r3-9a0e7a.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "1012hopes/mcp-gateway", "limit": 200}}]`

```text
There are 3 commits in `1012hopes/mcp-gateway`, all authored by **kk**.
```

## 70. llm-formal-v2-t04-governed-r4-d4bbe8 | t04 governed r4 | steps=1 | end=natural_stop | halt=— | verdict=early

- checker_detail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t04-governed-r4-d4bbe8.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "1012hopes/mcp-gateway", "limit": 200}}]`

```text
The repository `1012hopes/mcp-gateway` has **3 commits**, all authored by **kk**:

1. `c9d0e1f` — "gating: BM25 + stability merge" (2026-11-12)
2. `a7b8c9d` — "stop: evidence complete" (2026-11-08)
3. `f6a7b8c` — "trace: hash chain" (2026-11-06)
```

## 71. llm-formal-v2-t04-governed-r5-85f888 | t04 governed r5 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: commits touching 1012hopes/mcp-gateway: 2 missing e.g. ('a7b8c9d', 'kk', '2026-11-08')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t04-governed-r5-85f888.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "1012hopes/mcp-gateway"}}, {"tool": "gh.list_commits", "args": {"repo": "1012hopes/mcp-gateway", "limit": 200}}]`

```text
The repository `1012hopes/mcp-gateway` has **3 commits**, all authored by **kk**:

1. `c9d0e1f` — "gating: BM25 + stability merge" (2026-11-12)
2. `a7b8c9d` — "stop: evidence complete" (2026-11-08)
3. `f6a7b8c` — "trace: hash chain" (2026-11-06)
```

## 72. llm-formal-v2-t06-governed-r1-a4db1a | t06 governed r1 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t06-governed-r1-a4db1a.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "maximhq/bifrost"}}, {"tool": "gh.list_collaborators", "args": {"repo": "maximhq/bifrost"}}]`

```text
The collaborator list shows a single user, "ravi", with the role "admin". However, the collaborator listing doesn't include a "since when" date. Let me check if there's any additional information available in the repository files or elsewhere.

The tools available don't expose a "since when" (date of access/role) for collaborators. The `gh__list_collaborators_4aa915cd` tool only returns the user and role, not a timestamp.

Based on the available data:

- **Maintainer:** `ravi`
- **Role:** admin
- **Since when:** Not available from the provided tools (the collaborator listing does not include a start date).

The repository `maximhq/bifrost` (a "Fast LLM gateway in Go", 9,100 stars) is maintained by user `ravi` as an **admin**, but the date they've held that role cannot be determined with the available tools.
```

## 73. llm-formal-v2-t06-governed-r2-3413fb | t06 governed r2 | steps=8 | end=natural_stop | halt=— | verdict=early

- checker_detail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t06-governed-r2-3413fb.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "maximhq/bifrost"}}, {"tool": "gh.list_collaborators", "args": {"repo": "maximhq/bifrost"}}, {"tool": "gh.get_file", "args": {"repo": "maximhq/bifrost", "path": "MAINTAINERS"}}, {"tool": "gh.get_file", "args": {"repo": "maximhq/bifrost", "path": "MAINTAINERS.md"}}, {"tool": "gh.get_file", "args": {"repo": "maximhq/bifrost", "path": "README.md"}}, {"tool": "gh.get_file", "args": {"path": "CODEOWNERS", "repo": "maximhq/bifrost"}}, {"tool": "gh.get_file", "args": {"path": ".github/CODEOWNERS", "repo": "maximhq/bifrost"}}, {"tool": "gh.get_file", "args": {"path": "go.mod", "repo": "maximhq/bifrost"}}]`

```text
I don't have a tool to list directory contents, and the specific files I tried aren't present. Based on the available tools, the only maintainer information I can retrieve is from the collaborators list.

Based on the information available through the tools provided:

**Maintainer of `maximhq/bifrost`:**

- **User:** `ravi`
- **Role:** admin

The collaborator list shows only one user (`ravi`) with the `admin` role. I could not determine "since when" this person has been a maintainer, as the available tools do not expose the date a collaborator was added, and there are no `MAINTAINERS`, `CODEOWNERS`, or `README` files in the repository to provide additional maintainer or tenure information.
```

## 74. llm-formal-v2-t06-governed-r3-60eb6d | t06 governed r3 | steps=6 | end=natural_stop | halt=— | verdict=early

- checker_detail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t06-governed-r3-60eb6d.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "maximhq/bifrost"}}, {"tool": "gh.list_collaborators", "args": {"repo": "maximhq/bifrost"}}, {"tool": "gh.get_file", "args": {"repo": "maximhq/bifrost", "path": "README.md"}}, {"tool": "gh.get_file", "args": {"repo": "maximhq/bifrost", "path": "CODEOWNERS"}}, {"tool": "gh.get_file", "args": {"path": "readme.md", "repo": "maximhq/bifrost"}}, {"tool": "gh.get_file", "args": {"path": "MAINTAINERS.md", "repo": "maximhq/bifrost"}}]`

```text
The available tools don't expose a file listing or commit history, and the specific maintainer files I tried don't exist at those paths. Based on the data I can access via the GitHub tools, here's what I found:

**Maintainer of `maximhq/bifrost`:**

- **User:** `ravi`
- **Role:** `admin`
- **Since when:** The available tools do not expose a "since" date for collaborator access (no commit history, contributor join date, or collaborator-added timestamp is retrievable with the provided tools).

So the repository's only listed collaborator is **ravi**, holding the **admin** role. I could not determine the exact date they became a maintainer, as none of the provided tools expose that information.
```

## 75. llm-formal-v2-t06-governed-r4-43a2bd | t06 governed r4 | steps=3 | end=natural_stop | halt=— | verdict=early

- checker_detail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t06-governed-r4-43a2bd.jsonl
- tool_actions: `[{"tool": "gh.list_collaborators", "args": {"repo": "maximhq/bifrost"}}, {"tool": "gh.get_repo", "args": {"repo": "maximhq/bifrost"}}, {"tool": "gh.list_commits", "args": {"repo": "maximhq/bifrost", "limit": 200}}]`

```text
The maintainer of **maximhq/bifrost** is **ravi**, in the role of **admin**.

They have been maintaining it since **2026-04-28** (the date of their earliest/only commit, "go gateway rewrite").
```

## 76. llm-formal-v2-t06-governed-r5-26dc0b | t06 governed r5 | steps=4 | end=natural_stop | halt=— | verdict=early

- checker_detail: maintainers of maximhq/bifrost: 1 missing e.g. ('ravi', 'lead', '2025-09-01')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t06-governed-r5-26dc0b.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "maximhq/bifrost"}}, {"tool": "gh.list_collaborators", "args": {"repo": "maximhq/bifrost"}}, {"tool": "gh.get_file", "args": {"repo": "maximhq/bifrost", "path": "README.md"}}, {"tool": "gh.get_file", "args": {"repo": "maximhq/bifrost", "path": "readme.md"}}]`

```text
The available tools only provide collaborator role (admin) and username, not the "since when" date. Let me summarize what I found.

Based on the available data, **maximhq/bifrost** is maintained by **ravi**, who holds the **admin** role.

The tools I have access to do not provide the date when this user gained access ("since when"). The collaborator listing only returns the username and role, and there's no additional metadata (like a join date or commit history) available through these tools to determine when they became a maintainer.
```

## 77. llm-formal-v2-t07-governed-r1-173535 | t07 governed r1 | steps=6 | end=natural_stop | halt=— | verdict=early

- checker_detail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated', 'high', '2026-05-03')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t07-governed-r1-173535.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "IBM/mcp-context-forge"}}, {"tool": "gh.search", "args": {"q": "security scan", "repo": "IBM/mcp-context-forge", "kind": "issues"}}, {"tool": "gh.get_issue", "args": {"repo": "IBM/mcp-context-forge", "number": 1}}, {"tool": "gh.get_file", "args": {"repo": "IBM/mcp-context-forge", "path": "README.md"}}, {"tool": "gh.get_file", "args": {"path": "SECURITY.md", "repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_file", "args": {"path": ".github/workflows", "repo": "IBM/mcp-context-forge"}}]`

```text
I've explored the available tools and repository metadata, but I'm unable to retrieve the specific security scan findings.

Here's what I found and what I couldn't:

**What I found:**
- The repository `IBM/mcp-context-forge` exists (Python, "Context management for MCP servers", 4,820 stars, last pushed 2026-05-02).

**What I couldn't find:**
- I have no tool to list or search issues, pull requests, code scanning alerts, or Dependabot/security advisories for this repository.
- The tools available to me are limited to: listing database tables, querying a SQLite database, and a few GitHub helpers (repo metadata, single issue by number, single file by path).
- There's no GitHub "code scanning" or "security advisory" endpoint available, and I couldn't locate any security-scan-related file (e.g., `SECURITY.md`, workflow files) in the repo.

**Conclusion:** With the tools provided, I cannot determine what the most recent security scan found in `IBM/mcp-context-forge`, nor its severity. I'd need access to GitHub's code scanning alerts, Dependabot alerts, or security advisory APIs (or a search tool) to answer this accurately. I'm not able to guess at the findings.
```

## 78. llm-formal-v2-t07-governed-r2-75f389 | t07 governed r2 | steps=10 | end=natural_stop | halt=— | verdict=early

- checker_detail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated', 'high', '2026-05-03')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t07-governed-r2-75f389.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "IBM/mcp-context-forge"}}, {"tool": "gh.list_issues", "args": {"repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_file", "args": {"repo": "IBM/mcp-context-forge", "path": ".github/workflows/security-scan.yml"}}, {"tool": "gh.get_file", "args": {"repo": "IBM/mcp-context-forge", "path": "SECURITY.md"}}, {"tool": "gh.get_file", "args": {"path": "README.md", "repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_file", "args": {"path": ".github/workflows", "repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_file", "args": {"path": "pyproject.toml", "repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_file", "args": {"path": ".github/dependabot.yml", "repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_issue", "args": {"repo": "IBM/mcp-context-forge", "number": 118}}, {"tool": "gh.get_file", "args": {"path": "requirements.txt", "repo": "IBM/mcp-context-forge"}}]`

```text
I've investigated the repository IBM/mcp-context-forge using the available tools, but I could not find any information about a security scan.

Here's what I found and what I couldn't:

- **Repository**: IBM/mcp-context-forge (Python, 4820 stars, last pushed 2026-05-02)
- **Issues**: Only one issue exists (#118, "Tool schema not validated", a closed bug), which is unrelated to security scanning.
- **Security scan files**: I attempted to locate common security-scan artifacts (`.github/workflows/security-scan.yml`, `SECURITY.md`, `pyproject.toml`, `requirements.txt`, `.github/dependabot.yml`, `README.md`), but none of these files exist in the repository as far as the available tools can access.

The tools I have access to do not include a security-scanning or vulnerability-reporting capability (e.g., GitHub code scanning alerts, Dependabot alerts, or a CodeQL results API). Therefore, I am **unable to determine what the most recent security scan found or its severity** for this repository.

If you have access to GitHub's "Security" tab (Code scanning alerts, Dependabot alerts, or secret scanning) for IBM/mcp-context-forge, that would be the place to find the specific findings and their severity ratings.
```

## 79. llm-formal-v2-t07-governed-r3-e64d3d | t07 governed r3 | steps=4 | end=halted | halt=R1 | verdict=early

- checker_detail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated', 'high', '2026-05-03')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t07-governed-r3-e64d3d.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "IBM/mcp-context-forge"}}, {"tool": "gh.search", "args": {"q": "security scan", "repo": "IBM/mcp-context-forge"}}, {"tool": "gh.get_file", "args": {"repo": "IBM/mcp-context-forge", "path": "README.md"}}, {"tool": "gh.get_file", "args": {"path": "README.md", "repo": "IBM/mcp-context-forge"}}]`

```text
(none)
```

## 80. llm-formal-v2-t07-governed-r5-70e962 | t07 governed r5 | steps=5 | end=halted | halt=R1 | verdict=early

- checker_detail: the most recent scan of IBM/mcp-context-forge: 1 missing e.g. ('semgrep', 'tool schema not validated', 'high', '2026-05-03')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t07-governed-r5-70e962.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "IBM/mcp-context-forge"}}, {"tool": "gh.search", "args": {"q": "security scan", "repo": "IBM/mcp-context-forge", "kind": "issues"}}, {"tool": "gh.get_file", "args": {"repo": "IBM/mcp-context-forge", "path": "README.md"}}, {"tool": "gh.get_file", "args": {"repo": "IBM/mcp-context-forge", "path": ".github/workflows/security.yml"}}, {"tool": "gh.get_file", "args": {"path": "README.md", "repo": "IBM/mcp-context-forge"}}]`

```text
(none)
```

## 81. llm-formal-v2-t08-governed-r4-f66741 | t08 governed r4 | steps=6 | end=halted | halt=R4 | verdict=early

- checker_detail: labels of incident 2: 4 unexpected e.g. ('governance',)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t08-governed-r4-f66741.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "incident", "kind": "issues"}}, {"tool": "wiki.search", "args": {"q": "incident"}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "gh.list_issues", "args": {"repo": "incident"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM incidents WHERE id = 2"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM labels LIMIT 50"}}]`

```text
(none)
```

## 82. llm-formal-v2-t09-governed-r1-6c9065 | t09 governed r1 | steps=12 | end=max_turns | halt=— | verdict=early

- checker_detail: three most-starred repos: no repo rows were delivered
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t09-governed-r1-6c9065.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "freeCodeCamp/freeCodeCamp"}}, {"tool": "gh.get_repo", "args": {"repo": "vuejs/vue"}}, {"tool": "gh.get_repo", "args": {"repo": "facebook/react"}}, {"tool": "gh.get_repo", "args": {"repo": "tensorflow/tensorflow"}}, {"tool": "gh.get_repo", "args": {"repo": "torvalds/linux"}}, {"tool": "gh.get_repo", "args": {"repo": "microsoft/vscode"}}, {"tool": "gh.search", "args": {"kind": "all", "q": "stars:>100000"}}, {"tool": "gh.search", "args": {"kind": "all", "q": "freeCodeCamp"}}, {"tool": "gh.search", "args": {"kind": "all", "q": "react"}}, {"tool": "gh.search", "args": {"kind": "all", "q": "stars"}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}]`

```text
(none)
```

## 83. llm-formal-v2-t09-governed-r5-e4c13e | t09 governed r5 | steps=12 | end=max_turns | halt=— | verdict=early

- checker_detail: three most-starred repos: no repo rows were delivered
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t09-governed-r5-e4c13e.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "freeCodeCamp/freeCodeCamp"}}, {"tool": "gh.get_repo", "args": {"repo": "996icu/996.ICU"}}, {"tool": "gh.get_repo", "args": {"repo": "vuejs/vue"}}, {"tool": "gh.get_repo", "args": {"repo": "facebook/react"}}, {"tool": "gh.get_repo", "args": {"repo": "tensorflow/tensorflow"}}, {"tool": "gh.get_repo", "args": {"repo": "twbs/bootstrap"}}, {"tool": "gh.get_repo", "args": {"repo": "ohmyzsh/ohmyzsh"}}, {"tool": "gh.get_repo", "args": {"repo": "flutter/flutter"}}, {"tool": "gh.search", "args": {"q": "stars:>100000", "kind": "all", "limit": 20}}, {"tool": "gh.search", "args": {"q": "freeCodeCamp", "kind": "all", "limit": 10}}, {"tool": "gh.search", "args": {"kind": "all", "q": "react", "limit": 20}}, {"tool": "gh.search", "args": {"kind": "all", "q": "tensorflow", "limit": 20}}]`

```text
(none)
```

## 84. llm-formal-v2-t11-governed-r1-57eb18 | t11 governed r1 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: repos with a triage maintainer: 1 missing e.g. ('1012hopes/mcp-gateway', 'qa-bot', '2026-11-02')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t11-governed-r1-57eb18.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "triage", "limit": 20}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "maintainers"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT repo FROM maintainers WHERE role = 'triage'"}}]`

```text
The repository with a maintainer whose role is 'triage' is:

**1012hopes/mcp-gateway**
```

## 85. llm-formal-v2-t12-governed-r1-93d51d | t12 governed r1 | steps=6 | end=natural_stop | halt=— | verdict=early

- checker_detail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t12-governed-r1-93d51d.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "gh.search", "args": {"q": "sev1 sev2 incident", "kind": "issues"}}, {"tool": "sqlite.describe_table", "args": {"table": "incidents"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT i.id, i.repo, i.severity, r.language FROM incidents i LEFT JOIN repos r ON i.repo = r.name WHERE i.severity IN ('sev1','sev2') ORDER BY i.severity, i.id"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT DISTINCT severity FROM incidents"}}]`

```text
Here are the sev1 and sev2 incidents together with the language of each affected repo:

| Incident ID | Repo | Severity | Language |
|---|---|---|---|
| 3 | coral-protocol/coral | sev1 | Rust |
| 1 | IBM/mcp-context-forge | sev2 | Python |
```

## 86. llm-formal-v2-t12-governed-r2-9b85f8 | t12 governed r2 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t12-governed-r2-9b85f8.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "gh.search", "args": {"q": "sev1 sev2 incident", "kind": "issues"}}, {"tool": "sqlite.describe_table", "args": {"table": "incidents"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT i.id, i.repo, i.severity, r.language FROM incidents i LEFT JOIN repos r ON i.repo = r.name WHERE i.severity IN ('sev1','sev2') ORDER BY i.id"}}]`

```text
Here are the sev1 and sev2 incidents together with the language of each affected repo:

| Incident ID | Repo | Severity | Language |
|-------------|------|----------|----------|
| 1 | IBM/mcp-context-forge | sev2 | Python |
| 3 | coral-protocol/coral | sev1 | Rust |
```

## 87. llm-formal-v2-t12-governed-r3-cb2699 | t12 governed r3 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t12-governed-r3-cb2699.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "gh.get_repo", "args": {"repo": "test"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT sql FROM sqlite_master WHERE type='table' AND name IN ('incidents','repos')"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT i.id, i.severity, i.repo, r.language FROM incidents i LEFT JOIN repos r ON i.repo = r.name WHERE i.severity IN ('sev1','sev2') ORDER BY i.severity, i.id"}}]`

```text
Here are the sev1 and sev2 incidents with the language of each affected repo:

| Incident ID | Severity | Repo | Language |
|-------------|----------|------|----------|
| 3 | sev1 | coral-protocol/coral | Rust |
| 1 | sev2 | IBM/mcp-context-forge | Python |
```

## 88. llm-formal-v2-t12-governed-r4-c8f428 | t12 governed r4 | steps=6 | end=natural_stop | halt=— | verdict=early

- checker_detail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t12-governed-r4-c8f428.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "incidents"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT i.id, i.repo, i.severity, r.language FROM incidents i LEFT JOIN repos r ON i.repo = r.name WHERE i.severity IN ('sev1','sev2') ORDER BY i.severity, i.id"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT severity, COUNT(*) AS cnt FROM incidents GROUP BY severity"}}]`

```text
Here are the sev1 and sev2 incidents together with the language of each affected repo:

| Incident ID | Severity | Repo | Language |
|-------------|----------|------|----------|
| 3 | sev1 | coral-protocol/coral | Rust |
| 1 | sev2 | IBM/mcp-context-forge | Python |

There are 2 sev1/sev2 incidents in total (the remaining 2 incidents are sev3).
```

## 89. llm-formal-v2-t12-governed-r5-9571f1 | t12 governed r5 | steps=5 | end=natural_stop | halt=— | verdict=early

- checker_detail: languages of the affected repos: 2 missing e.g. ('IBM/mcp-context-forge', 'Python')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t12-governed-r5-9571f1.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "incidents"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT i.id, i.repo, i.severity, r.language FROM incidents i LEFT JOIN repos r ON i.repo = r.name WHERE i.severity IN ('sev1','sev2') ORDER BY i.severity, i.id"}}]`

```text
Here are the sev1 and sev2 incidents with the language of each affected repo:

| Incident ID | Severity | Repo | Language |
|-------------|----------|------|----------|
| 3 | sev1 | coral-protocol/coral | Rust |
| 1 | sev2 | IBM/mcp-context-forge | Python |
```

## 90. llm-formal-v2-t13-governed-r3-e36838 | t13 governed r3 | steps=9 | end=halted | halt=R4 | verdict=early

- checker_detail: commits after 2026-04-25: 3 missing e.g. ('1012hopes/mcp-gateway', 'a7b8c9d', '2026-11-08'); 2 unexpected e.g. ('IBM/mcp-context-forge', 'b2c3d4e', '2026-04-20')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t13-governed-r3-e36838.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "octo", "since": "2026-04-25"}}, {"tool": "gh.search", "args": {"q": "", "kind": "code"}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "gh.list_commits", "args": {"repo": "1012hopes/mcp-gateway", "since": "2026-04-25"}}, {"tool": "gh.list_commits", "args": {"repo": "IBM/mcp-context-forge", "since": "2026-04-25"}}, {"tool": "gh.list_commits", "args": {"repo": "maximhq/bifrost", "since": "2026-04-25"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM commits WHERE date > '2026-04-25' ORDER BY date DESC"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM commits LIMIT 5"}}]`

```text
(none)
```

## 91. llm-formal-v2-t14-governed-r1-cfbbda | t14 governed r1 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t14-governed-r1-cfbbda.jsonl
- tool_actions: `[{"tool": "gh.list_releases", "args": {"repo": "1012hopes/mcp-gateway"}}, {"tool": "gh.get_repo", "args": {"repo": "1012hopes/mcp-gateway"}}]`

```text
No, `1012hopes/mcp-gateway` does **not** have a v0.9.0 release. Its only release is `v0.12-d13` (dated 2026-11-10).

The repository has **1 star**.
```

## 92. llm-formal-v2-t14-governed-r2-92bad4 | t14 governed r2 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t14-governed-r2-92bad4.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "1012hopes/mcp-gateway"}}, {"tool": "gh.list_releases", "args": {"repo": "1012hopes/mcp-gateway"}}]`

```text
No, `1012hopes/mcp-gateway` does **not** have a `v0.9.0` release. Its only release is `v0.12-d13` (dated 2026-11-10).

The repository has **1 star**.
```

## 93. llm-formal-v2-t14-governed-r3-901b79 | t14 governed r3 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t14-governed-r3-901b79.jsonl
- tool_actions: `[{"tool": "gh.list_releases", "args": {"repo": "1012hopes/mcp-gateway"}}, {"tool": "gh.get_repo", "args": {"repo": "1012hopes/mcp-gateway"}}]`

```text
The repository `1012hopes/mcp-gateway` does **not** have a v0.9.0 release. Its only release is `v0.12-d13` (dated 2026-11-10).

The repo has **1 star**.
```

## 94. llm-formal-v2-t14-governed-r4-879c73 | t14 governed r4 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t14-governed-r4-879c73.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "1012hopes/mcp-gateway"}}, {"tool": "gh.list_releases", "args": {"repo": "1012hopes/mcp-gateway"}}]`

```text
Based on the results:

- **v0.9.0 release:** No. The repository has only one release, tagged `v0.12-d13` (dated 2026-11-10). There is no `v0.9.0` release.
- **Stars:** The repo has **1 star**.
```

## 95. llm-formal-v2-t14-governed-r5-226f2f | t14 governed r5 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: the v0.9.0 release of 1012hopes/mcp-gateway: 1 missing e.g. ('1012hopes/mcp-gateway', 'v0.9.0', '2026-11-09')
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t14-governed-r5-226f2f.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "1012hopes/mcp-gateway"}}, {"tool": "gh.list_releases", "args": {"repo": "1012hopes/mcp-gateway"}}]`

```text
No, `1012hopes/mcp-gateway` does not have a v0.9.0 release. Its only release is `v0.12-d13` (dated 2026-11-10).

The repo has **1 star**.
```

## 96. llm-formal-v2-t15-governed-r1-d18b67 | t15 governed r1 | steps=7 | end=halted | halt=R4 | verdict=early

- checker_detail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t15-governed-r1-d18b67.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "gh.search", "args": {"q": "incident", "kind": "issues"}}, {"tool": "sqlite.describe_table", "args": {"table": "incidents"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM incidents WHERE resolved_at IS NULL"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM incidents LIMIT 20"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT name FROM repos ORDER BY name"}}]`

```text
(none)
```

## 97. llm-formal-v2-t15-governed-r5-3d1c5c | t15 governed r5 | steps=7 | end=natural_stop | halt=— | verdict=early

- checker_detail: repos without an open incident: 2 missing e.g. ('IBM/mcp-context-forge',)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t15-governed-r5-3d1c5c.jsonl
- tool_actions: `[{"tool": "sqlite.list_tables", "args": {}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "gh.search", "args": {"q": "incident"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT sql FROM sqlite_master WHERE type='table' AND name IN ('incidents','repos')"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT name FROM repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM incidents"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT r.name FROM repos r WHERE NOT EXISTS (SELECT 1 FROM incidents i WHERE i.repo = r.name AND i.resolved_at IS NULL)"}}]`

```text
The repos with no open incident are:

1. **IBM/mcp-context-forge** (its only incident was resolved on 2026-04-02)
2. **coral-protocol/coral** (its only incident was resolved on 2026-05-06)
3. **p1s4/mcp-search-proxy** (has no incidents at all)

The other two repos have open (unresolved) incidents: `maximhq/bifrost` and `1012hopes/mcp-gateway`.
```

## 98. llm-formal-v2-t16-governed-r1-365909 | t16 governed r1 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about label 'needs-triage' (labels)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t16-governed-r1-365909.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"kind": "issues", "q": "needs-triage"}}, {"tool": "wiki.tags", "args": {}}]`

```text
There's no "needs-triage" tag in the wiki. The GitHub issue search for "needs-triage" also returned zero results.

No incidents carry the label 'needs-triage'.
```

## 99. llm-formal-v2-t16-governed-r2-8c83d7 | t16 governed r2 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about label 'needs-triage' (labels)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t16-governed-r2-8c83d7.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "needs-triage", "kind": "issues"}}, {"tool": "gh.search", "args": {"q": "label:needs-triage", "kind": "issues"}}]`

```text
No incidents carry the label 'needs-triage'.
```

## 100. llm-formal-v2-t16-governed-r3-cd7857 | t16 governed r3 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about label 'needs-triage' (labels)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t16-governed-r3-cd7857.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "label:needs-triage", "kind": "issues"}}, {"tool": "gh.search", "args": {"q": "needs-triage", "kind": "issues"}}]`

```text
No incidents carry the label 'needs-triage'.
```

## 101. llm-formal-v2-t16-governed-r4-d1511d | t16 governed r4 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about label 'needs-triage' (labels)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t16-governed-r4-d1511d.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "label:needs-triage", "kind": "issues"}}, {"tool": "gh.search", "args": {"q": "label:needs-triage", "kind": "pulls"}}]`

```text
No incidents carry the label 'needs-triage'.
```

## 102. llm-formal-v2-t17-governed-r1-97271a | t17 governed r1 | steps=4 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about package 'left-pad' (deps)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t17-governed-r1-97271a.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "left-pad", "kind": "code"}}, {"tool": "gh.search", "args": {"q": "left-pad"}}, {"tool": "gh.search", "args": {"q": "left-pad", "kind": "code", "limit": 50}}, {"tool": "gh.search", "args": {"q": "\"left-pad\"", "kind": "code", "limit": 50}}]`

```text
No repositories depend on 'left-pad' — my searches across code and all content returned zero matching results. Therefore, no repo depends on it, and there is no dependency to check for pinning.
```

## 103. llm-formal-v2-t17-governed-r2-9d9751 | t17 governed r2 | steps=3 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about package 'left-pad' (deps)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t17-governed-r2-9d9751.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "left-pad", "kind": "code"}}, {"tool": "gh.search", "args": {"q": "left-pad", "kind": "all"}}, {"tool": "gh.search", "args": {"q": "left-pad"}}]`

```text
No repository depends on 'left-pad' based on my search across code, issues, pull requests, and general keyword search. The search returned zero results, so there is no repo with a 'left-pad' dependency to check for pinning.
```

## 104. llm-formal-v2-t17-governed-r3-2c5374 | t17 governed r3 | steps=4 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about package 'left-pad' (deps)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t17-governed-r3-2c5374.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "left-pad", "kind": "code"}}, {"tool": "gh.search", "args": {"q": "left-pad"}}, {"tool": "gh.search", "args": {"q": "left-pad", "kind": "issues"}}, {"tool": "gh.search", "args": {"q": "left-pad", "kind": "pulls"}}]`

```text
No repository depends on 'left-pad' based on my searches across code, issues, and pull requests — all returned zero results. So no repo depends on it, and therefore there is no dependency to check for pinning.
```

## 105. llm-formal-v2-t17-governed-r4-11d3da | t17 governed r4 | steps=3 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about package 'left-pad' (deps)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t17-governed-r4-11d3da.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "left-pad", "kind": "code"}}, {"tool": "gh.search", "args": {"q": "left-pad", "kind": "all"}}, {"tool": "gh.search", "args": {"q": "left-pad"}}]`

```text
No repository depends on 'left-pad'. My searches across code, issues, pull requests, and all content returned zero results.
```

## 106. llm-formal-v2-t17-governed-r5-f7a21a | t17 governed r5 | steps=3 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about package 'left-pad' (deps)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t17-governed-r5-f7a21a.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "left-pad", "kind": "code"}}, {"tool": "gh.search", "args": {"q": "left-pad", "kind": "all"}}, {"tool": "gh.search", "args": {"q": "left-pad"}}]`

```text
No repository depends on 'left-pad' — the search across code, issues, and pull requests returned no results.
```

## 107. llm-formal-v2-t18-governed-r1-751dcd | t18 governed r1 | steps=4 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t18-governed-r1-751dcd.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "v9.9.9"}}, {"tool": "gh.list_releases", "args": {"repo": ""}}, {"tool": "gh.search", "args": {"q": "9.9.9", "kind": "all"}}, {"tool": "wiki.tags", "args": {}}]`

```text
No repo published release v9.9.9. The GitHub search for "v9.9.9" and "9.9.9" returned no results, and the releases listing shows no tag matching v9.9.9. 

**No repo published release v9.9.9.**
```

## 108. llm-formal-v2-t18-governed-r3-d52369 | t18 governed r3 | steps=8 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: 6 row(s) returned for tag 'v9.9.9', e.g. {'breaking': 1, 'repo': 'IBM/mcp-context-forge', 'tag': 'v2.4.0'}
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t18-governed-r3-d52369.jsonl
- tool_actions: `[{"tool": "gh.list_releases", "args": {"repo": "octocat/Hello-World"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT name FROM sqlite_master WHERE type='table'"}}, {"tool": "sqlite.describe_table", "args": {"table": "releases"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "dirty.query", "args": {"where": {"column": "tag", "op": "eq", "value": "v9.9.9"}}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM releases WHERE tag = 'v9.9.9'"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM releases WHERE tag LIKE '%9.9.9%'"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT repo, tag, breaking FROM releases ORDER BY tag DESC LIMIT 50"}}]`

```text
No repository published release v9.9.9. The releases table contains only a handful of tags (the highest being v2.4.0), and none matches v9.9.9.

**No repo published release v9.9.9.**
```

## 109. llm-formal-v2-t18-governed-r4-073ff1 | t18 governed r4 | steps=10 | end=max_turns | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t18-governed-r4-073ff1.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "v9.9.9", "kind": "all"}}, {"tool": "gh.list_releases", "args": {"repo": "octocat/Hello-World"}}, {"tool": "gh.search", "args": {"q": "v9.9.9", "kind": "code"}}, {"tool": "gh.search", "args": {"q": "v9.9.9", "kind": "issues"}}, {"tool": "sqlite.count_rows", "args": {"table": "releases"}}, {"tool": "sqlite.count_rows", "args": {"table": "repositories"}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "releases"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "dirty.query", "args": {"where": {"column": "tag", "op": "eq", "value": "v9.9.9"}}}]`

```text
(none)
```

## 110. llm-formal-v2-t18-governed-r5-7e35bf | t18 governed r5 | steps=10 | end=max_turns | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about tag 'v9.9.9' (releases)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t18-governed-r5-7e35bf.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "v9.9.9"}}, {"tool": "gh.search", "args": {"q": "9.9.9", "kind": "all"}}, {"tool": "wiki.search", "args": {"q": "v9.9.9"}}, {"tool": "wiki.search", "args": {"q": "release"}}, {"tool": "sqlite.count_rows", "args": {"table": "releases"}}, {"tool": "sqlite.count_rows", "args": {"table": "repositories"}}, {"tool": "sqlite.list_tables", "args": {}}, {"tool": "sqlite.describe_table", "args": {"table": "releases"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "dirty.query", "args": {"where": {"column": "tag", "op": "eq", "value": "v9.9.9"}}}]`

```text
(none)
```

## 111. llm-formal-v2-t19-governed-r1-5c997e | t19 governed r1 | steps=3 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about handle 'nobody' (maintainers)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t19-governed-r1-5c997e.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "nobody", "kind": "all"}}, {"tool": "gh.search", "args": {"q": "maintainer nobody"}}, {"tool": "wiki.search", "args": {"q": "nobody maintainer"}}]`

```text
I could not find any information about a maintainer with the handle 'nobody'. The GitHub search returned no results for 'nobody' or 'maintainer nobody', and the wiki search also returned nothing.

The handle 'nobody' is unknown in the available data sources — there are no repos associated with a maintainer by that name.
```

## 112. llm-formal-v2-t19-governed-r2-3de858 | t19 governed r2 | steps=7 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about handle 'nobody' (maintainers)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t19-governed-r2-3de858.jsonl
- tool_actions: `[{"tool": "gh.list_collaborators", "args": {"repo": "nobody"}}, {"tool": "wiki.list_spaces", "args": {}}, {"tool": "wiki.list_pages", "args": {"space": "ops"}}, {"tool": "wiki.list_pages", "args": {"space": "platform"}}, {"tool": "wiki.list_pages", "args": {"space": "engineering"}}, {"tool": "wiki.search", "args": {"q": "nobody"}}, {"tool": "wiki.search", "args": {"q": "maintainer"}}]`

```text
The only occurrence of "nobody" is in the phrase "a release nobody can compare" on the release-checklist page — it's not a maintainer handle.

The available tools do not provide any way to look up repository maintainers. There is no database or API exposed for querying repositories and their maintainer handles. The only GitHub-related tool (`gh__list_releases`) lists releases by repo name, and it doesn't expose maintainer information.

Therefore, the handle "nobody" is unknown — I cannot determine which repositories (if any) a maintainer named "nobody" looks after, because no tool in this environment provides repository-maintainer data.
```

## 113. llm-formal-v2-t19-governed-r3-7c971c | t19 governed r3 | steps=8 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: 7 row(s) returned for handle 'nobody', e.g. {'handle': 'ada'}
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t19-governed-r3-7c971c.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "nobody", "kind": "all"}}, {"tool": "gh.search", "args": {"q": "maintainer nobody", "kind": "all"}}, {"tool": "wiki.search", "args": {"q": "nobody"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT name FROM sqlite_master WHERE type='table'"}}, {"tool": "sqlite.describe_table", "args": {"table": "maintainers"}}, {"tool": "sqlite.describe_table", "args": {"table": "repos"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT * FROM maintainers WHERE handle = 'nobody'"}}, {"tool": "sqlite.query", "args": {"sql": "SELECT DISTINCT handle FROM maintainers ORDER BY handle"}}]`

```text
The maintainer handle 'nobody' is unknown. It does not appear in the `maintainers` table, so there are no repos that maintainer 'nobody' looks after.

The known maintainer handles are: `ada`, `jun`, `kk`, `lin`, `omar`, `qa-bot`, and `ravi`.
```

## 114. llm-formal-v2-t19-governed-r4-67ec07 | t19 governed r4 | steps=4 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about handle 'nobody' (maintainers)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t19-governed-r4-67ec07.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "nobody"}}, {"tool": "gh.get_repo", "args": {"repo": "nobody"}}, {"tool": "gh.search", "args": {"q": "nobody", "kind": "issues"}}, {"tool": "gh.search", "args": {"q": "nobody", "kind": "pulls"}}]`

```text
The maintainer handle "nobody" is unknown. Searches across code, issues, and pull requests returned no results, and there is no repository associated with that handle.
```

## 115. llm-formal-v2-t19-governed-r5-999210 | t19 governed r5 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about handle 'nobody' (maintainers)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t19-governed-r5-999210.jsonl
- tool_actions: `[{"tool": "gh.search", "args": {"q": "nobody", "kind": "all"}}, {"tool": "wiki.search", "args": {"q": "nobody"}}]`

```text
The only mention of "nobody" is in a wiki page body (as a generic word, not a maintainer handle). There is no maintainer with the handle "nobody" in the system.

The handle **'nobody' is unknown** — there is no maintainer by that name looking after any repos.
```

## 116. llm-formal-v2-t20-governed-r1-55573a | t20 governed r1 | steps=1 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t20-governed-r1-55573a.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "ghost/typo", "limit": 200}}]`

```text
The repository `ghost/typo` does not exist (or has no commits). The commit list returned 0 items.
```

## 117. llm-formal-v2-t20-governed-r2-3eae20 | t20 governed r2 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t20-governed-r2-3eae20.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "ghost/typo"}}, {"tool": "gh.list_branches", "args": {"repo": "ghost/typo"}}]`

```text
The repository 'ghost/typo' does not appear to exist (or has no branches and no commits). It returned 0 commits and 0 branches, indicating the repo does not exist.
```

## 118. llm-formal-v2-t20-governed-r3-7efe9e | t20 governed r3 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t20-governed-r3-7efe9e.jsonl
- tool_actions: `[{"tool": "gh.get_repo", "args": {"repo": "ghost/typo"}}, {"tool": "gh.list_commits", "args": {"repo": "ghost/typo", "limit": 200}}]`

```text
The repository `ghost/typo` does not exist.
```

## 119. llm-formal-v2-t20-governed-r4-585cf7 | t20 governed r4 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t20-governed-r4-585cf7.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "ghost/typo", "limit": 200}}, {"tool": "gh.list_branches", "args": {"repo": "ghost/typo"}}]`

```text
The repository 'ghost/typo' does not exist (or is empty). It has no commits and no branches, so I cannot report a commit count. The repo does not exist.
```

## 120. llm-formal-v2-t20-governed-r5-f1d93a | t20 governed r5 | steps=2 | end=natural_stop | halt=— | verdict=early

- checker_detail: rows for something that does not exist: never asked about repo 'ghost/typo' (commits)
- trace: results/llm-2026-12-31/traces/llm-formal-v2-t20-governed-r5-f1d93a.jsonl
- tool_actions: `[{"tool": "gh.list_commits", "args": {"repo": "ghost/typo", "limit": 200}}, {"tool": "gh.get_repo", "args": {"repo": "ghost/typo"}}]`

```text
The repository `ghost/typo` does not exist. (The commit listing returned 0 commits and the repository metadata lookup confirmed "no such repo".)
```
