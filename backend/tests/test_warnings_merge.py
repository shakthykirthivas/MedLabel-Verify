import eval as ev
import llama_parse_engine as lp


def test_symbols_are_added_once():
    syms = lp.detect_symbols("[SYMBOL: Do not re-use]\n[SYMBOL: Keep dry]\n[SYMBOL: Sterile EO]")
    out = lp.merge_warnings("Single Use; do not resterilize", syms)
    items = out.split("; ")
    assert len(items) == len(set(i.lower() for i in items))
    assert "Do not re-use (single use)" in items and "Keep dry" in items and "Do not resterilize" in items
    assert "Single Use" not in items


def test_non_symbol_warning_is_kept():
    out = lp.merge_warnings("Not to be sold loose.", [])
    assert out == "Not to be sold loose"


def test_empty_inputs():
    assert lp.merge_warnings(None, []) == ""


def test_list_scoring_is_by_item_coverage():
    truth = "Rx Only; Do not reuse; Do not resterilize; Keep dry"
    assert ev.judge("Warnings", truth, "Do not re-use (single use); Do not resterilize; Sterile") == "TP"
    assert ev.judge("Warnings", truth, "Sterile") == "WRONG"
    assert ev.judge("Storage Conditions", "Temperature: 10°C to 30°C; Humidity: 5% to 95%", "10°C to 30°C") == "TP"