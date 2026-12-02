from app.utils.hadith_numbers import display_number, first_number, lookup_key, number_parts


def test_plain_and_variant_numbers():
    assert number_parts("8 a") == ["8a"]
    assert display_number("8 a") == "8a"
    assert first_number("8 a") == "8a"
    assert display_number("5") == "5"


def test_grouped_numbers():
    assert number_parts("958, 959, 960, 961") == ["958", "959", "960", "961"]
    assert display_number("958, 959, 960, 961") == "958-961"
    assert display_number("12, 14") == "12, 14"
    assert first_number("958, 959") == "958"


def test_lookup_key_from_urls():
    assert lookup_key("958-961") == "958"
    assert lookup_key("8 a") == "8a"
    assert lookup_key("12,14") == "12"
