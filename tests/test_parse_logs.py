from parser.parse_logs import classify, normalize_message, parse_log_line


def test_classifies_connection_failure() -> None:
    event = parse_log_line(
        '2026-12-14 17:39:48.205 UTC [110] FATAL:  password authentication failed for user "supportpilot"'
    )
    assert event is not None
    assert event.category == "connection_failure"


def test_classifies_slow_query() -> None:
    event = parse_log_line(
        "2026-12-14 17:39:49.452 UTC [132] LOG:  duration: 1005.583 ms  statement: SELECT pg_sleep(1);"
    )
    assert event is not None
    assert event.category == "slow_query"


def test_classifies_deadlock() -> None:
    event = parse_log_line("2026-12-14 17:39:51.672 UTC [153] ERROR:  deadlock detected")
    assert event is not None
    assert event.category == "deadlock"


def test_classifies_too_many_connections() -> None:
    event = parse_log_line("2026-12-14 17:39:55.753 UTC [883] FATAL:  sorry, too many clients already")
    assert event is not None
    assert event.category == "too_many_connections"


def test_classifies_disk_full() -> None:
    event = parse_log_line(
        "2026-12-14 17:40:01.000 UTC [900] ERROR:  could not write file: No space left on device"
    )
    assert event is not None
    assert event.category == "disk_full"


def test_classifies_other() -> None:
    event = parse_log_line("2026-12-14 17:40:02.000 UTC [901] ERROR:  relation does_not_exist does not exist")
    assert event is not None
    assert event.category == "other"


def test_ignores_normal_connection_audit_entries() -> None:
    event = parse_log_line(
        "2026-12-14 17:40:03.000 UTC [902] LOG:  connection authorized: user=supportpilot database=supportpilot"
    )
    assert event is None


def test_normalizes_numbers_and_ids_into_a_signature() -> None:
    signature = normalize_message("process=123 failed for id=456 after 7.5 seconds")
    assert signature == "process=<id> failed for id=<id> after <number> seconds"
