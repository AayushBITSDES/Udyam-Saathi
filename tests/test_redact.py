import pytest

from app.agent import plain_yes
from app.session import Session


def test_vault_value_is_masked_however_it_is_punctuated():
    session = Session()
    session.store_vault("bank_account", "9876543210")
    session.store_vault("pan", "ABCDP1234F")
    masked = session.mask_vault("Account 9876, 5432, 10 and pan abcdp 1234 f")
    assert "5432" not in masked and "abcdp" not in masked


@pytest.mark.parametrize(
    "text, ok",
    [
        ("Yes, Sunita Mehta.", False), ("हाँ, मेरा नाम सुनीता मेहता है।", False), ("Yes, I work alone.", False),
        ("Everything is correct.", True), ("सब सही है।", True), ("हाँजी", True), ("haan sahi hai", True),
        ("Yes, no changes", True), ("That's correct", True),
    ],
)
def test_plain_yes(text, ok):
    assert plain_yes(text) is ok
