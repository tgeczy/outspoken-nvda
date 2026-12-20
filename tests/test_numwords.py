# -*- coding: utf-8 -*-
"""The number reader.

Numbers are the one thing every one of these engines gets wrong in the same
way: `RULZ` bucket 26 holds the ten digit names and nothing else, so `30` is
"three zero".  Fixing that is an addition in front of the rules, so it is
testable without any engine data at all -- no ROM, no emulator, no audio.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "addon", "synthDrivers", "_outspoken"))
import numwords                                               # noqa: E402


@pytest.mark.parametrize("n,want", [
    (0, "zero"), (7, "seven"), (13, "thirteen"), (20, "twenty"),
    (30, "thirty"), (42, "forty two"), (99, "ninety nine"),
    (100, "one hundred"), (101, "one hundred one"),
    (115, "one hundred fifteen"), (999, "nine hundred ninety nine"),
    (1000, "one thousand"),
    (1234, "one thousand two hundred thirty four"),
    (1000000, "one million"),
    (2000000000, "two billion"),
    (10 ** 12, "one trillion"),
    (10 ** 15, "one quadrillion"),
    (10 ** 18, "large number"),
    (-5, "minus five"),
    (-10 ** 18, "minus large number"),
])
def test_cardinal(n, want):
    assert numwords.cardinal(n) == want


@pytest.mark.parametrize("n,want", [
    (1, "first"), (2, "second"), (3, "third"), (4, "fourth"),
    (5, "fifth"), (8, "eighth"), (9, "ninth"), (12, "twelfth"),
    (20, "twentieth"), (21, "twenty first"), (30, "thirtieth"),
])
def test_ordinal(n, want):
    assert numwords.ordinal(n) == want


@pytest.mark.parametrize("text,want", [
    # The cases Tomi reported: multi-digit numbers were unspeakable.
    ("30", "thirty"),
    ("30 40 50", "thirty forty fifty"),
    ("25", "twenty five"),
    ("chapter 12", "chapter twelve"),
    # Grouping and decimals.
    ("1,234", "one thousand two hundred thirty four"),
    ("1,000,000,000,000,000", "one quadrillion"),
    ("3.14", "three point one four"),
    ("1,234.50", "one thousand two hundred thirty four point five zero"),
    # A bare leading dot is not a number: "that is it. 5 items"
    # would otherwise lose its sentence break.
    (".5", ".5"),
    # Signs and ordinals.
    ("-7 items", "minus seven items"),
    ("the 3rd", "the third"),
    ("the 21st", "the twenty first"),
    # Nothing to do.
    ("no digits here", "no digits here"),
    ("", ""),
])
def test_normalise(text, want):
    assert numwords.normalise(text) == want


#: outspoken-speech#10: a number written with leading zeros is a code, not an
#: amount.  It was converted as an integer, so a six-digit one-time code was
#: read as a five-digit amount and "007" as "seven".  Tomi's rule, from the
#: same class in ssi263-speech#65: said digit by digit, the zeros with it.
#: tests/test_numbers_c.py holds the host to the same strings.
LEADING_ZEROS = [
    ("code 047291", "code zero four seven two nine one"),
    ("007", "zero zero seven"),
    ("zip 02134", "zip zero two one three four"),
    ("at 09:05", "at zero nine:zero five"),
    ("00.5", "zero zero point five"),
    ("-007", "minus zero zero seven"),
    ("007,123", "zero zero seven one two three"),
    ("00", "zero zero"),
]
#: ...and what that rule must leave alone.
NOT_LEADING_ZEROS = [
    ("0", "zero"),
    ("0.5", "zero point five"),
    ("1.05", "one point zero five"),
    ("10", "ten"),
    ("100", "one hundred"),
    ("1,005", "one thousand five"),
    ("the 05th", "the fifth"),
]
LEADING_ZEROS_ES = [
    ("clave 007", "clave cero cero siete"),
    ("0", "cero"),
    ("10", "diez"),
]


#: A number that ends a sentence.  The pattern refused any number followed by
#: a full stop, to keep "192.168.0.1" whole, so "It costs 1,234." fell back
#: to its pieces -- "one,two hundred thirty four." -- and "It is 3.5." was not
#: read as a number at all.  Only a stop with more of the token after it
#: makes a number part of something else.  (Found and fixed in ssi263-speech,
#: whose number module descends from this one.)
SENTENCE_END = [
    ("It costs 1,234.", "It costs one thousand two hundred thirty four."),
    ("There are 1,234,567.", "There are one million two hundred thirty four "
                             "thousand five hundred sixty seven."),
    ("It is 3.5.", "It is three point five."),
    ("You owe 1,234.50.",
     "You owe one thousand two hundred thirty four point five zero."),
    ("pi is 3.14...", "pi is three point one four..."),
    ("-1,234.", "minus one thousand two hundred thirty four."),
]
#: ...and what it must still leave whole, with or without a stop after it.
STILL_WHOLE = [
    ("It is 25.", "It is twenty five."),
    ("192.168.0.1", "192.168.0.1"),
    ("192.168.0.1.", "192.168.0.1."),
    ("v2.1.3.", "v2.1.3."),
    ("0.7.3.", "0.7.3."),
    ("1.5.6", "1.5.6"),
    ("1.5x", "1.5x"),
    ("3.5.x", "3.5.x"),
    ("1,234.5.6", "one,234.5.6"),              # the reproduced quirk
]


@pytest.mark.parametrize("text,want", SENTENCE_END + STILL_WHOLE)
def test_a_number_may_end_a_sentence(text, want):
    assert numwords.normalise(text) == want


#: Past the scale names -- more than 18 significant digits -- a number is an
#: identifier far more often than an amount: a USPS tracking number is 20 to
#: 22 digits.  It was "large number", which hides every digit of it.  Tomi,
#: on the same rule in ssi263-speech (2026-11-24): "if there's an argument
#: for number processing past 20, tracking numbers would be it".  Digit by
#: digit, as a number written with leading zeros already is.
def _spelled(digits, lang="en"):
    names = numwords.ONES_ES if lang == "es" else numwords.ONES
    return " ".join(names[int(d)] for d in digits)


TRACKING = "9400111899223197428490"             # 22 digits, a USPS number
LONG = [
    ("track " + TRACKING, "track " + _spelled(TRACKING)),
    ("1" + "0" * 18, _spelled("1" + "0" * 18)),             # 19: the first
    ("-" + "1" * 19, "minus " + _spelled("1" * 19)),
    ("1" * 19 + ".50", _spelled("1" * 19) + " point five zero"),
    ("1,234,567,890,123,456,789", _spelled("1234567890123456789")),
    ("00000" + "9" * 19, _spelled("00000" + "9" * 19)),
]
#: ...and where nothing changes: 18 digits is still an amount in words, and
#: an ordinal that long is still "large number", never spelled with a "th".
NOT_LONG = [
    ("9" * 18, numwords.cardinal(10 ** 18 - 1)),
    ("the " + "9" * 19 + "th", "the large number"),
    ("100", "one hundred"),
]
LONG_ES = [
    ("gu\xeda " + TRACKING, "gu\xeda " + _spelled(TRACKING, "es")),
    ("el " + "9" * 19 + "th", "el n\xfamero grande"),
]


@pytest.mark.parametrize("text,want", LONG + NOT_LONG)
def test_a_number_past_the_scale_names_is_said_digit_by_digit(text, want):
    assert numwords.normalise(text) == want


@pytest.mark.parametrize("text,want", LONG_ES)
def test_a_number_past_the_scale_names_es(text, want):
    assert numwords.normalise(text, lang="es") == want


@pytest.mark.parametrize("text,want", LEADING_ZEROS + NOT_LEADING_ZEROS)
def test_leading_zeros_are_said(text, want):
    assert numwords.normalise(text) == want


@pytest.mark.parametrize("text,want", LEADING_ZEROS_ES)
def test_leading_zeros_are_said_es(text, want):
    assert numwords.normalise(text, lang="es") == want


def test_spell_out_is_the_engines_own_behaviour():
    assert numwords.normalise("30", spell_out=True) == "three zero"
    assert numwords.normalise("2024", spell_out=True) == "two zero two four"
    # ...but an ordinal still becomes a word, because "three r d" helps nobody.
    assert numwords.normalise("3rd", spell_out=True) == "third"


def test_a_version_string_is_left_alone():
    """`2.1` is a number; `v2.1.3` is an identifier and must not be mangled.

    The lookarounds in the pattern are what keep the dotted form out, and a
    regression here would be heard rather than seen.
    """
    assert numwords.normalise("v2.1.3") == "v2.1.3"
    assert numwords.normalise("192.168.0.1") == "192.168.0.1"


def test_word_boundaries():
    """A digit glued to letters is part of a token, not a number."""
    for t in ("mp3", "utf8", "x2go", "COM1"):
        assert numwords.normalise(t) == t


def test_read_year_is_never_automatic():
    """Because `1984 items` is not `nineteen eighty four items`."""
    assert numwords.normalise("1984") == \
        "one thousand nine hundred eighty four"
    assert numwords.read_year(1984) == "nineteen eighty four"
    assert numwords.read_year(2000) == "two thousand"
    assert numwords.read_year(1905) == "nineteen oh five"


def test_scale_names_end_at_quadrillion():
    """One more digit past 100 trillion is a quadrillion, as Eloquence says
    it; from 10^18 up it is "large number", because admitting the size says
    more than a stack of scale words nobody can verify by ear.
    """
    assert numwords.cardinal(10 ** 15) == "one quadrillion"
    assert numwords.cardinal(10 ** 18 - 1).startswith(
        "nine hundred ninety nine quadrillion")
    assert numwords.cardinal(10 ** 18) == "large number"
    # The ordinal collapses whole, never to "large numberth".
    assert numwords.ordinal(10 ** 18) == "large number"


def test_an_ordinal_behind_thousands_of_zeros_does_not_raise():
    """The same refusal by another door: the size is decided with the leading
    zeros taken off, and `int()` was then handed all of them.  Python 3.11
    and later raise past 4300 digits; the host has always said "first"."""
    assert numwords.normalise("0" * 4400 + "1st") == "first"
    assert numwords.normalise("0" * 4400 + "22nd", lang="es") == "veintidós"


def test_a_five_thousand_digit_run_does_not_raise():
    """Python refuses `int()` past 4300 digits, so the size decision is made
    on the string.  Before it was, a long enough digit run in any text NVDA
    read -- a log, a dump -- was a crashed utterance, not a number.
    """
    run = "9" * 5000
    # Digit by digit since the tracking-number rule; "large number" before.
    assert numwords.normalise(run).split().count("nine") == 5000
    assert numwords.normalise(run + "th") == "large number"
    # Spelling out is exempt on purpose: digit by digit never needed `int()`
    # and a user who asked for digits should get all of them.
    spelled = numwords.normalise(run, spell_out=True)
    assert spelled.split().count("nine") == 5000


# ---------------------------------------------------------------------------
# Spanish, because Carlos read "25" as "twenty five" in 1.2.0.
#
# The parser only knew English and the driver fed its output to the cami
# front end all the same: English number names forced through Spanish
# letter-to-sound.  Heard within the hour of release.  Each case below is a
# composition rule English does not have, so a rewrite that quietly
# anglicises the logic fails by name.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("n,want", [
    (0, "cero"),
    (16, "dieciséis"),              # fused, and accented -- plain MacRoman
    (21, "veintiuno"),
    (25, "veinticinco"),
    (30, "treinta"),
    (32, "treinta y dos"),          # tens join units with y
    (100, "cien"),                  # exactly one hundred is its own word
    (101, "ciento uno"),
    (121, "ciento veintiuno"),
    (500, "quinientos"),            # the irregular hundreds
    (700, "setecientos"),
    (900, "novecientos"),
    (999, "novecientos noventa y nueve"),
    (1000, "mil"),                  # never "uno mil"
    (1001, "mil uno"),
    (2016, "dos mil dieciséis"),
    (21000, "veintiún mil"),        # apocope before a scale word
    (31000, "treinta y un mil"),
    (100000, "cien mil"),
    (1000000, "un millón"),
    (2000000, "dos millones"),
    (21000000, "veintiún millones"),
    (10 ** 9, "mil millones"),      # the long scale: 10^9 has no name
    (2500000000, "dos mil quinientos millones"),
    (10 ** 12, "un billón"),        # and billón is 10^12, not 10^9
    (10 ** 15, "mil billones"),
    (10 ** 18, "número grande"),
    (-5, "menos cinco"),
])
def test_cardinal_es(n, want):
    assert numwords.cardinal(n, lang="es") == want


@pytest.mark.parametrize("text,want", [
    ("tienes 25 mensajes", "tienes veinticinco mensajes"),
    ("son -3.5 grados", "son menos tres punto cinco grados"),
    ("página 1,234", "página mil doscientos treinta y cuatro"),
    # An English ordinal suffix inside Spanish text: the bare cardinal,
    # because "tercero" would be a guess about gender and position.
    ("el 3rd intento", "el tres intento"),
])
def test_normalise_es(text, want):
    assert numwords.normalise(text, lang="es") == want


def test_spell_out_es_uses_spanish_digit_names():
    assert numwords.normalise("2024", spell_out=True, lang="es") == \
        "dos cero dos cuatro"


def test_english_is_untouched_by_the_spanish_tables():
    """The default answers exactly as it did before the lang parameter."""
    assert numwords.cardinal(25) == "twenty five"
    assert numwords.normalise("you owe 1,234.50") == \
        "you owe one thousand two hundred thirty four point five zero"
