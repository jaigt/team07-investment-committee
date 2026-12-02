import importlib, pathlib, sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
pb = importlib.import_module("evaluation.pattern_benchmark")


def wave(points, n=pb.LENGTH):
    """A 200-bar sequence that moves in straight lines between the given values (like the benchmark's shapes)."""
    xs = np.linspace(0, n - 1, len(points))
    return np.interp(np.arange(n), xs, points)


DOUBLE_TOP = wave([2, 10, 5, 10, 3])
HEAD_SHOULDERS = wave([2, 8, 4, 12, 4, 8, 1])


def csv_with(tmp_path, rows):
    cols = {f"Y{i + 1}": [r[0][i] for r in rows] for i in range(pb.LENGTH)}
    cols["Class"] = [r[1] for r in rows]
    path = tmp_path / "FinChaPS-1D.csv"
    pd.DataFrame(cols).to_csv(path, index=False)
    return path


def test_sequences_are_rescaled_to_prices_and_flat_ones_are_skipped():
    p = pb.to_prices(np.linspace(-3, 20, 200))
    assert p["Close"].min() == pytest.approx(100) and p["Close"].max() == pytest.approx(200)
    assert pb.to_prices(np.ones(200)) is None


def test_the_detector_finds_a_clean_double_top_and_head_and_shoulders():
    found = {f["pattern"] for f in pb.detect(pb.to_prices(DOUBLE_TOP))}
    assert "double_top" in found
    assert "head_and_shoulders" in {f["pattern"] for f in pb.detect(pb.to_prices(HEAD_SHOULDERS))}


def test_the_single_call_is_the_widest_pattern_found():
    found = [{"pattern": "double_bottom", "span": 40, "status": "confirmed"},
             {"pattern": "head_and_shoulders", "span": 120, "status": "confirmed"}]
    assert pb.single_call(found) == "head_and_shoulders"
    assert pb.single_call([]) is None


def test_every_class_is_mapped_and_four_have_no_detector_pattern():
    assert set(pb.CLASSES) == {"Double", "Inverse Double", "Head And Shoulder", "Inverse Head And Shoulder",
                               "Single", "Inverse Single", "Triple", "Inverse Triple", "Other"}
    assert [c for c, n in pb.CLASSES.items() if n is None and c != "Other"] == list(pb.UNSUPPORTED)


def test_summary_confusion_and_precision():
    r = pd.DataFrame([
        {"true_class": "Double", "expected": "double_top", "found": ["double_top"], "call": "double_top"},
        {"true_class": "Double", "expected": "double_top", "found": [], "call": None},
        {"true_class": "Head And Shoulder", "expected": "head_and_shoulders",
         "found": ["double_bottom", "head_and_shoulders"], "call": "double_bottom"},
        {"true_class": "Other", "expected": None, "found": ["double_top"], "call": "double_top"},
        {"true_class": "Other", "expected": None, "found": [], "call": None}])
    s = pb.summarize(r).set_index("class")
    assert s.loc["Double", "recognised"] == 0.5 and s.loc["Double", "single_call_correct"] == 0.5
    assert s.loc["Head And Shoulder", "recognised"] == 1.0 and s.loc["Head And Shoulder", "single_call_correct"] == 0.0
    assert s.loc["Other", "any_pattern_found"] == 0.5
    assert pb.confusion(r).loc["Head And Shoulder", "double_bottom"] == 1
    assert pb.call_precision(r)["double_top"] == (1, 2)           # named twice, right once


def test_cli_samples_each_class_equally_and_writes_the_report(tmp_path):
    rows = [(DOUBLE_TOP + i * 0.001, "Double") for i in range(3)] + [(HEAD_SHOULDERS + i * 0.001, "Head And Shoulder")
                                                                       for i in range(3)]
    for cls in pb.CLASSES:
        if cls not in ("Double", "Head And Shoulder"):
            rows += [(wave([1, 5, 2]) + i * 0.001, cls) for i in range(3)]
    path = csv_with(tmp_path, rows)
    pb.main(["--csv", str(path), "--per-class", "3", "--also-high", "130", "--out", str(tmp_path / "out")])
    md = (tmp_path / "out" / "pattern_benchmark.md").read_text()
    assert "27 charts, 3 drawn at random" in md and "machine-generated" in md and "| Double | double_top | 3 |" in md
    assert "Does the price scaling change the answer?" in md and "100 to 130" in md
