"""Coverage tests for the deterministic multilingual response catalogue."""

import pytest

from app.domain.conversation import SupportedLanguage
from app.services.conversations.engine import ReplyTemplate
from app.services.conversations.templates import TEMPLATES, render_reply


def test_every_reply_template_exists_for_each_supported_language() -> None:
    for language in SupportedLanguage:
        assert set(TEMPLATES[language]) == set(ReplyTemplate)
        for template, text in TEMPLATES[language].items():
            if template is ReplyTemplate.NONE:
                assert text == ""
            else:
                assert text.strip()


@pytest.mark.parametrize(
    ("language", "template", "expected"),
    [
        (SupportedLanguage.ENGLISH, ReplyTemplate.CONFIRM_RTO, "Please confirm clearly"),
        (SupportedLanguage.HINDI, ReplyTemplate.CONFIRM_RTO, "कृपया स्पष्ट रूप से पुष्टि"),
        (SupportedLanguage.HINGLISH, ReplyTemplate.CONFIRM_RTO, "Please clearly confirm"),
        (SupportedLanguage.TAMIL, ReplyTemplate.CONFIRM_RTO, "தெளிவாக உறுதிப்படுத்தவும்"),
    ],
)
def test_reply_rendering_uses_the_selected_language(language, template, expected) -> None:
    assert expected in render_reply(template, language)
