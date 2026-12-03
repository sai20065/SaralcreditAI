"""Clause references never reach the translator. No network."""

from backend.voice import localize_reply


class _Echo:
    def translate(self, text, source, target):
        return text


def test_code_references_are_removed_and_sources_tail_is_kept():
    reply = ("See clause 14 (MUDRA_GENERAL/collateral.rbi_mandate) and (home.overview.1).\n\n"
             "(Sources: collateral.rbi_mandate)")
    assert localize_reply(_Echo(), reply, "hi") == "See clause 14 and.\n\n(Sources: collateral.rbi_mandate)"


def test_ordinary_brackets_and_web_addresses_stay():
    reply = "Register (Udyam) at the portal (udyamregistration.gov.in), up to Rs 5 lakh (1.5 percent)."
    assert localize_reply(_Echo(), reply, "kn") == reply


def test_english_is_untouched():
    reply = "As stated (eligibility.who_can_apply)."
    assert localize_reply(_Echo(), reply, "en") == reply
