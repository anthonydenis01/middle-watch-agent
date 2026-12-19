from datetime import UTC, date, datetime
from types import SimpleNamespace

from brief import model, template
from brief.incidents import build_incidents
from mw.records import Signal

DAY = date(2026, 10, 26)
TS = datetime(2026, 10, 26, 9, tzinfo=UTC)


def sig(kind, mmsi=1, mag=0.5, **ev):
    return Signal(kind=kind, mmsi=mmsi, port="lalb", magnitude=mag, evidence=ev, observed_at=TS)


ANCHOR = dict(anchored_since="2026-10-25T03:00:00+00:00", hours_waited=30.0,
              still_waiting_at_day_end=True, lat=33.6, lon=-118.2)
SLIP = dict(eta_previous="2026-10-27T08:00:00+00:00", eta_now="2026-10-28T14:00:00+00:00",
            slip_hours=30.0)


def test_root_cause_first_and_one_per_vessel(cfg):
    incs = build_incidents(DAY, [sig("eta_slip", **SLIP), sig("anchor_queue", **ANCHOR),
                                 sig("arrival", mmsi=2)], {1: "EVER TEST"}, cfg)
    assert len(incs) == 1
    assert incs[0].primary == "anchor_queue"           # the wait explains the slip
    assert [s.kind for s in incs[0].signals] == ["anchor_queue", "eta_slip"]
    assert incs[0].severity > cfg.t("incidents.severity.anchor_queue")


def test_template_cites_evidence(cfg):
    inc = build_incidents(DAY, [sig("anchor_queue", **ANCHOR), sig("eta_slip", **SLIP)],
                          {1: "EVER TEST"}, cfg)[0]
    s = template.sentence(inc, {"lalb": "LA/LB"})
    assert s.startswith("EVER TEST has waited 30.0 h at anchor off LA/LB")
    assert "30.0 h later" in s and "—" not in s


class FakeClient:
    def __init__(self, text=None, fail=False):
        self.text, self.fail = text, fail
        self.messages = self

    def create(self, **kw):
        if self.fail:
            raise TimeoutError("bedrock unreachable")
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=self.text)])


def test_model_sentence_checked_against_evidence(cfg):
    inc = build_incidents(DAY, [sig("anchor_queue", **ANCHOR)], {1: "EVER TEST"}, cfg)
    tpl = {1: "template"}
    good = model.rewrite(inc, tpl, cfg, FakeClient('{"1": "EVER TEST has waited 30 hours '
                                                   'at anchor off LA/LB."}'))
    assert good[1][0].startswith("EVER TEST has waited 30 hours")
    invented = model.rewrite(inc, tpl, cfg, FakeClient('{"1": "Waited 45 hours."}'))
    assert invented == {}                      # 45 is not in the evidence: template wins
    assert model.rewrite(inc, tpl, cfg, FakeClient(fail=True)) == {}
