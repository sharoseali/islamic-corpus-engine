"""The grounding filter is what keeps the model honest; test it without a
database or a model."""

from app.services.ask import GroundingFilter, detect_language, quote_key


def feed_all(f: GroundingFilter, text: str, chunk: int = 7):
    out = []
    for i in range(0, len(text), chunk):
        out.extend(f.feed(text[i : i + chunk]))
    out.extend(f.finish())
    return out


def test_header_selects_allowed_passages_and_drops_uncited():
    f = GroundingFilter({1, 2, 3})
    out = feed_all(f, "RELEVANT: 1, 3\nFirst point rests on a passage [1]. Second has no citation. Third cites a passage we did not give [7]. Fourth cites an unselected one [2]. Fifth is fine [3][1].")
    assert [s.text for s in out] == ["First point rests on a passage [1].", "Fifth is fine [3][1]."]
    assert out[1].cites == [3, 1]
    assert f.dropped == 3
    assert f.cited == {1, 3}


def test_relevant_none_yields_nothing():
    f = GroundingFilter({1, 2})
    out = feed_all(f, "RELEVANT: none\nThe passages do not answer this [1].")
    assert out == []
    assert f.none


def test_missing_header_allows_every_given_passage():
    f = GroundingFilter({1, 2})
    out = feed_all(f, "Patience is commanded with prayer [2]. Help comes with it [1].")
    assert len(out) == 2 and f.allowed == {1, 2}


def test_urdu_sentence_terminators_and_marker_before_full_stop():
    f = GroundingFilter({1})
    out = feed_all(f, "RELEVANT: 1\nغم کے وقت یہ دعا سکھائی گئی [1]۔ دوسری بات بھی اسی حدیث سے ہے۔ [1] تیسری۔")
    assert [s.text for s in out] == ["غم کے وقت یہ دعا سکھائی گئی [1]۔", "دوسری بات بھی اسی حدیث سے ہے۔ [1]"]
    assert f.dropped == 1


def test_quotes_must_occur_in_cited_passage():
    sources = {1: quote_key("اللَّهُمَّ إِنِّي عَبْدُكَ ابْنُ عَبْدِكَ ابْنُ أَمَتِكَ"), 2: quote_key("fever is from the heat of hell so cool it with water")}
    f = GroundingFilter({1, 2}, sources)
    out = feed_all(f, 'RELEVANT: 1, 2\nThe dua begins «اللهم إني عبدك ابن عبدك» [1]. It also says "cool it with water" [2]. He said "drink honey and pray" [2]. Fever should be cooled [2].')
    assert [s.cites for s in out] == [[1], [2], [2]]
    assert f.unverified_quotes == 1 and f.dropped == 1


def test_detect_language():
    assert detect_language("غم کے وقت کیا پڑھیں", "en") == "ur"
    assert detect_language("ما الدعاء عند الكرب", "en") == "ar"
    assert detect_language("ما الدعاء عند الكرب", "ur") == "ur"
    assert detect_language("what to say", "tr") == "tr"
    assert detect_language("what to say", "ar") == "en"


def test_unbalanced_quotation_is_dropped():
    f = GroundingFilter({1}, {1: quote_key("some passage text here")})
    out = feed_all(f, 'RELEVANT: 1\nThe dua ends with ذهاب همي" [1]. A plain sentence [1].')
    assert [s.text for s in out] == ["A plain sentence [1]."]
    assert f.dropped == 1
