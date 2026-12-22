from worker.pdf.address import format_address


def test_format_address_joins_only_the_fields_that_are_set() -> None:
    assert format_address({"city": "Metropolis", "country": "USA"}) == "Metropolis, USA"
    assert format_address({}) == ""
    assert (
        format_address(
            {
                "street": "123 Main St",
                "city": "Metropolis",
                "state": "NY",
                "postal_code": "10001",
                "country": "USA",
            }
        )
        == "123 Main St, Metropolis, NY, 10001, USA"
    )
