import json
import os

from app.agent import (
    MEDS_FILE,
    add_medication_reminder,
    check_drug_interactions,
    sanitize_pii,
)


def test_sanitize_pii_email() -> None:
    input_text = "Please send updates to my email patient123@example.com"
    sanitized = sanitize_pii(input_text)
    assert "patient123@example.com" not in sanitized
    assert "[REDACTED_EMAIL]" in sanitized


def test_sanitize_pii_phone() -> None:
    input_text = "You can reach me at 123-456-7890 for scheduling."
    sanitized = sanitize_pii(input_text)
    assert "123-456-7890" not in sanitized
    assert "[REDACTED_PHONE]" in sanitized


def test_sanitize_pii_name() -> None:
    input_text = "I am John Doe, and my doctor is Dr. Smith."
    sanitized = sanitize_pii(input_text)
    assert "John Doe" not in sanitized
    assert "i am [REDACTED_NAME]" in sanitized


def test_add_medication_reminder_validation() -> None:
    # Remove file if exists
    if os.path.exists(MEDS_FILE):
        os.remove(MEDS_FILE)

    # Attempt to add medication with empty fields
    res = add_medication_reminder("", "10mg", "Daily")
    assert "Error" in res
    assert not os.path.exists(MEDS_FILE)

    # Successful addition
    res_success = add_medication_reminder("Aspirin", "81mg", "Daily")
    assert "Success" in res_success
    assert os.path.exists(MEDS_FILE)

    # Check contents
    with open(MEDS_FILE) as f:
        data = json.load(f)
    assert len(data) == 1
    assert data[0]["name"] == "Aspirin"
    assert data[0]["dosage"] == "81mg"


def test_check_drug_interactions_logic() -> None:
    # Test single drug warning
    res_single = check_drug_interactions(["Aspirin"])
    assert "Please specify at least two drugs" in res_single

    # Test critical pair (Aspirin & Warfarin)
    res_critical = check_drug_interactions(["Aspirin", "Warfarin"])
    assert "WARNINGS FOUND" in res_critical
    assert "bleeding" in res_critical.lower()
