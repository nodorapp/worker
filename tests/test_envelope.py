from worker.envelope import parse_envelope


def test_parse_envelope_decodes_the_json_payload() -> None:
    fields = {
        "job_id": "job-1",
        "job_type": "echo",
        "idempotency_key": "idem-1",
        "payload": '{"message": "hello"}',
        "enqueued_at": "2026-12-19T00:00:00Z",
        "attempt": "0",
    }

    envelope = parse_envelope(fields)

    assert envelope.job_id == "job-1"
    assert envelope.job_type == "echo"
    assert envelope.idempotency_key == "idem-1"
    assert envelope.payload == {"message": "hello"}
    assert envelope.enqueued_at == "2026-12-19T00:00:00Z"
    assert envelope.attempt == 0
