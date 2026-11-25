import inspect

from postings_pipeline import generate, words


def test_list_sizes() -> None:
    assert len(words.COMPANIES) == 200
    assert len(words.TITLES) == 250


def test_lists_have_no_repeats() -> None:
    assert len(set(words.COMPANIES)) == len(words.COMPANIES)
    assert len(set(words.TITLES)) == len(words.TITLES)
    assert len(set(words.LOCATIONS)) == len(words.LOCATIONS)
    assert len(set(words.SKILLS)) == len(words.SKILLS)


def test_pair_product_covers_largest_eval_size() -> None:
    product = len(words.COMPANIES) * len(words.TITLES)
    assert product == 50000
    assert product >= max(generate.EVAL_SIZE, 500)


def test_change_words_are_in_neither_list() -> None:
    used = {w for name in words.COMPANIES + words.TITLES for w in name.split()}
    assert len(words.CHANGE_WORDS) >= 2
    for word in words.CHANGE_WORDS:
        assert word not in used


def test_fillers_have_a_different_twin() -> None:
    assert len(words.FILLERS) >= 8
    for plain, twin in words.FILLERS:
        assert plain != twin


def test_repeat_mode_is_off_by_default() -> None:
    for fn in (generate.generate, generate.write_dataset):
        default = inspect.signature(fn).parameters["repeat"].default
        assert default is False
