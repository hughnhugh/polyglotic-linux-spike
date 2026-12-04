from polyglotic_desktop.core.shared.papers import (
    COUNTRY_MINIMUM_AGES,
    MINIMUM_AGE,
    minimum_age,
)


def test_country_age_table_contains_only_iso_countries_with_higher_floors() -> None:
    assert all(
        len(country) == 2 and country.isupper() for country in COUNTRY_MINIMUM_AGES
    )
    assert all(MINIMUM_AGE < age <= 18 for age in COUNTRY_MINIMUM_AGES.values())
    assert COUNTRY_MINIMUM_AGES == {
        "AT": 14,
        "AW": 16,
        "BG": 14,
        "BQ": 16,
        "BR": 18,
        "CA": 14,
        "CL": 14,
        "CN": 14,
        "CO": 14,
        "CW": 16,
        "CY": 14,
        "CZ": 15,
        "DE": 16,
        "ES": 14,
        "FR": 15,
        "GR": 15,
        "HR": 16,
        "HU": 16,
        "IE": 16,
        "IT": 14,
        "JP": 15,
        "KR": 14,
        "LI": 16,
        "LT": 14,
        "LU": 16,
        "NL": 16,
        "PE": 14,
        "PL": 16,
        "RO": 16,
        "RS": 15,
        "SI": 16,
        "SK": 16,
        "SM": 16,
        "SX": 16,
        "VE": 14,
        "VN": 15,
    }
    assert (minimum_age("BR"), minimum_age("DE"), minimum_age("US")) == (18, 16, 13)
