# Plan: letras de alineación (A/B/C · X/Y/Z) por partido individual

> Estado (2026-12-04): **hecho y cargado**. Fase 0 (RFETM), fase 1 (letras +
> `abc_side`, migración aplicada en la D1 remota, recarga --force de RFETM y
> fctt.cat) y fase 2 (vista `v_player_letter` + `PARA-KAYZEN-letras.md`). Además,
> la carga borra los individuales que la web ya no publica
> (`D1Client._prune_individuals`) y `report_integrity` avisa de "acta en no jugado".

## 1. Lo que publican las fuentes (medido en vivo, temporada 2026-2027)

Muestra: las 32 ligas RFETM (J1-J3) y 74 grupos estatales FCTT + RTB/RTG/RTT
muestreados en fctt.cat (más de 2.000 actas).

| Fuente | Dónde están las letras | Orden de los partidos | Dobles |
|---|---|---|---|
| RFETM (todas las ligas) | celda 0 (izq.) y celda 2 (dcha.) de cada fila de `table.table-bordered` | `AY BX CZ AX CY BZ` siempre | 7ª fila con letra **`D` en los dos lados**, solo con 3-3; dos nombres por lado, **sin licencia** |
| RFETM Superdivisión | igual | igual, pero se corta al llegar a 4 (4-6 filas) | no hay |
| FCTT estatal (6+1) | celda 0 y celda 2 de `table.match-results-table` | `AY BX CZ AX CY BZ` | fila `Db` al final, solo con 3-3 |
| FCTT femenina (2 jugadoras) | igual | `AX BY Db AY BX` | `Db` en 3ª posición, **siempre** |
| RTB / RTG / RTT (fctt.cat) | igual | `AY BX CZ AX CY BZ` | fila `Db`, solo con 3-3 |
| RTBTT antiguo (PDF de rtbtt.com, obsoleto) | grupos 1 y 4 de `_IND_MATCH_RE` | — | líneas D1/D2 |

Hechos que condicionan el diseño:

- **El bloque ABC lo decide un sorteo, no el campo.** ABC = local en 257 de 515
  actas RFETM y en 78 de 146 FCTT. Por eso las letras se guardan **por lado**
  (local/visitante), y la predicción se da para los dos escenarios (si nos toca
  ABC / si nos toca XYZ).
- **En FCTT las letras son las del acta real**: la página de cada equipo da las
  mismas letras para el mismo encuentro (293/293 comprobados). No hace falta
  reorientarlas.
- **Una letra puede cambiar de jugador dentro del encuentro** (visto en el formato
  femenino de 2: la B la juega una jugadora en un partido y otra en el siguiente).
  La letra se guarda por fila (partido), no por encuentro.
- **`D` y `E` como reservas no aparecen en ninguna acta.** En la RFETM `D` es la
  etiqueta de la fila de dobles. Si un reserva juega, se ve como jugador del doble
  (o como sustituto de una letra), no con letra propia. Si en el futuro apareciera
  una fila con `D`/`E` que no fuera un doble, el parser debe avisar en vez de
  descartarla (ver §3).

## 2. Fallo grave encontrado: la RFETM no guarda individuales

`rfetm_html_parser._parse_match_table` busca el acta interior con
`class_="table-borderer"`, pero la web usa ahora **`table-bordered`** (cambio de
noviembre de 2026: en la D1 las jornadas hasta la 5-7 sí tenían individuales y las
siguientes, 56 jornadas en 26 grupos, se cargaron con **0**). Además, los dobles de
la RFETM **no se habían guardado nunca**: la fila `D` se descartaba porque `D` no
estaba en `_LOCAL_LETTERS`/`_VISITOR_LETTERS`. El test `tests/test_rfetm_matches.py`
no lo detectaba porque usaba HTML sintético con la clase errónea.

**Arreglado (fase 0, dic-2026):** se aceptan las dos clases, la fila `D` se lee
como doble con las licencias de los cuatro jugadores (el número del enlace del
jugador es su licencia), test con una jornada real (`tests/fixtures/
rfetm_jornada_dobles.html`) y chequeo `report_no_individuals` por jornada en
`weekly_rfetm.sh`.

## 3. Cambios propuestos

### Fase 0 — Arreglar la RFETM — HECHA (ver §2)
`weekly_rfetm.sh --force` para recargar la temporada (~32 min).

