from scripts.benchmark import median_seconds, summarize


def trials(mode):
    return [dict(workflow="intake", mode=mode, sample_size=3, fixture="seed4217",
                 environment="local", hands_on_seconds=s if mode == "manual" else 0,
                 elapsed_seconds=s + 2) for s in (12, 9, 10)]


def test_comparability():
    assert median_seconds([12, 9, 10]) == 10
    auto = trials("automated")
    assert summarize(auto)["savings"] is None
    assert not summarize(auto + trials("manual")[:2])["comparable"]
    for key, value in [("sample_size", 4), ("environment", "other"), ("fixture", "other"),
                       ("workflow", "other"), ("hands_on_seconds", None)]:
        manual = trials("manual")
        manual[0][key] = value
        result = summarize(auto + manual)
        assert not result["comparable"] and result["savings"] is None


def test_differences_use_separate_clocks():
    result = summarize(trials("manual") + trials("automated"))
    assert result["comparable"]
    assert result["savings"] == {"hands_on_seconds": 10, "elapsed_seconds": 0}
    assert result["automated"] == {"hands_on_seconds": 0, "elapsed_seconds": 12}
