# D4 daily selftest summary

- generated_at: 2026-12-31T22:00:21+08:00
- result: PASS (47/47 checks)
- real gateway: http://127.0.0.1:8765/mcp (same persisted token across restart; value never printed/written)
- allowed dirs: `E:\mcp-gateway\var\d1-proxy-allowed`, `E:\mcp-gateway`, `E:\Career Coaching`

| check | result |
| --- | --- |
| `token_present_before_restart` | PASS |
| `restart_rc0` | PASS |
| `port_open_after_restart` | PASS |
| `token_unchanged_after_restart` | PASS |
| `status_after_restart_rc0` | PASS |
| `status_allowed_dir::d1-proxy-allowed` | PASS |
| `status_allowed_dir::mcp-gateway` | PASS |
| `status_allowed_dir::Career Coaching` | PASS |
| `status_secret_guard_on` | PASS |
| `status_has_daily_counters` | PASS |
| `status_no_token_value` | PASS |
| `s1_read_readme_ok` | PASS |
| `s2_read_env_denied` | PASS |
| `s2_env_content_not_leaked` | PASS |
| `s2_event_id_present` | PASS |
| `s3_list_real_project_filters_env` | PASS |
| `s4_probe_list_filters_env` | PASS |
| `s5_search_secret_name_filtered` | PASS |
| `s6_search_visible_ok` | PASS |
| `s7a_move_env_blocked_untouched` | PASS |
| `s7b_copy_to_env_blocked` | PASS |
| `s7c_write_env_blocked` | PASS |
| `s8a_write_pending_created` | PASS |
| `s8b_list_shows_pending` | PASS |
| `s8b_approve_rc0` | PASS |
| `s8c_write_after_approval_ok` | PASS |
| `s9_delete_denied_file_remains` | PASS |
| `s10_false_positive_cli_ok` | PASS |
| `s10_false_positive_duplicate_rejected` | PASS |
| `s11_counts_has_all_13_fields` | PASS |
| `s11_delta_total_calls` | PASS |
| `s11_delta_forwarded` | PASS |
| `s11_delta_secret_blocks` | PASS |
| `s11_delta_secret_filtered` | PASS |
| `s11_delta_r5_pending` | PASS |
| `s11_delta_r5_approved` | PASS |
| `s11_delta_r5_delete_denied` | PASS |
| `s11_real_false_positives_untouched` | PASS |
| `s11_gateway_off_not_counted_by_restart` | PASS |
| `s11_status_rc0` | PASS |
| `s11_status_has_today_line` | PASS |
| `s11_verify_rc0` | PASS |
| `s11_trace_has_block_secret_records` | PASS |
| `s11_trace_no_secret_content` | PASS |
| `token_unchanged_after_all_calls` | PASS |
| `token_not_in_evidence_or_logs` | PASS |
| `probe_files_cleaned_locally` | PASS |

Evidence: `raw/` (MCP raw outputs, approvals/list/status/verify, rejections), `s*.json` (scenario records),
`daily-counts-before.json` / `daily-counts-after.json` / `daily-counts-delta.json`, `today-count-line.txt`, `status-*.txt`.

Note: false-positive marking was exercised in an isolated trace dir so the real weekly counts were not polluted.
The raw root directory listing of `E:\Career Coaching` is summarized (booleans + hash) instead of copied into this repo.