### Fase 1 — Guardar las letras — HECHA
**Esquema (`d1/alter_individual_match_letters.sql`):**
```sql
ALTER TABLE individual_match ADD COLUMN letter_local TEXT;    -- A|B|C|X|Y|Z|D
ALTER TABLE individual_match ADD COLUMN letter_visitor TEXT;
ALTER TABLE encounter ADD COLUMN abc_side TEXT;               -- 'local'|'visitor'
```
- Normalizar: `A B C X Y Z` tal cual; `Db`/`D` de dobles → `D`.
- `abc_side` se deduce de las letras del primer individual; ahorra a Kayzen el
  cálculo y permite estadísticas de sorteo.
- Corregir el comentario del esquema: `ord` es el orden de la fila en el acta,
  no "puesto 1..5".

**Modelo:** `IndividualMatch.letter_local / letter_visitor: str = ""`.

**Parsers:**
- RFETM `_parse_individual_matches`: `cells[0]` y `cells[2]`, intercambiadas igual
  que los jugadores cuando `first_col_is_local` es falso.
- FCTT `_parse_individual`: `cells[0]` y `cells[2]`; `_flip` intercambia también
  las letras. Sirve para `parse_jornada` y `parse_team_actas`.
- PDF RTBTT: grupos 1 y 4 (solo si se quiere rellenar 2025-2026; rtbtt.com está
  en retirada).
- Aviso (`stats["errors"]`) si sale una letra fuera de `ABCXYZD`.

**Almacenamiento:** `d1_client` añade las dos columnas al upsert de
`individual_match` y `abc_side` al de `encounter` (solo si no está vacío, como
venue/referee, para no pisar con NULL). Revisar también `firestore_client`.

**Recarga:** las páginas no cambian, así que el hash no dispara la carga: hace
falta `--force` una vez en FCTT (estatal y territoriales) y RFETM (que ya se
recarga en la fase 0). Los individuales se reescriben enteros por upsert, sin
borrar nada.

**Relleno sin re-scrapear (opcional):** para datos que ya no se puedan volver a
descargar, las letras se deducen del orden fijo: el jugador local de la fila 1
reaparece en la fila 4 si el local es ABC (A juega 1 y 4) o en la fila 5 si es
XYZ (Y juega 1 y 5). Solo vale para el formato 6+1 con `ord` sin huecos.

### Fase 2 — Lectura para Kayzen — HECHA (vista + `PARA-KAYZEN-letras.md`)
Vista en la D1 (un jugador juega 2 partidos por encuentro, así que se cuenta por
encuentro, no por fila):
```sql
CREATE VIEW IF NOT EXISTS v_player_letter AS
SELECT im.competition_id, e.group_id, e.date, im.encounter_id,
       e.team_local_id AS team_id, im.player_local_lic AS lic,
       im.player_local_name AS name, im.letter_local AS letter
FROM individual_match im
JOIN encounter e ON e.competition_id = im.competition_id AND e.id = im.encounter_id
WHERE im.is_doubles = 0 AND im.letter_local IS NOT NULL
UNION ALL
SELECT im.competition_id, e.group_id, e.date, im.encounter_id,
       e.team_visitor_id, im.player_visitor_lic, im.player_visitor_name,
       im.letter_visitor
FROM individual_match im
JOIN encounter e ON e.competition_id = im.competition_id AND e.id = im.encounter_id
WHERE im.is_doubles = 0 AND im.letter_visitor IS NOT NULL;
```
Consulta tipo "letras más probables" de un jugador en su equipo, por bloque:
```sql
SELECT CASE WHEN letter IN ('A','B','C') THEN 'ABC' ELSE 'XYZ' END AS bloque,
       letter, COUNT(DISTINCT encounter_id) AS encuentros
FROM v_player_letter
WHERE competition_id = ? AND lic = ? AND team_id = ?
GROUP BY 1, 2 ORDER BY 1, 3 DESC;
```
Recomendación para Kayzen: como el bloque es un sorteo, mostrar las dos opciones
("si os toca ABC, lo más probable es la A (7 de 9); si XYZ, la X (5 de 6)") y
pesar más los encuentros recientes. Enlazar por `person_licence` para juntar
licencias FCTT/RFETM de la misma persona. Documentarlo en un `PARA-KAYZEN-letras.md`.

## 4. Riesgos y comprobaciones
- Cuota D1: la recarga RFETM+FCTT reescribe todos los individuales de la temporada
  (del orden de decenas de miles de filas); hacerlo en una tanda fuera de las
  cargas diarias.
- Si la FCTT o la RFETM cambian el markup de las letras, el aviso de letra
  desconocida y el chequeo de `report_integrity` (individuales sin letra en
  encuentros jugados) lo detectan.
- Temporadas anteriores: solo si las páginas siguen publicadas (RFETM conserva
  `/public/resultados/2025-2026/`); si no, relleno deducido (§3).
