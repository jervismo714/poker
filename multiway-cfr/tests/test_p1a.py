import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("p1a", Path(__file__).parents[1] / "scripts" / "p1a.py")
p1a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p1a)

UNIT = ("ExecStart=/usr/bin/python3 -m multiway_cfr.exploit --rules-share 0.2 --tag-share 0.1 --pool-share 0.05 "
        "--lag-share 0.05 --counter-share 0.05 --aggro-share 0.1 --shover-share 0.05 --real-share 0.3 "
        "--replay-hands /x.json --promote --league 4 --dcfr\n")


def test_arms_differ_only_in_rules_and_real_and_never_write_the_field(tmp_path):
    a, b = (p1a.arm_argv(UNIT, arm, Path("c.pkl"), tmp_path) for arm in ("control", "trial"))
    assert "--promote-hold" in a and "--replay-hands" not in a
    changed = {x for x, y in zip(a, b) if x != y}
    assert changed == {"0.2", "0.3", "p1a-control-history.json"}
