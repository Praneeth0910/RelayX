from __future__ import annotations

import pytest

from app.services.conversations.address_safety import (
    ADDRESS_CONTENT_PLACEHOLDER,
    contains_address_content,
)


@pytest.mark.parametrize(
    "text",
    [
        "Delivery address: 12 Krishna Street, Arakkonam",
        "Please deliver to my house at 12, Krishna Road",
        "Mera ghar no 12, Krishna Gali, Arakkonam",
        "Mera address 12 Krishna Veedhi, Arakkonam",
        "12 Krishna Veedhi, Arakkonam",
        "मेरा पता: मकान 12, कृष्णा गली, अरक्कोणम",
        "வீட்டு எண் 12, கிருஷ்ணா தெரு, அரக்கோணம்",
        "டெலிவரி முகவரி: கிருஷ்ணா சாலை, அரக்கோணம்",
        "డెలివరీ చిరునామా: ఇల్లు 12, కృష్ణ వీధి, అరక్కోణం",
        "మా ఇల్లు 12, కృష్ణ వీధి, అరక్కోణం",
        "Maa illu 12, Krishna Veedhi, Arakkonam",
        "Mera ghar no 12, Krishna Veedhi, Arakkonam",
        "12 Krishna Veedhi, Arakkonam",
    ],
)
def test_address_content_is_detected_before_interpretation(text: str) -> None:
    assert contains_address_content(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "Please deliver tomorrow afternoon.",
        "I will be available after 5 pm.",
        "Can you try again on Monday?",
        "My phone number is 9876543210.",
        "600003",
        "I need help with my delivery status.",
        "The roadmap for the project is ready.",
    ],
)
def test_non_address_messages_and_numeric_identifiers_alone_are_not_address_content(
    text: str,
) -> None:
    assert contains_address_content(text) is False


def test_unknown_script_fails_closed_without_exposing_input() -> None:
    assert contains_address_content("عنوان التسليم في شارع النخيل") is True


def test_fixed_placeholder_is_non_sensitive() -> None:
    assert ADDRESS_CONTENT_PLACEHOLDER == "[ADDRESS_CONTENT_WITHHELD]"
    assert contains_address_content(ADDRESS_CONTENT_PLACEHOLDER) is False
