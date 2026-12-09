from PIL import Image, ImageStat

from itposts.cards import (
    ELLIPSIS,
    FEED_SIZE,
    STORY_SIZE,
    Brand,
    add_story_text,
    fit,
    font,
    layout_story_text,
    procedural_background,
    quote_seed,
    render_quote,
    story_text_layer,
    wrap,
)

QUOTE = "Discipline is choosing what you want most over what you want now."
BRAND = Brand("AH", "Ahmad Hussain", "Follow for daily motivation")


def luminance(img, box):
    return ImageStat.Stat(img.convert("L").crop(box)).mean[0]


# ------------------------------------------------------------------ fitting

def test_wrap_respects_width_and_splits_long_words():
    f = font("bold", 40)
    lines = wrap("short words then https://example.com/a/very/long/link/that/never/ends/at/all " * 2, f, 300)
    assert all(f.getlength(ln) <= 300 for ln in lines)
    assert wrap("one\n\ntwo", f, 300) == ["one", "", "two"]


def test_fit_shrinks_then_cuts_with_an_ellipsis():
    short = fit("Hello", "bold", 800, 200, 100, 40)
    assert short.size == 100 and short.lines == ["Hello"]
    long = fit("word " * 500, "bold", 800, 400, 100, 40)
    assert long.size == 40 and long.height <= 400 and long.lines[-1].endswith(ELLIPSIS)
    capped = fit("word " * 40, "regular", 800, 2000, 40, 30, max_lines=2)
    assert len(capped.lines) == 2 and capped.lines[-1].endswith(ELLIPSIS)


# ------------------------------------------------------------------ quote cards

def test_quote_card_sizes():
    assert render_quote(QUOTE, brand=BRAND).size == FEED_SIZE == (1080, 1350)
    assert render_quote(QUOTE, story=True, brand=BRAND).size == STORY_SIZE == (1080, 1920)


def test_same_quote_same_background_in_feed_and_story():
    messy = "  Discipline is choosing what you want most\nover what you want now. "
    assert quote_seed(QUOTE) == quote_seed(messy)
    assert quote_seed(QUOTE) != quote_seed("Something else")
    a = render_quote(QUOTE).resize((40, 50))
    b = render_quote(QUOTE).resize((40, 50))
    assert a.tobytes() == b.tobytes()  # deterministic


def test_quote_text_is_drawn_white_on_dark():
    img = render_quote(QUOTE)
    top_text = img.crop((190, 310, 900, 620)).convert("L")
    assert top_text.getextrema()[1] > 240          # white letters
    assert luminance(img, (0, 0, 1080, 1350)) < 90  # dark card overall


def test_very_long_quote_still_fits():
    img = render_quote("This quote keeps going " * 60, story=True, brand=BRAND)
    assert img.size == STORY_SIZE


def test_photo_backgrounds_are_used(tmp_path):
    bright = tmp_path / "sky.jpg"
    Image.new("RGB", (800, 600), (120, 190, 250)).save(bright)
    img = render_quote(QUOTE, backgrounds=[bright])
    assert luminance(img, (0, 1150, 1080, 1350)) > 120   # the blue photo shows at the bottom


def test_procedural_backgrounds_differ_by_seed():
    a = procedural_background(1, 400).resize((16, 4)).tobytes()
    b = procedural_background(2, 400).resize((16, 4)).tobytes()
    assert a != b


def test_empty_quote_is_refused():
    import pytest

    with pytest.raises(ValueError):
        render_quote("   ")


# ------------------------------------------------------------------ Story text

def test_no_text_no_layer():
    assert layout_story_text(STORY_SIZE, "", "  ") is None
    assert story_text_layer(STORY_SIZE, "", "") is None
    plain = Image.new("RGB", STORY_SIZE, "red")
    assert add_story_text(plain, "", "").tobytes() == plain.tobytes()


def test_story_text_stays_in_the_safe_area():
    lay = layout_story_text(STORY_SIZE, "Title " * 30, "Description words " * 200)
    assert lay.top >= 1920 * 0.14 and lay.bottom <= 1920 * (1 - 0.18)
    assert len(lay.title.lines) <= 3 and len(lay.description.lines) <= 7
    assert lay.title.lines[-1].endswith(ELLIPSIS) and lay.description.lines[-1].endswith(ELLIPSIS)
    f = lay.description.fnt
    assert all(f.getlength(ln) <= 1080 - 160 for ln in lay.description.lines)


def test_story_text_is_readable_on_a_white_photo():
    out = add_story_text(Image.new("RGB", STORY_SIZE, "white"), "New arrivals", "Open every day from 9 to 9.")
    lay = layout_story_text(STORY_SIZE, "New arrivals", "Open every day from 9 to 9.")
    behind = (700, lay.top, 1000, lay.bottom)            # right of the short text: only the fade
    assert luminance(out, behind) < 120                    # darkened enough for white text
    assert luminance(out, (0, 0, 1080, 200)) > 250        # top of the photo untouched
    assert out.crop((80, lay.top, 600, lay.bottom)).convert("L").getextrema()[1] > 240


def test_story_text_on_a_dark_photo_is_white():
    out = add_story_text(Image.new("RGB", STORY_SIZE, (10, 10, 10)), "Hello", "")
    lay = layout_story_text(STORY_SIZE, "Hello", "")
    assert out.crop((80, lay.top, 500, lay.bottom)).convert("L").getextrema()[1] > 240


def test_story_text_scales_with_the_picture():
    small = layout_story_text((540, 960), "Title", "Text")
    big = layout_story_text(STORY_SIZE, "Title", "Text")
    assert small.title.size * 2 == big.title.size
