"""Letras de alineación (A/B/C · X/Y/Z) por partido individual.

El bloque ABC se sortea entre los dos equipos (no depende del campo), así que la
letra se guarda por lado y fila, y `encounter.abc_side` dice qué equipo fue ABC.
Ver design/plan_letras_alineacion.md.
"""
from pathlib import Path

from models.match import IndividualMatch, Match, Matchday, abc_side, normalize_letter
from parsers.fctt_html_parser import parse_jornada
from parsers.rfetm_html_parser import parse_matches
from storage.d1_client import D1Client

FIXTURES = Path(__file__).parent / "fixtures"
# Orden fijo del acta, visto desde el bloque ABC (el doble, si lo hay, al final).
ORDER_ABC = ["AY", "BX", "CZ", "AX", "CY", "BZ"]


def _from_abc(im: IndividualMatch, side: str) -> str:
    return (im.letter_local + im.letter_visitor if side == "local"
            else im.letter_visitor + im.letter_local)


def test_normalize_letter():
    assert normalize_letter(" a ") == "A"
    assert normalize_letter("Z") == "Z"
    assert normalize_letter("Db") == "D"
    assert normalize_letter("D") == "D"
    assert normalize_letter("E") == ""
    assert normalize_letter("") == ""


# ── RFETM (jornada real: 2 dobles y 3 actas con ABC visitante) ────────────────
def _rfetm():
    return parse_matches((FIXTURES / "rfetm_jornada_dobles.html").read_text(encoding="utf-8"), 2)


def test_rfetm_letters_follow_the_fixed_order_from_the_abc_side():
    for m in _rfetm():
        side = abc_side(m.individual_matches)
        assert side in ("local", "visitor"), m.id
        singles = [im for im in m.individual_matches if not im.is_doubles]
        assert [_from_abc(im, side) for im in singles] == ORDER_ABC, m.id


def test_rfetm_abc_side_is_a_draw_not_the_home_team():
    sides = [abc_side(m.individual_matches) for m in _rfetm()]
    assert sides.count("visitor") == 3 and sides.count("local") == 2


def test_rfetm_doubles_letter_is_d():
    doubles = [im for m in _rfetm() for im in m.individual_matches if im.is_doubles]
    assert len(doubles) == 2
    assert all(im.letter_local == im.letter_visitor == "D" for im in doubles)


# ── FCTT (fixture: un acta normal y una girada respecto a la cabecera) ───────
def _fctt():
    html = (FIXTURES / "fctt_jornada.html").read_text(encoding="utf-8")
    return {m.id: m for m in parse_jornada(html, 1, "g") if m.individual_matches}


def test_fctt_letters_and_doubles():
    m = _fctt()["1_ctt_vilassar_c.t.t._ateneu_1882"]
    assert [im.letter_local + im.letter_visitor for im in m.individual_matches] == [
        "AY", "BX", "AX", "BY", "DD"
    ]
    assert abc_side(m.individual_matches) == "local"


def test_fctt_swapped_acta_swaps_letters_too():
    """El acta lista primero al visitante: al girarla, sus letras (ABC) pasan
    al lado visitante junto con los jugadores."""
    m = _fctt()["1_c.t.t.vilanova_c.t.t._ateneu_1882"]
    assert [im.letter_local + im.letter_visitor for im in m.individual_matches] == ["YA", "XB"]
    assert abc_side(m.individual_matches) == "visitor"


# ── D1: columnas nuevas en el SQL emitido ────────────────────────────────────
def _sql(client: D1Client) -> list[str]:
    client._fh.flush()
    return open(client.path, encoding="utf-8").read().splitlines()


def _match(ims) -> Match:
    return Match(
        id="1_a_b", matchday_number=1, date=None,
        team_local_id="a", team_local_name="A", team_visitor_id="b", team_visitor_name="B",
        score_local=1, score_visitor=0, status="completed", individual_matches=ims,
    )


def _save(tmp_path, ims) -> list[str]:
    c = D1Client(str(tmp_path))
    md = Matchday(number=1, date=None, pdf_url="", pdf_hash="", status="completed")
    c.save_matchday_with_matches("comp", "", "g", md, [_match(ims)])
    return _sql(c)


def test_d1_writes_letters_and_abc_side(tmp_path):
    im = IndividualMatch(id="1", order=1, player_local_name="P", player_visitor_name="Q",
                         sets=[], winner="local", letter_local="Y", letter_visitor="A")
    lines = _save(tmp_path, [im])
    enc = next(l for l in lines if l.startswith("INSERT INTO encounter"))
    ind = next(l for l in lines if l.startswith("INSERT INTO individual_match"))
    assert "abc_side" in enc and "'visitor'" in enc
    assert "letter_local" in ind and "'Y'" in ind and "'A'" in ind


def test_d1_without_acta_does_not_overwrite_abc_side(tmp_path):
    lines = _save(tmp_path, [])
    enc = next(l for l in lines if l.startswith("INSERT INTO encounter"))
    assert "abc_side" not in enc


# ── Individuales fantasma: lo que la web ya no publica se borra ──────────────
def _deletes(tmp_path, match, prune=False) -> list[str]:
    c = D1Client(str(tmp_path))
    md = Matchday(number=1, date=None, pdf_url="", pdf_hash="", status="completed")
    c.save_matchday_with_matches("comp", "", "g", md, [match], prune_individuals=prune)
    return [l for l in _sql(c) if l.startswith("DELETE FROM individual_match")]


def _im(order: int) -> IndividualMatch:
    return IndividualMatch(id=str(order), order=order, player_local_name="P",
                           player_visitor_name="Q", sets=[], winner="local")


def test_prune_rows_beyond_the_last_one_of_the_acta(tmp_path):
    dels = _deletes(tmp_path, _match([_im(1), _im(2), _im(6)]))
    assert dels == ["DELETE FROM individual_match WHERE competition_id='comp' "
                    "AND encounter_id='1_a_b' AND ord > 6;"]


def test_prune_all_when_the_encounter_is_no_longer_played(tmp_path):
    """Equipo retirado: la federación anula sus encuentros (vuelven a pendientes)."""
    m = _match([])
    m.status, m.score_local, m.score_visitor = "scheduled", None, None
    dels = _deletes(tmp_path, m)
    assert len(dels) == 1 and "ord" not in dels[0]


def test_played_without_acta_keeps_individuals_unless_asked(tmp_path):
    """FCTT: el calendario llega sin actas (se cargan aparte) → no borrar.
    RFETM: resultado y acta en la misma página → borrar (acta retirada)."""
    assert _deletes(tmp_path, _match([])) == []
    dels = _deletes(tmp_path / "rfetm", _match([]), prune=True)
    assert len(dels) == 1 and "ord" not in dels[0]
