from shapely.geometry import Polygon


def test_polygons_are_sane(cfg, ports):
    assert set(ports) == {"lalb", "sav", "hou", "nynj"}
    for p in ports.values():
        watch = p.watch_polygon
        assert p.anchorage.is_valid and p.harbor.is_valid
        assert watch.contains(p.anchorage) or watch.buffer(0.05).contains(p.anchorage)
        assert watch.contains(p.harbor) or watch.buffer(0.05).contains(p.harbor)
        assert not p.anchorage.intersection(p.harbor).area > 0, p.id


def test_thresholds_present(cfg):
    for key in ("anchor_queue.max_speed_kn", "anchor_queue.min_hours",
                "eta_slip.min_slip_hours", "grading.eta_lead_hours",
                "grading.late_threshold_hours", "weather.lookahead_hours"):
        assert cfg.t(key) is not None, key
    assert cfg.t("anchor_queue.max_speed_kn") == 0.5 and cfg.t("anchor_queue.min_hours") == 2
    assert cfg.model["model_id"].startswith("anthropic.claude-")
    assert isinstance(Polygon, type)
