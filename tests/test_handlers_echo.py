from worker.handlers.echo import handle


def test_handle_echoes_the_message() -> None:
    assert handle({"message": "hello"}) == "echo/hello"


def test_handle_defaults_to_empty_message() -> None:
    assert handle({}) == "echo/"
