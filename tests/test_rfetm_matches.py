from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from parsers.rfetm_html_parser import parse_matches


def _match_table(place_row: str) -> str:
    """Tabla de encuentro RFETM (table-sm + borde #F1F1F0) con fila Lugar/Árbitro.

    tr0: fecha · equipo local · marcador · equipo visitante.
    tr1: un td con la línea Lugar/Árbitro y la tabla anidada de individuales.
    """
    return (
        "<table class='table table-sm' style='border: #F1F1F0 1px solid;'>"
        "<tr>"
        "<td colspan='2'>02/10/2026 17:30</td>"
        "<td><a href='?equipo=1'>LOCAL TM</a></td>"
        "<td>4</td><td>2</td>"
        "<td><a href='?equipo=2'>VISITANTE TM</a></td>"
        "</tr>"
        "<tr><td colspan='7'>"
        "<table class='table table-bordered'><tr><td>A</td><td>Lic: 1 JUGADOR</td>"
        "<td>X</td><td>Lic: 2 RIVAL</td></tr></table>"
        f"{place_row}"
        "</td></tr>"
        "</table>"
    )


def test_parse_matches_extracts_lugar_and_arbitro():
    place = (
        "<tr><td><font><b>Lugar: </b>SALA MUNICIPAL - Alacant (Alicante)"
        "<br><b>&Aacute;rbitro: </b>RAQUEL MATEU</font></td></tr>"
    )
    match = parse_matches(_match_table(place), 1)[0]
    assert match.venue == "SALA MUNICIPAL - Alacant (Alicante)"
    assert match.referee == "RAQUEL MATEU"


def test_parse_matches_lugar_without_arbitro():
    place = "<tr><td><font><b>Lugar: </b>POLIDEPORTIVO SUR</font></td></tr>"
    match = parse_matches(_match_table(place), 1)[0]
    assert match.venue == "POLIDEPORTIVO SUR"
    assert match.referee == ""


def test_parse_matches_without_place_row():
    match = parse_matches(_match_table(""), 1)[0]
    assert match.venue == ""
    assert match.referee == ""


# ── Clasificación (PF/PC de desempate) ────────────────────────────────────────

from parsers.rfetm_html_parser import parse_standings  # noqa: E402


def test_parse_standings_reads_games_for_against():
    """pos · equipo · EJ · EG · EE · EP · PF · PC · PTOS (layout de 9 columnas)."""
    html = (
        "<table class='table table-striped table-hover'>"
        "<tr><td>1</td><td><a href='?eqdat=9'>EQUIPO UNO</a></td>"
        "<td>5</td><td>5</td><td>0</td><td>0</td><td>18</td><td>7</td><td>10</td></tr>"
        "<tr><td>2</td><td><a href='?eqdat=8'>EQUIPO DOS</a></td>"
        "<td>5</td><td>4</td><td>0</td><td>1</td><td>16</td><td>9</td><td>8</td></tr>"
        "</table>"
    )
    teams = parse_standings(html)
    assert len(teams) == 2
    assert (teams[0].games_for, teams[0].games_against) == (18, 7)
    assert (teams[0].points, teams[0].matches_won) == (10, 5)
    assert (teams[1].games_for, teams[1].games_against) == (16, 9)


def test_parse_standings_eight_columns_no_draws():
    """2ª/3ª/4ª omiten la columna EE (empates): pos·equipo·EJ·EG·EP·PF·PC·PTOS.

    Con cabecera, el parser mapea por nombre y NO deja PJ a 0 ni desplaza PG/PE
    (el bug que detectó Kanto: todos los equipos con 0 jugados).
    """
    html = (
        "<table class='table table-striped table-hover'>"
        "<tr><th></th><th>EQUIPO</th><th>EJ</th><th>EG</th><th>EP</th>"
        "<th>PF</th><th>PC</th><th>PTOS.</th></tr>"
        "<tr><td>1</td><td><a href='?eqdat=9'>EQUIPO UNO</a></td>"
        "<td>3</td><td>3</td><td>0</td><td>16</td><td>3</td><td>6</td></tr>"
        "<tr><td>2</td><td><a href='?eqdat=8'>EQUIPO DOS</a></td>"
        "<td>3</td><td>2</td><td>1</td><td>12</td><td>8</td><td>5</td></tr>"
        "</table>"
    )
    teams = parse_standings(html)
    assert len(teams) == 2
    t0 = teams[0]
    assert t0.matches_played == 3          # PJ ya no es 0
    assert (t0.matches_won, t0.matches_drawn, t0.matches_lost) == (3, 0, 0)
    assert (t0.games_for, t0.games_against, t0.points) == (16, 3, 6)
    t1 = teams[1]
    assert (t1.matches_played, t1.matches_won, t1.matches_lost) == (3, 2, 1)
    assert (t1.games_for, t1.games_against, t1.points) == (12, 8, 5)


# ── Jornada REAL (División de Honor femenina, J2 2026-2027) ──────────────────
# Tiene 2 encuentros 4-3 con doble y 3 actas giradas (ABC = visitante), así que
# cubre la orientación de la tabla interior y la fila "D" del doble. La clase
# real del acta es `table-bordered`: con HTML sintético el parser buscaba
# `table-borderer` y la temporada se cargó sin individuales sin que ningún test
# lo detectara.
_FIXTURE = Path(__file__).parent / "fixtures" / "rfetm_jornada_dobles.html"


def _real_matches():
    return parse_matches(_FIXTURE.read_text(encoding="utf-8"), 2)


def test_real_jornada_extracts_individuals():
    matches = _real_matches()
    assert len(matches) == 5
    assert all(len(m.individual_matches) >= 6 for m in matches)


def test_real_jornada_individuals_add_up_to_score():
    """Los partidos ganados por cada lado suman el marcador oficial: si una acta
    girada no se reorientara, el reparto saldría invertido."""
    for m in _real_matches():
        won_local = sum(1 for im in m.individual_matches if im.winner == "local")
        won_visitor = sum(1 for im in m.individual_matches if im.winner == "visitor")
        assert (won_local, won_visitor) == (m.score_local, m.score_visitor), m.id


def test_real_jornada_reads_doubles_with_licences():
    by_id = {m.id: m for m in _real_matches()}
    m = by_id["2_788_20222605"]  # CIDADE DE NARON 4-3 LA ATALAYA
    assert len(m.individual_matches) == 7
    d = m.individual_matches[-1]
    assert d.is_doubles and d.order == 7 and d.winner == "local"
    assert (d.player_local_license, d.player_local_license_2) == ("27808", "23573")
    assert (d.player_visitor_license, d.player_visitor_license_2) == ("20849", "48272")
    assert d.player_local_name_2 == "MONTERO CAAVEIRO, CANDELA"
    assert [(s.local, s.visitor) for s in d.sets] == [
        (11, 6), (8, 11), (9, 11), (11, 7), (11, 7)
    ]
    assert sum(1 for im in m.individual_matches if im.is_doubles) == 1


def test_real_jornada_no_doubles_when_not_tied():
    by_id = {m.id: m for m in _real_matches()}
    m = by_id["2_866_20222677"]  # 4-2: sin doble
    assert len(m.individual_matches) == 6
    assert not any(im.is_doubles for im in m.individual_matches)
