import sys, types
sys.modules.setdefault("playwright", types.ModuleType("playwright"))
m = types.ModuleType("playwright.sync_api"); m.sync_playwright = None
sys.modules["playwright.sync_api"] = m
import watch


def test_digest_stable():
    assert watch.digest("a") == watch.digest("a")
    assert watch.digest("a") != watch.digest("b")


def test_clean():
    assert watch.clean("  a   b \t c ") == "a b c"
