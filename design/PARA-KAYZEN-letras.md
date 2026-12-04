# Letras de alineación (A/B/C · X/Y/Z) — nuevo dato en `tt-data`

> Para el equipo de Kayzen. Desde dic-2026 `tt-data` guarda con qué letra jugó
> cada jugador en cada partido individual, en todas las ligas que cargamos
> (RFETM, TDM, RTB, RTG y RTT). Sirve para mostrar al usuario **las letras más
> probables con las que jugará** en su próximo encuentro.

## Cómo funciona un encuentro (lo que hay que saber para interpretar el dato)

- Un equipo juega con el bloque **ABC** y el otro con **XYZ**. **Cuál le toca a
  cada uno se sortea**: no depende de ser local (medido: ~50 % de las veces el
  local es ABC, ~50 % XYZ, en la RFETM y en fctt.cat).
- El orden de los partidos es fijo: **AY, BX, CZ, AX, CY, BZ**. Cada letra juega
  dos partidos. Con 3-3 se juega un **doble** (letra `D`).
- Ligas femeninas de 2 jugadoras de fctt.cat: **AX, BY, D, AY, BX** (el doble va
  en 3ª posición y se juega siempre).
- `D` y `E` como letras de reservas **no aparecen en ninguna acta** publicada. Si
  un reserva juega, se ve como jugador del doble o sustituyendo una letra (una
  letra puede cambiar de jugador dentro del mismo encuentro).

## Contrato

| Dónde | Columna | Valores |
|---|---|---|
| `individual_match` | `letter_local`, `letter_visitor` | `A B C X Y Z`, o `D` en el doble. NULL si el acta no se ha recargado aún |
| `encounter` | `abc_side` | `'local'` / `'visitor'`: qué equipo jugó con ABC. NULL sin acta (incomparecencias, no jugados) |
| vista `v_player_letter` | una fila por jugador y partido individual (sin dobles) | `competition_id, group_id, matchday_number, date, encounter_id, ord, team_id, team_name, lic, name, letter, side` |

Notas:
- **Cada jugador aparece dos veces por encuentro** (juega dos partidos). Contad
  con `COUNT(DISTINCT encounter_id)`, no con `COUNT(*)`.
- `lic` es la licencia RFETM en `rfetm_*`, y el `codi_jugador` de la FCTT en
  `fctt_*`, `rtbtt_*`, `rtg_*`, `rtt_*`. Para juntar a la misma persona entre
  federaciones, pasad por `person_licence` (ver `PARA-KAYZEN-identidad.md`).
- Solo hay letras de lo que la federación publica como jugado: si retira un acta
  (resultado "por decisión de la Juez Único") o anula los encuentros de un equipo
  retirado, sus individuales se borran de `tt-data` en la siguiente carga.

## Consulta tipo: letras más probables de un jugador en su equipo

```sql
SELECT CASE WHEN letter IN ('A','B','C') THEN 'ABC' ELSE 'XYZ' END AS bloque,
       letter,
       COUNT(DISTINCT encounter_id) AS encuentros,
       MAX(date) AS ultima_vez
FROM v_player_letter
WHERE competition_id = ?1 AND lic = ?2 AND team_id = ?3
GROUP BY 1, 2
ORDER BY 1, 3 DESC;
```

## Recomendación de presentación

Como el bloque se sortea, dad **las dos opciones**, cada una con su frecuencia:

> "Si os toca ABC, lo más probable es que juegues de **A** (7 de 9 encuentros);
> si os toca XYZ, de **X** (5 de 6)."

- Pesad más los encuentros recientes (la alineación cambia si entra un jugador
  más fuerte o falta alguien).
- Con pocos encuentros (1-2), decidlo como "la última vez jugaste de B" en lugar
  de dar un porcentaje.
- Útil también para el rival: con las letras probables de los dos equipos se
  pueden anticipar los cruces (A contra Y y contra X, etc.).

## Cobertura

Temporada 2026-2027 completa tras la recarga con `--force` de RFETM y fctt.cat.
Temporadas anteriores: sin letras (NULL).
