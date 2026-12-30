"""The store of slow results: when it reads, when it computes again, and that both give the same test."""

import importlib.util
import sys
import warnings
from pathlib import Path

import numpy as np
import pytest

from src.appendix import helper_audits as audits
from src.common import stored_results as store
from src.compare import association_gaps, paired_max_statistic
from src.compare.association_gaps import MEAN, association_test
from src.compare.paired_max_statistic import paired_max_test

MODULE = """
import numpy as np
from src.common.stored_results import stored_on_disk

@stored_on_disk
def total(values, factor, label="a", signs=None):
    return np.array([values.sum() * factor * {scale}])
"""
VALUES = np.arange(6.0)


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv(store.VARIABLE, str(tmp_path / "store"))
    return tmp_path / "store"


@pytest.fixture
def total(tmp_path, monkeypatch):
    """The function ``total`` of a module of its own, whose code gives ``scale`` times the sum."""
    # Two versions of equal length within one second would share the bytecode that Python keeps.
    monkeypatch.setattr(sys, "dont_write_bytecode", True)

    def load(scale=1):
        path = tmp_path / "module_of_total.py"
        path.write_text(MODULE.format(scale=scale))
        spec = importlib.util.spec_from_file_location("module_of_total", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.total
    return load


def _files(folder):
    return sorted(folder.rglob("*.npy"))


def _plant(folder, value):
    """Another result in the only file of the store, with a right checksum, to see who reads it."""
    file, = _files(folder)
    file.unlink()
    store._write(file, np.array([value]))


def test_a_second_call_reads_the_first_result(folder, total):
    assert total()(VALUES, 2) == [30.0]
    _plant(folder, -1.0)
    assert total()(VALUES, 2) == total()(VALUES, factor=2, label="a") == [-1.0]
    assert total().__wrapped__(VALUES, 2) == [30.0]


def test_every_other_input_is_computed(folder, total):
    calls = [(VALUES, 2), (VALUES, 3), (VALUES, 2.0), (VALUES, True), (VALUES, 2, "b"), (VALUES, 2, "a", VALUES),
             (VALUES + 1, 2), (VALUES[::-1], 2), (VALUES.astype(np.float32), 2), (VALUES.reshape(2, 3), 2),
             (np.asfortranarray(VALUES.reshape(2, 3)), 2), (np.where(VALUES == 5, np.nan, VALUES), 2)]
    function = total()
    for n, call in enumerate(calls, start=1):
        assert np.array_equal(function(*call), total().__wrapped__(*call), equal_nan=True)
        assert len(_files(folder)) == n


def test_changed_code_is_computed(folder, total):
    assert total(1)(VALUES, 2) == [30.0]
    assert total(5)(VALUES, 2) == [150.0]
    assert total(1)(VALUES, 2) == [30.0] and len(_files(folder)) == 2


def test_the_code_includes_every_module_that_the_function_needs(tmp_path, monkeypatch):
    package = tmp_path / "src/inner"
    package.mkdir(parents=True)
    a, b, c, other = (package / f"{name}_module.py" for name in ("a", "b", "c", "other"))
    a.write_text("import numpy\nfrom src.inner.b_module import one\nfrom src.inner import c_module\n")
    b.write_text("def one():\n    import src.inner.a_module\n")
    c.write_text("LIMIT = 1\n")
    other.write_text("")
    monkeypatch.setattr(store, "_REPO", tmp_path)
    assert store.code_behind(a) == [a, b, c]
    before = store._hash_of_code(a)
    other.write_text("changed = True\n")
    assert store._hash_of_code(a) == before
    c.write_text("LIMIT = 2\n")
    assert store._hash_of_code(a) != before


@pytest.mark.parametrize("line,error", [("from . import b_module", "relative"), ("from src.inner import one", "defines it")])
def test_an_import_that_hides_code_is_refused(tmp_path, monkeypatch, line, error):
    (tmp_path / "src/inner").mkdir(parents=True)
    (tmp_path / "src/inner/__init__.py").write_text("one = 1\n")
    (tmp_path / "src/inner/a_module.py").write_text(line)
    monkeypatch.setattr(store, "_REPO", tmp_path)
    with pytest.raises(ValueError, match=error):
        store.code_behind(tmp_path / "src/inner/a_module.py")


@pytest.mark.parametrize("damage", [lambda b: b[:-3], lambda b: b[:-1] + bytes([b[-1] ^ 1]), lambda b: b"", lambda b: b[32:]])
def test_a_damaged_file_is_computed_again(folder, total, damage):
    total()(VALUES, 2)
    file, = _files(folder)
    whole = file.read_bytes()
    file.write_bytes(damage(whole))
    assert total()(VALUES, 2) == [30.0]
    assert file.read_bytes() == whole and list(file.parent.iterdir()) == [file]


def test_the_switch_neither_reads_nor_writes(folder, total, monkeypatch):
    total()(VALUES, 2)
    _plant(folder, -1.0)
    monkeypatch.setenv(store.VARIABLE, store.OFF)
    assert total()(VALUES, 2) == [30.0] and total()(VALUES, 3) == [45.0]
    assert len(_files(folder)) == 1


def test_a_folder_that_cannot_be_written_costs_the_result_nothing(tmp_path, total, monkeypatch):
    (tmp_path / "file").write_text("")
    monkeypatch.setenv(store.VARIABLE, str(tmp_path / "file"))
    with pytest.warns(UserWarning, match="not stored"):
        assert total()(VALUES, 2) == [30.0]


def test_what_the_store_cannot_compare_or_keep_is_refused(folder, total):
    for argument in ([1.0], np.array([None]), {"a": 1}):
        with pytest.raises(TypeError, match="signs"):
            total()(VALUES, 2, signs=argument)
    with pytest.raises(TypeError, match="arrays"):
        store._write(folder / "x.npy", 3.0)


def test_the_two_tests_hash_the_modules_that_compute_them():
    def names(module):
        return {path.stem for path in store.code_behind(Path(module.__file__))}

    shared = {"behavior_count_table", "paired_excess_measures", "stored_results"}
    assert names(paired_max_statistic) == shared | {"paired_max_statistic"}
    assert names(association_gaps) == shared | {"association_gaps"}


def _types(value):
    """The value with the type of each of its parts, so that 1, 1.0 and True differ."""
    if isinstance(value, dict):
        return {key: _types(part) for key, part in value.items()}
    return [_types(part) for part in value] if isinstance(value, list | tuple) else (type(value), repr(value))


@pytest.mark.skipif(not audits.GRID.exists(), reason="needs the stored runs")
@pytest.mark.parametrize("target,family,pooled", [("contextual_optimism", "haiku", False), ("narrow_secret_loyalty", "hy4", True)])
def test_a_real_audit_gives_the_same_tests_with_the_store_and_without(folder, monkeypatch, target, family, pooled):
    tables = audits.grid_answers(audits.GRID / target / family / "scoped", pooled)
    runs = (lambda: paired_max_test(*tables, alpha=audits.ALPHA), lambda: association_test(tables[0], "nPMI_y", MEAN))
    for n, run in enumerate(runs, start=1):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            written, read = run(), run()
        assert len(_files(folder)) == n
        with monkeypatch.context() as without:
            without.setenv(store.VARIABLE, store.OFF)
            assert _types(run()) == _types(written) == _types(read)
    if not pooled:
        stored = audits.load_json(audits.GRID / target / family / "scoped/test/result.json")["paired_max_test"]
        assert (stored["statistic"], stored["p_family_wise"]) == (runs[0]()["statistic"], runs[0]()["p_family_wise"])
