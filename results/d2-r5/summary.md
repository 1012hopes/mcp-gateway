# D2.2 R5 写治理自测结果（raw）

- 运行时间: 2026-12-31 18:58:44 +0800
- 结论: 全部通过 (7/7 场景通过)
- 代理端口: 127.0.0.1:8781（独立端口，未触碰 8765 上运行中的代理与 .d1-probe-token）
- 上游: node @modelcontextprotocol/server-filesystem@2.6.0（可写，无 --read-only）
- 审批由本机 CLI scripts/r5_approve.py 执行

| 场景 | 结果 | 检查项 | trace 动作 | 审批链事件 |
|---|---|---|---|---|
| s1-approval-flow | 通过 | 105/105 | {'await_approval': 7, 'forward': 2, 'deny': 1} | pending(write_file) → pending(write_file) → approved(write_file) → executed(write_file) → pending(write_file) → denied(write_file) → denied(write_file) → pending(write_file) → approved(write_file) → pending(write_file) → pending(append_file) → executed(write_file) → pending(append_file) |
| s2-delete-policy-deny | 通过 | 29/29 | {'deny': 2} | denied(delete_file) → denied(delete_directory) |
| s3-delete-enabled-confirm | 通过 | 23/23 | {'await_approval': 2, 'forward': 1} | pending(delete_file) → approved(delete_file) → executed(delete_file) → pending(delete_file) |
| s4-expiry | 通过 | 48/48 | {'await_approval': 4, 'forward': 2} | pending(write_file) → approved(write_file) → expired(write_file) → pending(write_file) → approved(write_file) → executed(write_file) → pending(write_file) → expired(write_file) → pending(write_file) → approved(write_file) → executed(write_file) |
| s5-low-risk | 通过 | 23/23 | {'forward': 2} | executed(create_directory) → executed(copy_file) |
| s5b-low-risk-configured-confirm | 通过 | 30/30 | {'await_approval': 2, 'forward': 1, 'deny': 1} | pending(create_directory) → approved(create_directory) → executed(create_directory) → pending(copy_file) → denied(copy_file) → denied(copy_file) |
| s6-split-small-writes | 通过 | 41/41 | {'await_approval': 4, 'forward': 2} | pending(write_file) → pending(write_file) → approved(write_file) → pending(write_file) → executed(write_file) → pending(write_file) → approved(write_file) → executed(write_file) |

