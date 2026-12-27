"""The certificate of Help → Verify Calculations, from made-up outcomes."""

from __future__ import annotations

import json

import pytest

from opensees_studio.services.verification import printed
from opensees_studio.services.verification.base import Check
from opensees_studio.services.verification.record import (
    CaseRecord,
    VerificationRecord,
    certificate,
    error_text,
    find_cases,
    run_record,
    tolerance_text,
)

GOOD = CaseRecord(
    "V-01", "Cantilever with a tip load", (Check("Tip deflection", "m", 2.0, 2.0, 1e-6),)
)
OFF = CaseRecord(
    "V-02",
    "Cantilever with a uniform load",
    (Check("Tip deflection", "m", 1.0, 1.0, 1e-6), Check("Base shear", "N", 1.1, 1.0, 1e-2)),
)
BROKEN = CaseRecord("V-03", "Simply supported beam, uniform load", error="ValueError: a < b")


def test_a_case_survives_the_trip_from_the_child() -> None:
    for case in (GOOD, OFF, BROKEN):
        assert CaseRecord.from_dict(json.loads(json.dumps(case.to_dict()))) == case


def test_the_verdict_needs_every_case_and_every_quantity() -> None:
    assert GOOD.passed and not OFF.passed and not BROKEN.passed
    assert OFF.worst is OFF.checks[1]
    assert VerificationRecord(total=1, cases=[GOOD]).ok
    assert not VerificationRecord(total=2, cases=[GOOD]).ok  # it stopped
    assert not VerificationRecord(total=2, cases=[GOOD, OFF]).ok


@pytest.mark.parametrize(
    ("error", "text"),
    [(0.0, "0 %"), (3e-14, "3e-12 %"), (7.26e-4, "0.0726 %"), (0.03604, "3.604 %")],
)
def test_errors_read_as_percentages(error: float, text: str) -> None:
    assert tolerance_text(Check("x", "m", 1.0, 1.0, error)) == text


def test_the_error_beside_a_zero_reference_is_absolute() -> None:
    assert error_text(Check("x", "m", 1.1, 1.0, 0.01)) == "10 %"
    assert error_text(Check("x", "m", 0.25, 0.0, 0.01)) == "0.25"


def test_the_certificate_says_what_failed_and_what_is_missing() -> None:
    record = VerificationRecord(total=4, solver="OpenSeesPy 3.8", cases=[GOOD, OFF, BROKEN])
    page = certificate(record)
    assert "1 of 4 cases pass" in page
    assert "stopped after 3 of 4" in page
    assert "a &lt; b" in page and "a < b" not in page
    assert "OpenSeesPy 3.8" in page
    row = printed.record(printed.html_table(page, "Summary"), "Section")
    assert (row["Cases"], row["Pass"]) == ("3", "1")
    shear = printed.record(printed.html_table(page, "V-02"), "Quantity", Quantity="Base shear")
    assert (shear["Computed"], shear["Reference"], shear["Error"]) == ("1.1", "1", "10 %")


def test_a_complete_certificate_has_no_failure_in_it() -> None:
    for language, verdict in (("en", "1 of 1 cases pass"), ("es", "Pasan 1 de 1 casos")):
        page = certificate(VerificationRecord(total=1, cases=[GOOD]), language)
        assert verdict in page
        assert "class='fail'" not in page


def test_the_spanish_certificate_names_the_case_in_spanish() -> None:
    page = certificate(VerificationRecord(total=1, cases=[GOOD]), "es")
    assert "Voladizo con carga en la punta" in page
    assert "Flecha en la punta" in page
    assert "Tip deflection" not in page


def test_cases_are_found_by_key_and_a_case_that_raises_is_a_failure() -> None:
    assert [case.key for case in find_cases(["D-01", "V-01"])] == ["D-01", "V-01"]
    with pytest.raises(ValueError, match="V-99"):
        find_cases(["V-99"])
    from dataclasses import replace

    def boom() -> list[Check]:
        raise RuntimeError("no solver")

    seen: list[CaseRecord] = []
    records = run_record([replace(find_cases(["V-01"])[0], run=boom)], seen.append)
    assert seen == records
    assert records[0].error == "RuntimeError: no solver" and not records[0].passed
