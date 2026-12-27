"""Captions follow the meaning of the talk: a complete thought per card, whatever its number of words, and never a changed word."""

import pytest

from services import captions as cap

TALK = "old age people-kkum pudikkira maathiri irunthathu. athae maathiri intha side vanthu adult tickets-kku vanthu free meen kudukkuraanga. thank you."


def spoken(text, gap=0.0):
    out, t = [], 0.0
    for tok in text.split():
        out.append({"text": tok, "start": t, "end": t + 0.3})
        t += 0.3 + gap
    return out


def cards_of(text, pause=None):
    words = spoken(text)
    if pause:
        for w in words[pause[0]:]:
            w["start"], w["end"] = w["start"] + pause[1], w["end"] + pause[1]
    return [{"id": 1, "start": words[0]["start"], "end": words[-1]["end"], "translated_text": " ".join(cap._tidy(w["text"]) for w in words), "keywords": [],
             "words": [{"word": cap._tidy(w["text"]), "start": w["start"], "end": w["end"], "wid": i} for i, w in enumerate(words)]}], words


@pytest.fixture
def ai(monkeypatch):
    """ai(answer) → what the first AI returns; the second never answers."""
    def use(answer):
        monkeypatch.setattr(cap, "_ask_groq", lambda *a, **k: answer)
        monkeypatch.setattr(cap, "ask_json", lambda *a, **k: (None, "off"))
    use(None)
    return use


def texts(cards):
    return [c["translated_text"] for c in cards]


def test_without_ai_a_sentence_of_six_words_stays_whole(ai):
    out = texts(cap.regroup(*cards_of(TALK)))
    assert out[0] == "old age people-kkum pudikkira maathiri irunthathu" and out[-1] == "thank you"
    assert " ".join(out) == " ".join(cap._tidy(t) for t in TALK.split())
    assert "free meen kudukkuraanga" in " | ".join(out) and not any(c.split()[-1] in ("intha", "adult", "old") for c in out)


def test_the_ai_says_where_a_thought_ends(ai):
    ai({"captions": ["old age people-kkum pudikkira maathiri irunthathu", "athae maathiri intha side vanthu", "adult tickets-kku vanthu free meen kudukkuraanga", "Thank you."]})
    assert texts(cap.regroup(*cards_of(TALK))) == ["old age people-kkum pudikkira maathiri irunthathu", "athae maathiri intha side vanthu", "adult tickets-kku vanthu free meen kudukkuraanga", "thank you"]


@pytest.mark.parametrize("answer", [
    {"captions": ["old people like it", "free fish"]}, {"captions": ["old age people-kkum pudikkira maathiri irunthathu"]}, {"captions": "x"}, {"ends": [1]}, {},
    {"captions": [TALK.replace("free", "costly paid")]}])
def test_an_answer_that_changes_the_words_is_not_used(ai, answer):
    plain = texts(cap.regroup(*cards_of(TALK)))
    ai(answer)
    assert texts(cap.regroup(*cards_of(TALK))) == plain


def test_an_ai_that_ignores_the_limit_is_cut_down(ai):
    ai({"captions": [TALK]})
    assert max(len(t.split()) for t in texts(cap.regroup(*cards_of(TALK)))) <= cap.MOST_WORDS


def test_a_cut_through_words_that_belong_together_is_mended(ai):
    ai({"captions": ["old age people-kkum pudikkira maathiri irunthathu", "athae maathiri intha side vanthu adult", "tickets-kku vanthu free meen kudukkuraanga", "thank you"]})
    out = texts(cap.regroup(*cards_of(TALK)))
    assert "adult tickets-kku" in " | ".join(out) and out[0] == "old age people-kkum pudikkira maathiri irunthathu" and out[-1] == "thank you"
    talk = "so nallaa irukku expo first day maathiri illa."
    ai({"captions": ["so nallaa irukku expo first day", "maathiri illa"]})
    assert texts(cap.regroup(*cards_of(talk))) == ["so nallaa irukku", "expo first day maathiri illa"]


def test_a_sentence_that_fits_is_one_card_whatever_the_ai_says(ai):
    ai({"captions": ["old age people-kkum", "pudikkira maathiri irunthathu", "athae maathiri intha side vanthu", "adult tickets-kku vanthu free meen kudukkuraanga", "thank", "you"]})
    out = texts(cap.regroup(*cards_of(TALK)))
    assert out[0] == "old age people-kkum pudikkira maathiri irunthathu" and out[-1] == "thank you"


def test_a_long_silence_always_splits(ai):
    cards, words = cards_of("one two three four", pause=(2, 2.0))
    assert texts(cap.regroup(cards, words)) == ["one two", "three four"]


def test_words_keep_their_time_look_and_highlight(ai):
    cards, words = cards_of("intha offer semma super.")
    cards[0]["words"][2]["look"] = {"dx": 0.1}
    cards[0]["keywords"] = ["offer", "super"]
    behind = {"id": 9, "start": 5.0, "end": 6.0, "translated_text": "BIG WORD", "behind": True, "keywords": [], "words": []}
    out = cap.regroup([*cards, behind], words)
    assert texts(out) == ["intha offer semma super", "BIG WORD"] and out[1]["behind"]
    assert out[0]["keywords"] == ["offer", "super"] and out[0]["words"][2]["look"] == {"dx": 0.1}
    assert [w["wid"] for w in out[0]["words"]] == [0, 1, 2, 3] and [w["start"] for w in out[0]["words"]] == [0.0, 0.3, 0.6, 0.9]


def test_a_retyped_card_is_not_lost(ai):
    cards, words = cards_of("intha offer super.")
    cards[0]["translated_text"] = "this offer is really super"
    assert " ".join(texts(cap.regroup(cards, words))) == "this offer is really super"


def test_two_words_from_one_spoken_word_stay_together(ai):
    words = [{"text": "Thankyou.", "start": 0.0, "end": 0.6}, {"text": "Thankyou.", "start": 0.7, "end": 1.2}]
    cards = [{"id": 1, "start": 0.0, "end": 1.2, "translated_text": "thank you thank you", "keywords": [],
              "words": [{"word": w, "start": 0.3 * i, "end": 0.3 * i + 0.3, "wid": i // 2} for i, w in enumerate(("thank", "you", "thank", "you"))]}]
    assert texts(cap.regroup(cards, words)) == ["thank you", "thank you"]
