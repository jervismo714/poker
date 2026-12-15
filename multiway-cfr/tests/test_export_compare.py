"""The paired export comparison (export_compare): rows per variant, pairing, report."""

from dataclasses import replace

import pytest

from multiway_cfr import exploit
from multiway_cfr import export_compare as ec
from multiway_cfr.blackrain import BlackRainTag
from multiway_cfr.game import DEFAULT_CONFIG

CFG3 = DEFAULT_CONFIG
CFG6 = replace(DEFAULT_CONFIG, players=6)
UNIT = """[Service]
ExecStart=/usr/bin/python3 -m multiway_cfr.exploit --players 6 --base tag \\
    --min-visits 2 --row-margin 0.2 --prefer-tag-preflop 2 --tag-preflop-slack 1 --luck-samples 0 --coarse-spots
"""


def _workdir(tmp_path):
    tag = BlackRainTag(seed=200).choose
    me = exploit.Exploiter(CFG6, tag, tag, seat=0, rules_share=0.0, seed=3, tag=tag, tag_share=1.0)
    me.preference = exploit.Preference(tag_degree=2.0, tag_slack=1.0)
    me.train(400)
    me.save(exploit.checkpoint_path(tmp_path, 0))
    return tmp_path


def test_unit_options_read_flags_and_values_across_lines():
    opts = ec.unit_options(UNIT)
    assert opts["base"] == "tag" and opts["min_visits"] == "2" and opts["coarse_spots"] is True
    pref = ec.preference_from(opts)
    assert pref.tag_degree == 2.0 and pref.tag_slack == 1.0 and pref.slack == 0.0


def test_variant_rows_match_the_vm_export_and_split_by_street(tmp_path):
    workdir = _workdir(tmp_path)
    opts = ec.unit_options(UNIT)
    rows = ec.variant_rows(workdir, CFG6, {}, opts, list(ec.VARIANTS))
    merged, _, replaced = exploit.snapshot({}, CFG6, workdir, 2, ec.preference_from(opts), 0.2)
    assert rows["C"] == merged and len(rows["C"]) == replaced > 0
    assert rows["A"] == {} and rows["A0"] == {} and "B" not in rows  # no field.pkl in this workdir
    assert set(rows["F"]) | set(rows["G"]) == set(rows["C"]) and not set(rows["F"]) & set(rows["G"])
    assert rows["F"] and all(ec.is_preflop(k) for k in rows["F"])
    assert rows["D"] != rows["C"] or rows["E"] != rows["C"]  # the TAG preference changed some rows


def test_same_rows_score_the_same_deal_by_deal_and_the_report_pairs_them(tmp_path):
    (tmp_path / "w").mkdir()
    workdir = _workdir(tmp_path / "w")
    out = tmp_path / "out"
    out.mkdir()
    opts = ec.unit_options(UNIT)
    rows = ec.variant_rows(workdir, CFG6, {}, opts, ["A", "A0", "C"])
    ec._SHARED.clear()
    ec._SHARED.update(champion={}, cfg3=CFG3, cfg=CFG6, base={"R": "tag"}, rules_iterations=0, luck={"R": 0},
                      deals={"tag": 6}, stats_deals=0, seed_offset=0, rows={"R": rows})
    for v in ("A", "A0", "C"):
        ec._run(("score", "R", v, "tag", False, out / f"R-{v}-tag.json"))
        ec._run(("score", "R", v, "tag", True, out / f"R-{v}-tag-old.json"))
    import json
    a, a0 = (json.loads((out / f"R-{v}-tag.json").read_text())["adjusted"] for v in ("A", "A0"))
    assert a == a0 and len(a) == 6  # identical bots, identical deals and draws: every deal scores alike
    text = ec.report(out, ["R"], ["A", "A0", "C"], ["tag"])
    assert "## R vs tag" in text and "fixed minus old settlement" in text and "| A0 " in text


def test_command_line_scores_from_copies_and_resumes(tmp_path, capsys):
    import pickle
    from dataclasses import asdict

    from multiway_cfr import abstraction

    (tmp_path / "w").mkdir()
    workdir = _workdir(tmp_path / "w")
    before = {p.name: p.read_bytes() for p in workdir.iterdir()}
    champion = tmp_path / "champion.pkl"
    champion.write_bytes(pickle.dumps({"abstraction": abstraction.signature(), "cfg": asdict(CFG3), "strategy": {}}))
    unit = tmp_path / "unit"
    unit.write_text(UNIT)
    args = ["--layer", f"R4={workdir}", "--champion", str(champion), "--unit", str(unit), "--out", str(tmp_path / "o"),
            "--variants", "A,C", "--opponents", "tag,real-legacy", "--deals", "tag=3,real-legacy=3", "--stats-deals", "0",
            "--jobs", "2"]
    ec.main(args)
    assert sorted(p.name for p in (tmp_path / "o").glob("*.json")) == [
        "R4-A-real-legacy.json", "R4-A-tag.json", "R4-C-real-legacy.json", "R4-C-tag.json", "manifest.json"]
    assert {p.name: p.read_bytes() for p in workdir.iterdir()} == before  # the copy is only read
    ec.main(args)
    assert "0 of 4 jobs to run" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="seed_offset"):  # another bundle never resumes into the same directory
        ec.main(args + ["--seed-offset", "9"])
    short = tmp_path / "o" / "R4-A-tag.json"
    short.write_text(short.read_text().replace('"variant": "A"', '"variant": "C"'))
    with pytest.raises(SystemExit, match="not the result"):
        ec.main(args)
    with pytest.raises(ValueError):
        ec.paired([1.0, 2.0], [1.0])
