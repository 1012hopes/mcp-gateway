# D5 控制台自测摘要

- 时间: 2027-01-01T11:24:09+08:00
- 结果: 92/92 项通过；0 失败
- 控制台地址: http://127.0.0.1:8766/（仅 127.0.0.1；由 `mcpctl console --no-open --port 8766` 启动）
- 审批编号: A=`apr-a1f96a2297`（批准→重发成功），B=`apr-94e857ae36`（拒绝→重发被拒）
- 链校验: 11:23 校验通过 · 链完整；verify rc=0

## 截图

- `results/d5-dashboard/00-prototype.png`
- `results/d5-dashboard/10-console-full.png`
- `results/d5-dashboard/12-approval-card.png`
- `results/d5-dashboard/11-trace-detail.png`
- `results/d5-dashboard/13-approve-flash.png`
- `results/d5-dashboard/14-approve-extract.png`
- `results/d5-dashboard/15-after-approve.png`
- `results/d5-dashboard/16a-deny-confirm.png`
- `results/d5-dashboard/16-deny-extract.png`
- `results/d5-dashboard/17-queue-empty.png`
- `results/d5-dashboard/18-trace-after-resend.png`
- `results/d5-dashboard/19-dirs-open.png`
- `results/d5-dashboard/20-side-by-side.png`

## 今日计数对账（控制台 /api/state vs mcpctl status）

| 字段 | 自测前 | 自测后 | 增量 | 控制台 | status | 一致 |
| --- | --- | --- | --- | --- | --- | --- |
| total_calls | 20 | 27 | 7 | 27 | 27 | ✓ |
| forwarded | 6 | 8 | 2 | 8 | 8 | ✓ |
| r1_cache | 3 | 4 | 1 | 4 | 4 | ✓ |
| r2_blocks | 0 | 0 | 0 | 0 | 0 | ✓ |
| r3_blocks | 0 | 0 | 0 | 0 | 0 | ✓ |
| secret_blocks | 3 | 4 | 1 | 4 | 4 | ✓ |
| secret_filtered | 0 | 0 | 0 | 0 | 0 | ✓ |
| r5_pending | 5 | 7 | 2 | 7 | 7 | ✓ |
| r5_approved | 3 | 4 | 1 | 4 | 4 | ✓ |
| r5_denied | 2 | 3 | 1 | 3 | 3 | ✓ |
| r5_delete_denied | 0 | 0 | 0 | 0 | 0 | ✓ |
| false_positives | 0 | 0 | 0 | 0 | 0 | ✓ |
| gateway_off | 0 | 0 | 0 | 0 | 0 | ✓ |

## 审批队列计数对账

| 计数 | 控制台 | status | 一致 |
| --- | --- | --- | --- |
| pending | 0 | 0 | ✓ |
| approved | 0 | 0 | ✓ |
| denied | 3 | 3 | ✓ |
| consumed | 6 | 6 | ✓ |
| expired | 3 | 3 | ✓ |
| total | 12 | 12 | ✓ |

## 检查项

- PASS `token_present`
- PASS `gateway_restart_rc0`
- PASS `gateway_port_8765_open`
- PASS `token_unchanged_after_restart`
- PASS `restart_output_no_token`
- PASS `status_before_rc0`
- PASS `status_before_no_token`
- PASS `console_started_address_printed`
- PASS `console_startup_no_token`
- PASS `console_page_served`
- PASS `console_page_meta_token_present`
- PASS `console_page_no_proxy_token`
- PASS `console_page_offline_no_demo`
- PASS `console_headers_csp_frame_deny`
- PASS `security_guards_reject`
- PASS `state_schema_v1`
- PASS `state_service_running`
- PASS `baseline_pending_empty`
- PASS `baseline_chain_ok`
- PASS `baseline_state_matches_daily_before`
- PASS `dom_live_badge`
- PASS `dom_run_label_running`
- PASS `dom_kpi_today_matches_state`
- PASS `dom_empty_approvals_quiet_state`
- PASS `dom_trace_rows_and_chart`
- PASS `dom_no_simulate_button`
- PASS `dom_folds_collapsed_default`
- PASS `dom_url_has_no_token`
- PASS `mcp_read1_forward_ok`
- PASS `mcp_read2_r1_cache`
- PASS `mcp_secret_env_blocked`
- PASS `mcp_secret_event_id`
- PASS `mcp_write_a_pending`
- PASS `mcp_write_b_pending`
- PASS `state_pending_two`
- PASS `pending_card_metadata`
- PASS `pending_card_facts_len_hash`
- PASS `pending_card_preview_matches_content`
- PASS `preview_files_exist_local_only`
- PASS `preview_file_has_content`
- PASS `sqlite_and_chain_no_plaintext`
- PASS `state_pending_counts`
- PASS `trace_pending_row_observed_time`
- PASS `trace_secret_row_markable`
- PASS `dom_two_approval_cards`
- PASS `trace_detail_expanded_fields`
- PASS `approve_flash_overlay_visible`
- PASS `approve_extract_animation_active`
- PASS `approve_card_removed_dom`
- PASS `approve_queue_reflow_b_moved_up`
- PASS `state_after_approve_pending_b_only`
- PASS `preview_a_removed_after_approve`
- PASS `trace_has_approved_event`
- PASS `daily_r5_approved_incremented`
- PASS `mcp_resend_a_success_written`
- PASS `trace_has_approved_execute_row`
- PASS `state_after_resend_counts_approved_consumed`
- PASS `deny_overlay_visible`
- PASS `deny_extract_animation_active`
- PASS `deny_card_removed_dom`
- PASS `deny_queue_empty_state_shown`
- PASS `state_after_deny_pending_empty`
- PASS `preview_b_removed_after_deny`
- PASS `trace_has_denied_event`
- PASS `daily_r5_denied_incremented`
- PASS `mcp_resend_b_denied_file_absent`
- PASS `dom_final_shows_approved_and_executed_rows`
- PASS `dom_final_pending_zero`
- PASS `dom_final_shows_denied_rows`
- PASS `folds_open_reveal_real_dirs_and_system`
- PASS `reconcile_daily_all_13_fields_match_status`
- PASS `reconcile_queue_counts_match_status`
- PASS `reconcile_status_no_token`
- PASS `daily_delta_expected`
- PASS `kpi_formula_matches_counts`
- PASS `final_queue_state_relative_to_baseline`
- PASS `verify_rc0_chain_ok`
- PASS `list_shows_no_pending`
- PASS `screenshot::00-prototype.png`
- PASS `screenshot::10-console-full.png`
- PASS `screenshot::11-trace-detail.png`
- PASS `screenshot::12-approval-card.png`
- PASS `screenshot::13-approve-flash.png`
- PASS `screenshot::14-approve-extract.png`
- PASS `screenshot::15-after-approve.png`
- PASS `screenshot::16a-deny-confirm.png`
- PASS `screenshot::16-deny-extract.png`
- PASS `screenshot::17-queue-empty.png`
- PASS `screenshot::18-trace-after-resend.png`
- PASS `screenshot::19-dirs-open.png`
- PASS `screenshot::20-side-by-side.png`
- PASS `tokens_absent_from_evidence`
