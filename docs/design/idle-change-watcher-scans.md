# Idle change-watcher scans

A WebSocket-only gateway retains its UI change-watcher after the last client disconnects. The loop still computes every on-disk signature every 0.5 seconds, even though `_broadcast_global_event` drops resulting events without a registered WebSocket transport or a stdio RPC channel. Repeated scans are unnecessary when no UI can receive them.

Gate only the UI skin/signature broadcast calls on the existing broadcast consumer criterion: a live WebSocket transport or stdio RPC. Retain cached signatures and timestamps while disconnected, so reconnection notices changes made during the gap. Initial attachment already supplies current snapshots and skin data. Add no timer, dependency, process, or configuration flag.

Tests must show no UI scans while disconnected, scans resume for either transport, and a real cron-file change made while disconnected produces `cron.changed` after reconnection. Reverting the gate must fail the idle test. This source patch requires normal independent review and protected merge before any runtime activation; it does not certify an installed performance outcome.
