from agent_kanban.verdict import parse_verdict


def test_pass_em_dash():
    v = parse_verdict("noise\nRESULT: PASS — implemented and committed", exit_code=0)
    assert v.status == "passed"
    assert v.summary == "implemented and committed"


def test_fail_double_hyphen():
    v = parse_verdict("ohno\nRESULT: FAIL -- tests broken", exit_code=1)
    assert v.status == "failed"
    assert v.summary == "tests broken"


def test_fail_en_dash():
    v = parse_verdict("RESULT: FAIL – flaky", exit_code=2)
    assert v.status == "failed"


def test_inconclusive_when_no_marker():
    v = parse_verdict("just a wall of logs\nno marker\n", exit_code=0)
    assert v.status == "inconclusive"
    assert "no result line" in v.summary.lower()


def test_inconclusive_when_marker_too_far_back():
    earlier = "RESULT: PASS — ok\n"
    noise = "\n".join([f"line {i}" for i in range(80)])
    v = parse_verdict(earlier + noise, exit_code=0)
    assert v.status == "inconclusive"  # Only last 50 lines are scanned


def test_uses_last_marker_when_multiple():
    text = "RESULT: PASS — first\n" + "x\n" * 5 + "RESULT: FAIL — second"
    v = parse_verdict(text, exit_code=1)
    assert v.status == "failed"
    assert v.summary == "second"
