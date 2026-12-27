from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import app.db.customer_chat_persistence as customer_persistence
import pytest
from app.domain.conversation import SupportedLanguage
from app.services.conversations.address_safety import (
    ADDRESS_CONTENT_CLASSIFICATION,
    ADDRESS_CONTENT_PLACEHOLDER,
    contains_address_content,
    detect_address_handoff_language,
)
from app.services.customer_chat import CustomerMessageCommand


@pytest.mark.parametrize(
    "text",
    [
        "Delivery address: 12 Krishna Street, Arakkonam",
        "Please deliver to my house at 12, Krishna Road",
        "Mera ghar no 12, Krishna Gali, Arakkonam",
        "Mera address 12 Krishna Veedhi, Arakkonam",
        "12 Krishna Veedhi, Arakkonam",
        "12 Krishna, Arakkonam",
        "You can come to 12 Krishna, Arakkonam.",
        "I'll be at 12 Krishna, Arakkonam after 6.",
        "The gate is green. Please deliver to 12 Krishna, Arakkonam. I will wait there.",
        "I'm at 12 Krishna, Arakkonam.",
        "We are located at 12 Krishna, Arakkonam.",
        "You can visit 12 Krishna, Arakkonam.",
        "You can come to 12 Krishna Arakkonam.",
        "I'll be there at 12 Krishna, Arakkonam.",
        "Please meet me at 12 Lake View, Arakkonam after 5 pm.",
        "I'm at 12 Krishna, Arakkonam.",
        "We are located at 12 Krishna, Arakkonam.",
        "You can visit 12 Krishna, Arakkonam.",
        "You can come to 12 Krishna Arakkonam.",
        "I'll be there at 12 Krishna, Arakkonam.",
        "Near temple, Arakkonam",
        "Opposite the government school, Arakkonam",
        "Block B, Green Heights, Chennai",
        "Flat 12, Krishna Enclave, Arakkonam",
        "2nd floor, Green Enclave, Arakkonam",
        "12, Lake View, Arakkonam",
        "Near temple in Arakkonam",
        "Behind the government school in Chennai",
        "Beside Green Heights apartment",
        "I live in Green Heights, Chennai",
        "My building is Green Heights in Chennai",
        "Opposite Government School Chennai",
        "At Krishna Enclave, Arakkonam",
        "Block B Green Heights Chennai",
        "Lake View apartment, Arakkonam",
        "Second floor in Green Enclave",
        "मेरा पता: मकान 12, कृष्णा गली, अरक्कोणम",
        "வீட்டு எண் 12, கிருஷ்ணா தெரு, அரக்கோணம்",
        "டெலிவரி முகவரி: கிருஷ்ணா சாலை, அரக்கோணம்",
        "డెలివరీ చిరునామా: ఇల్లు 12, కృష్ణ వీధి, అరక్కోణం",
        "మా ఇల్లు 12, కృష్ణ వీధి, అరక్కోణం",
        "Maa illu 12, Krishna Veedhi, Arakkonam",
        "You can come to 12 Krishna, Arakkonam.",
        "I'll be at 12 Krishna, Arakkonam after 6.",
        "The gate is green. Please deliver to 12 Krishna, Arakkonam. I will wait there.",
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
        "Where are directions to the temple in Arakkonam?",
        "How do I get to the government school in Chennai?",
        "I will be at the temple in Arakkonam after 6.",
        "Please come to the government school in Chennai.",
        "Meet me at the market in Arakkonam tomorrow.",
        "Please visit 12 temples in Chennai.",
        "Green Heights apartment is a famous building in Chennai.",
        "I saw a film named Green Heights in Chennai.",
        "The temple in Arakkonam is busy today.",
        "Opposite Government School Chennai opened last year.",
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


def _command(text: str) -> CustomerMessageCommand:
    return CustomerMessageCommand(
        text=text,
        language_hint=SupportedLanguage.ENGLISH,
        operation_namespace="customer-message",
        key_version=1,
        key_digest=b"k" * 32,
        request_hash=b"h" * 32,
        request_id="addr01-unit-request",
        now=datetime(2026, 12, 27, 12, 0, tzinfo=UTC),
    )


@pytest.mark.parametrize(
    "canary",
    [
        "Delivery address: 12 Krishna Street, Arakkonam",
        "Mera ghar no 12, Krishna Veedhi, Arakkonam",
        "ડિલિવરી સરનામું ઘર 12",
        "டெலிவரி முகவரி: கிருஷ்ணா தெரு, அரக்கோணம்",
        "డెలివరీ చిరునామా: ఇల్లు 12, కృష్ణ వీధి, అరక్కోణం",
        "Maa illu 12, Krishna Veedhi, Arakkonam",
    ],
)
def test_inbound_message_constructor_persists_only_placeholder_and_classification(
    canary: str,
) -> None:
    message = customer_persistence._new_inbound_message(
        tenant_id=uuid4(),
        conversation_id=uuid4(),
        command=_command(canary),
        body=canary,
    )

    assert message.body_redacted == ADDRESS_CONTENT_PLACEHOLDER
    assert message.body_ciphertext is None
    assert message.intent == ADDRESS_CONTENT_CLASSIFICATION
    if "డెలివరీ" in canary or "మా ఇల్లు" in canary:
        assert message.language == "te"
    assert message.pii_scrubbed is True
    assert canary not in str(message.body_redacted)
    assert canary not in str(message.intent)
    assert canary not in repr(_command(canary))


def test_inbound_message_constructor_fails_closed_when_detector_raises(monkeypatch) -> None:
    def detector_failure(_value: object) -> bool:
        raise RuntimeError("detector unavailable")

    monkeypatch.setattr(customer_persistence, "contains_address_content", detector_failure)
    canary = "12 Krishna Veedhi, Arakkonam"
    message = customer_persistence._new_inbound_message(
        tenant_id=uuid4(),
        conversation_id=uuid4(),
        command=_command(canary),
        body=canary,
    )

    assert message.body_redacted == ADDRESS_CONTENT_PLACEHOLDER
    assert message.body_ciphertext is None
    assert message.intent == ADDRESS_CONTENT_CLASSIFICATION


def test_address_handoff_language_recognizes_telugu_and_other_scripts() -> None:
    assert detect_address_handoff_language("డెలివరీ చిరునామా: ఇల్లు 12", "en") == "te"
    assert detect_address_handoff_language("வீட்டு எண் 12, தெரு", "en") == "ta"
    assert detect_address_handoff_language("मेरा घर नंबर 12", "en") == "hi"
    assert detect_address_handoff_language("Maa illu 12, Krishna Veedhi", None) == "te"
    assert (
        detect_address_handoff_language("Mera ghar no 12, Krishna Gali", "hinglish") == "hinglish"
    )
