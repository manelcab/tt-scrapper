"""Reconciliación de grupo: borrar de la BD lo que ya no está en la web
(equipo retirado/renombrado, inversión de campo) sin arriesgar el grupo entero."""
from types import SimpleNamespace as NS

from scrapers.fctt_scraper import FcttScraper
from storage.d1_client import D1Client


def _deletes(client: D1Client) -> list[str]:
    if client.path is None:
        return []
    client._fh.flush()
    return [l for l in open(client.path, encoding="utf-8") if l.startswith("DELETE")]


def test_reconcile_emits_targeted_deletes(tmp_path):
    c = D1Client(str(tmp_path))
    c.reconcile_group("rtg_2627", "rtg-tercera", ["rtg-tercera_ctt_olot", "x_l'escala"],
                      ["1_174_617", "2_609_610"])
    d = _deletes(c)
    assert len(d) == 3
    assert d[0].startswith("DELETE FROM individual_match")
    assert "id NOT IN ('1_174_617', '2_609_610')" in d[1]
    assert "group_id='rtg-tercera'" in d[2] and "'x_l''escala'" in d[2]


def test_reconcile_never_against_empty_set(tmp_path):
    c = D1Client(str(tmp_path))
    c.reconcile_group("rtg_2627", "g", [], [])
    c.reconcile_group("rtg_2627", "g", None, None)
    assert _deletes(c) == []
    # Lista vacía/None en una tabla = no tocar ESA tabla.
    c.reconcile_group("rtg_2627", "g", ["t"], [])
    d = _deletes(c)
    assert len(d) == 1 and d[0].startswith("DELETE FROM team")


def test_reconcile_by_matchday_only_touches_encounters_of_that_jornada(tmp_path):
    c = D1Client(str(tmp_path))
    c.reconcile_group("rfetm_2627", "liga4_g11_M", None, ["7_1_2"], matchday_number=7)
    d = _deletes(c)
    assert len(d) == 2  # individual_match + encounter, sin team
    assert all("matchday_number=7" in x for x in d)


_HTML = """
<div class="match-container"><div class="team-home">A</div><div class="team-away">B</div></div>
<div class="match-container"><div class="team-home">C</div><div class="team-away">Descansa</div></div>
<div class="match-container"><div class="team-home">B</div><div class="team-away">A</div></div>
"""


class _Spy:
    def __init__(self):
        self.calls = []

    def reconcile_group(self, *a, **kw):
        self.calls.append(a)


def test_scraper_reconciles_only_when_page_fully_parsed():
    teams = [NS(id="t_a"), NS(id="t_b")]
    full = [NS(id="1_1_2"), NS(id="2_2_1")]
    spy, stats = _Spy(), {"errors": []}
    FcttScraper._reconcile(spy, "c", "g", _HTML, teams, full, stats, False)
    assert len(spy.calls) == 1 and stats["errors"] == []

    # El parser se saltó un encuentro → no se borra nada y se avisa.
    spy, stats = _Spy(), {"errors": []}
    FcttScraper._reconcile(spy, "c", "g", _HTML, teams, full[:1], stats, False)
    assert spy.calls == [] and "omitida" in stats["errors"][0]


def test_scraper_reconcile_noop_for_storage_without_support():
    FcttScraper._reconcile(object(), "c", "g", _HTML, [NS(id="t")], [NS(id="e")],
                           {"errors": []}, False)


# ── RFETM ────────────────────────────────────────────────────────────────────
from scrapers.rfetm_scraper import RfetmScraper

_RF_HTML = """
<table class="table-sm" style="border: #F1F1F0 1px solid"><tr><td>x</td></tr></table>
<table class="table-borderless"><tr><td>d</td>
  <td><a href="?equipo=1">A</a></td><td><a href="?equipo=2">B</a></td></tr></table>
<table class="table-borderless"><tr><td>sin equipos</td></tr></table>
"""


def test_rfetm_jornada_reconciles_when_all_tables_parsed():
    spy, stats = _Spy(), {"errors": []}
    RfetmScraper._reconcile_jornada(spy, "g", 7, _RF_HTML, [NS(id="7_3_4")],
                                    [NS(id="7_1_2")], stats, False)
    assert spy.calls and spy.calls[0][3] == ["7_3_4", "7_1_2"]
    assert stats["errors"] == []


def test_rfetm_jornada_skips_when_a_match_table_failed_to_parse():
    spy, stats = _Spy(), {"errors": []}
    RfetmScraper._reconcile_jornada(spy, "g", 7, _RF_HTML, [], [NS(id="7_1_2")],
                                    stats, False)
    assert spy.calls == [] and "omitida" in stats["errors"][0]


def test_rfetm_teams_need_contiguous_positions():
    spy, stats = _Spy(), {"errors": []}
    RfetmScraper._reconcile_teams(spy, "g", [NS(id="a", position=1), NS(id="b", position=3)],
                                  stats, False)
    assert spy.calls == [] and stats["errors"]
    RfetmScraper._reconcile_teams(spy, "g", [NS(id="a", position=2), NS(id="b", position=1)],
                                  {"errors": []}, False)
    assert len(spy.calls) == 1


def test_rfetm_repeated_team_id_is_resolved_by_name():
    from scrapers.rfetm_scraper import _fix_repeated_team_id
    m = NS(id="5_20212230_20212230", matchday_number=5,
           team_local_id="20212230", team_local_name="T.M.DEFENSE LA PALMA",
           team_visitor_id="20212230", team_visitor_name="MADRID CTM")
    _fix_repeated_team_id(m, {"T.M.DEFENSE LA PALMA": "20212249", "MADRID CTM": "20212230"}, "g")
    assert m.id == "5_20212249_20212230" and m.team_local_id == "20212249"

    ok = NS(id="5_1_2", matchday_number=5, team_local_id="1", team_local_name="A",
            team_visitor_id="2", team_visitor_name="B")
    _fix_repeated_team_id(ok, {"A": "9", "B": "8"}, "g")   # ids distintos: no se toca
    assert ok.id == "5_1_2"
