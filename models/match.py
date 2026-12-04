from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


# Letras de alineación de un acta. Un encuentro enfrenta el bloque ABC al XYZ
# (cuál le toca a cada equipo se sortea, no depende del campo) en el orden fijo
# AY BX CZ AX CY BZ; el doble (solo con 3-3) se marca "D" en la RFETM y "Db" en
# fctt.cat, y aquí se guarda siempre como "D".
ABC_LETTERS = frozenset("ABC")
XYZ_LETTERS = frozenset("XYZ")
DOUBLES_LETTER = "D"


def normalize_letter(raw: str) -> str:
    """Letra de una fila del acta → 'A'…'C' | 'X'…'Z' | 'D' (doble) | '' (otra)."""
    txt = (raw or "").strip().upper()
    if txt in ABC_LETTERS or txt in XYZ_LETTERS:
        return txt
    if txt in ("D", "DB", "DOBLE", "DOBLES"):
        return DOUBLES_LETTER
    return ""


def abc_side(individual_matches) -> str:
    """'local' | 'visitor' según qué equipo jugó con ABC ('' si no se sabe)."""
    for im in individual_matches or []:
        # Acepta modelos y dicts (algún camino serializa antes de guardar).
        get = im.get if isinstance(im, dict) else (lambda k, d="": getattr(im, k, d))
        loc, vis = get("letter_local", "") or "", get("letter_visitor", "") or ""
        if loc in ABC_LETTERS and vis in XYZ_LETTERS:
            return "local"
        if loc in XYZ_LETTERS and vis in ABC_LETTERS:
            return "visitor"
    return ""


@dataclass
class SetScore:
    local: int
    visitor: int


@dataclass
class IndividualMatch:
    id: str
    order: int
    player_local_name: str
    player_visitor_name: str
    sets: list[SetScore]
    winner: str
    player_local_license: str = ""
    player_visitor_license: str = ""
    is_doubles: bool = False
    player_local_name_2: str = ""
    player_local_license_2: str = ""
    player_visitor_name_2: str = ""
    player_visitor_license_2: str = ""
    # Letra con la que jugó cada lado en esta fila del acta (ver normalize_letter).
    letter_local: str = ""
    letter_visitor: str = ""

    @property
    def sets_won_local(self) -> int:
        return sum(1 for s in self.sets if s.local > s.visitor)

    @property
    def sets_won_visitor(self) -> int:
        return sum(1 for s in self.sets if s.visitor > s.local)

    def to_dict(self) -> dict:
        d = {
            "id": self.id,
            "order": self.order,
            "player_local_name": self.player_local_name,
            "player_visitor_name": self.player_visitor_name,
            "sets": [{"local": s.local, "visitor": s.visitor} for s in self.sets],
            "sets_won_local": self.sets_won_local,
            "sets_won_visitor": self.sets_won_visitor,
            "winner": self.winner,
            "player_local_license": self.player_local_license,
            "player_visitor_license": self.player_visitor_license,
            "is_doubles": self.is_doubles,
        }
        if self.letter_local or self.letter_visitor:
            d["letter_local"] = self.letter_local
            d["letter_visitor"] = self.letter_visitor
        if self.is_doubles:
            d["player_local_name_2"] = self.player_local_name_2
            d["player_local_license_2"] = self.player_local_license_2
            d["player_visitor_name_2"] = self.player_visitor_name_2
            d["player_visitor_license_2"] = self.player_visitor_license_2
        return d


@dataclass
class Match:
    id: str
    matchday_number: int
    date: Optional[datetime]
    team_local_id: str
    team_local_name: str
    team_visitor_id: str
    team_visitor_name: str
    score_local: int
    score_visitor: int
    acta_url: str = ""
    status: str = "completed"
    # Terreny de joc / Lugar: dirección donde se juega (la pista del equipo
    # local). Útil para el equipo visitante que se desplaza. Vacío si no consta.
    venue: str = ""
    # Àrbitre / Árbitro: solo en categorías nacionales (y no siempre). Vacío si
    # no consta.
    referee: str = ""
    individual_matches: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "matchday_number": self.matchday_number,
            "date": self.date.isoformat() if self.date else None,
            "team_local_id": self.team_local_id,
            "team_local_name": self.team_local_name,
            "team_visitor_id": self.team_visitor_id,
            "team_visitor_name": self.team_visitor_name,
            "score_local": self.score_local,
            "score_visitor": self.score_visitor,
            "acta_url": self.acta_url,
            "status": self.status,
            "venue": self.venue,
            "referee": self.referee,
            "individual_matches": [
                m.to_dict() if hasattr(m, "to_dict") else m
                for m in self.individual_matches
            ],
        }


@dataclass
class Matchday:
    number: int
    date: Optional[datetime]
    pdf_url: str = ""
    pdf_hash: str = ""
    status: str = "completed"

    def to_dict(self) -> dict:
        return {
            "number": self.number,
            "date": self.date.isoformat() if self.date else None,
            "pdf_url": self.pdf_url,
            "pdf_hash": self.pdf_hash,
            "status": self.status,
        }
