"""Tests for #72: AST and execution feature extraction.

Submitted code is never executed here, only parsed, consistent with #7.
"""

import pytest

from debugger.explainability.features import FEATURE_NAMES, extract_features


def features(code, **kwargs):
    kwargs.setdefault("error_type", "IndexError")
    return extract_features(code, **kwargs)


def test_feature_keys_are_stable_and_complete():
    """Order matters: SHAP and DiCE both index features by position."""
    result = features("x = 1")
    assert tuple(result.keys()) == FEATURE_NAMES


def test_counts_loops_and_nesting_depth():
    result = features(
        "for i in range(3):\n"
        "    for j in range(3):\n"
        "        print(i, j)\n"
        "while True:\n"
        "    break"
    )
    assert result["num_loops"] == 3
    assert result["max_loop_depth"] == 2


def test_no_loops_reports_zero_depth():
    result = features("x = 1\nprint(x)")
    assert result["num_loops"] == 0
    assert result["max_loop_depth"] == 0


def test_counts_conditionals_including_elif():
    result = features(
        "x = 5\n"
        "if x > 10:\n"
        "    print(1)\n"
        "elif x > 2:\n"
        "    print(2)\n"
        "else:\n"
        "    print(3)"
    )
    assert result["num_conditionals"] == 2


def test_counts_function_definitions():
    result = features("def a():\n    pass\ndef b():\n    pass")
    assert result["num_function_defs"] == 2


def test_detects_subscripting():
    assert features("nums = [1]\nprint(nums[0])")["has_subscript"] is True
    assert features("x = 1\nprint(x)")["has_subscript"] is False


def test_detects_division_including_floor_and_modulo():
    assert features("print(1 / 2)")["has_division"] is True
    assert features("print(7 // 2)")["has_division"] is True
    assert features("print(7 % 2)")["has_division"] is True
    assert features("print(1 + 2)")["has_division"] is False


def test_detects_mutation_while_iterating_the_same_list():
    result = features("nums = [1, 2]\nfor n in nums:\n    nums.remove(n)")
    assert result["mutates_during_iteration"] is True


def test_detects_mutation_under_range_len_of_the_same_list():
    """The commonest shape of this bug, and the one that makes an IndexError
    ambiguous between off-by-one and mutation."""
    result = features("nums = [1, 2]\nfor i in range(len(nums)):\n    nums.pop()")
    assert result["mutates_during_iteration"] is True


def test_detects_deletion_from_a_dict_while_iterating_it():
    result = features('d = {"a": 1}\nfor k in d:\n    del d[k]')
    assert result["mutates_during_iteration"] is True


def test_detects_mutation_under_enumerate():
    """enumerate() walks the original list, so mutating it is the same bug."""
    result = features("nums = [1, 2]\nfor i, n in enumerate(nums):\n    nums.pop(i)")
    assert result["mutates_during_iteration"] is True


def test_detects_mutation_under_reversed():
    result = features("nums = [1, 2]\nfor n in reversed(nums):\n    nums.remove(n)")
    assert result["mutates_during_iteration"] is True


def test_iterating_over_a_copy_is_not_flagged():
    """list() and sorted() build a new list, which is the correct way to
    mutate while looping. Flagging these would punish working code."""
    copied = features("nums = [1, 2]\nfor n in list(nums):\n    nums.remove(n)")
    assert copied["mutates_during_iteration"] is False

    ordered = features("nums = [2, 1]\nfor n in sorted(nums):\n    nums.remove(n)")
    assert ordered["mutates_during_iteration"] is False


def test_mutating_a_different_collection_is_not_flagged():
    result = features("src = [1, 2]\ndest = []\nfor n in src:\n    dest.append(n)")
    assert result["mutates_during_iteration"] is False


def test_reading_without_mutating_is_not_flagged():
    result = features("nums = [1, 2]\nfor n in nums:\n    print(n)")
    assert result["mutates_during_iteration"] is False


def test_reports_total_lines_and_failing_line_ratio():
    result = features("a = 1\nb = 2\nc = 3\nd = 4", line_number=2)
    assert result["total_lines"] == 4
    assert result["line_number_ratio"] == pytest.approx(0.5)


def test_missing_line_number_gives_a_zero_ratio():
    assert features("a = 1", line_number=None)["line_number_ratio"] == 0.0


def test_passes_through_error_type_and_timed_out():
    result = features("x = 1", error_type="TimeoutError", timed_out=True)
    assert result["error_type"] == "TimeoutError"
    assert result["timed_out"] is True


def test_unparseable_code_yields_a_valid_vector_instead_of_raising():
    result = features("if x > 5\n    print(x)")
    assert tuple(result.keys()) == FEATURE_NAMES
    assert result["parse_failed"] is True
    assert result["num_loops"] == 0


def test_parseable_code_is_not_marked_as_failed():
    assert features("x = 1")["parse_failed"] is False


def test_submitted_code_is_never_executed():
    """If extraction executed the snippet this would raise ZeroDivisionError."""
    result = features("print(1 / 0)")
    assert result["has_division"] is True
