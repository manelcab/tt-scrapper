-- tt-data · migración: letras de alineación (A/B/C · X/Y/Z) por partido.
-- Ref: design/plan_letras_alineacion.md (para que Kayzen muestre las letras más
-- probables de un jugador en su próximo encuentro).
--   individual_match.letter_local / letter_visitor: letra de cada lado en la fila
--     (A|B|C|X|Y|Z; D en el doble).
--   encounter.abc_side: 'local' | 'visitor', qué equipo jugó con ABC (sorteo).
-- Aditivo y no destructivo. SQLite no tiene "ADD COLUMN IF NOT EXISTS": si ya
-- se aplicó, los ALTER fallan con "duplicate column name" (se puede ignorar).
-- Las columnas se rellenan recargando las actas con --force.
ALTER TABLE individual_match ADD COLUMN letter_local TEXT;
ALTER TABLE individual_match ADD COLUMN letter_visitor TEXT;
ALTER TABLE encounter ADD COLUMN abc_side TEXT;

-- Vista para Kayzen (también en schema.sql).
CREATE VIEW IF NOT EXISTS v_player_letter AS
SELECT im.competition_id, e.group_id, e.matchday_number, e.date, im.encounter_id,
       im.ord, e.team_local_id AS team_id, e.team_local_name AS team_name,
       im.player_local_lic AS lic, im.player_local_name AS name,
       im.letter_local AS letter, 'local' AS side
FROM individual_match im
JOIN encounter e ON e.competition_id = im.competition_id AND e.id = im.encounter_id
WHERE im.is_doubles = 0 AND im.letter_local IN ('A','B','C','X','Y','Z')
UNION ALL
SELECT im.competition_id, e.group_id, e.matchday_number, e.date, im.encounter_id,
       im.ord, e.team_visitor_id, e.team_visitor_name,
       im.player_visitor_lic, im.player_visitor_name,
       im.letter_visitor, 'visitor'
FROM individual_match im
JOIN encounter e ON e.competition_id = im.competition_id AND e.id = im.encounter_id
WHERE im.is_doubles = 0 AND im.letter_visitor IN ('A','B','C','X','Y','Z');
