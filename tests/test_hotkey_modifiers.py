"""0.20.16: a shortcut fires only with exactly its own modifiers (F1 and Alt+F1 are two shortcuts)."""
import pytest

pytest.importorskip("keyboard")
from voice_typer.hotkey import other_modifier_held  # noqa: E402


def held(*keys):
    return lambda k: k in keys


def test_plain_key_refuses_extra_alt():
    assert other_modifier_held([], "f1", held("left alt"))
    assert other_modifier_held([], "f1", held("right ctrl"))
    assert not other_modifier_held([], "f1", held())


def test_combo_accepts_its_own_modifiers_on_either_side():
    assert not other_modifier_held(["alt"], "f1", held("left alt"))
    assert not other_modifier_held(["alt"], "f1", held("right alt"))
    assert not other_modifier_held(["ctrl", "alt"], "space", held("left ctrl", "left alt"))


def test_combo_refuses_one_more_modifier():
    assert other_modifier_held(["ctrl"], "f2", held("left ctrl", "left shift"))
    assert other_modifier_held(["alt"], "f1", held("left alt", "right windows"))


def test_modifier_trigger_and_alt_gr():
    assert not other_modifier_held([], "right ctrl", held("right ctrl"))
    assert not other_modifier_held(["alt gr"], "x", held("left ctrl", "right alt"))
