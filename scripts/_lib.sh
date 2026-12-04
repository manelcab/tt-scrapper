# Helpers para las cargas semanales en tt-data. Se usa (source) desde
# weekly_rfetm.sh / weekly_fctt.sh, que fijan cwd en tt-scraper/.
#
# run_and_load "<etiqueta>" <comando...>:
#   ejecuta el scrapeo (emite un .sql en output/sql/), muestra las líneas útiles
#   del resumen (grupos, encuentros, individuales, errores…) y, si el comando ha
#   generado un .sql NUEVO, lo carga en D1. Si no hubo cambios, no carga nada.

PY="${PY:-venv/bin/python}"
DB="${DB:-tt-data}"
# wrangler: por defecto el del monorepo (apps/api). En otro despliegue (VPS) se
# apunta con TTS_WRANGLER_CWD (dir con wrangler.toml + node_modules) y, si hace
# falta, TTS_WRANGLER (ruta al binario, relativa a ese dir o absoluta).
WRANGLER_CWD="${TTS_WRANGLER_CWD:-../apps/api}"
WRANGLER_BIN="${TTS_WRANGLER:-node_modules/.bin/wrangler}"
# La API de Cloudflare resuelve IPv6 primero; si el IPv6 de la red está roto (o
# parpadea), el fetch de Node (undici, que usa wrangler) falla con "fetch failed".
# Forzamos IPv4 como en deploy.sh para que las consultas a la D1 sean fiables.
export NODE_OPTIONS="--dns-result-order=ipv4first${NODE_OPTIONS:+ $NODE_OPTIONS}"
# Sufijo de temporada (2026-2027 → 2627) para construir los competition_id.
# Se deriva de SEASON, que los scripts fijan ANTES de sourcear este fichero. El
# `${SEASON:-2026-2027}` intermedio evita que `set -u` pete si se sourea suelto.
_season_for_short="${SEASON:-2026-2027}"
SEASON_SHORT="${SEASON_SHORT:-${_season_for_short:2:2}${_season_for_short:7:2}}"

# d1_json "<SQL>": ejecuta una consulta --json contra la D1 con reintentos y
# emite el JSON por stdout. wrangler cae a veces con "fetch failed" por cortes de
# red; reintentamos (como deploy.sh). Si agota los intentos, muestra el error
# REAL de wrangler por stderr (en vez de tragárselo) y devuelve !=0.
d1_json() {
  local sql="$1" out rc n=1 max=3 err
  err="$(mktemp)"
  while :; do
    out="$( cd "$WRANGLER_CWD" && "$WRANGLER_BIN" d1 execute "$DB" \
            --remote --json --command "$sql" 2>"$err" )"
    rc=$?
    if [ "$rc" -eq 0 ] && [ -n "$out" ]; then
      rm -f "$err"; printf '%s' "$out"; return 0
    fi
    if [ "$n" -ge "$max" ]; then
      echo "    ✗ wrangler/D1 falló tras ${max} intentos:" >&2
      sed 's/^/      /' "$err" >&2 2>/dev/null
      rm -f "$err"; return 1
    fi
    n=$((n + 1)); sleep 3
  done
}

# pending_groups <competition_id>: devuelve (por stdout, separados por comas) los
# group_id de esa competición con encuentros VENCIDOS sin resultado (fecha pasada y
# aún 'scheduled'). Vacío si no hay. Sirve para recargar solo lo pendiente.
pending_groups() {
  local comp="$1"
  d1_json "SELECT DISTINCT group_id AS g FROM encounter
           WHERE competition_id='${comp}' AND status='scheduled'
             AND date IS NOT NULL AND date(date) < date('now')
           ORDER BY group_id;" \
    | "$PY" -c "import json,sys
try:
    r=json.load(sys.stdin)[0]['results']
except Exception:
    sys.exit(0)
print(','.join(x['g'] for x in r if x.get('g')))"
}

_hr() { printf '─%.0s' {1..64}; echo; }

run_and_load() {
  local label="$1"; shift
  local marker; marker="$(mktemp)"
  echo "▶ ${label}"
  # Scrapeo: filtramos a lo útil (resumen + avisos + errores).
  "$@" 2>&1 | sed 's/\x1b\[[0-9;]*m//g' | grep -E \
    "Grupos|Equipos|Jornadas|Encuentros|Partidos|individuales|Errores:|•|fuera de temporada|SeasonMismatch|❌|Ediciones|Meses|Categorías|categoría|Filas parseadas|Jugadores|Escribiendo" \
    | sed 's/^ *//; s/^/    /'
  # ¿Se generó un .sql nuevo (más reciente que el marcador)?
  local sql
  sql="$(find output/sql -maxdepth 1 -name 'load_*.sql' -newer "$marker" -printf '%T@ %p\n' 2>/dev/null \
         | sort -nr | head -1 | cut -d' ' -f2-)"
  rm -f "$marker"
  if [ -n "$sql" ]; then
    local n; n="$(grep -c 'INSERT INTO' "$sql" 2>/dev/null || echo 0)"
    echo "    → cargando $(basename "$sql") (${n} statements)"
    "$PY" d1/load_chunks.py "$sql" --db "$DB" 2>&1 \
      | grep -E "Filas escritas|🛑|❌|falló|cuota" | sed 's/^ *//; s/^/    ↳ /'
  else
    echo "    → sin cambios que cargar"
  fi
  echo
}

# ANALYZE una sola vez al final (refresca sqlite_stat1; ver design/PETICION-A-TT-SCRAPER.md).
analyze() {
  echo "🔎 ANALYZE (${DB})…"
  d1_json "ANALYZE;" \
    | "$PY" -c "import json,sys
try:
    m=json.load(sys.stdin)[0].get('meta',{})
    print(f\"    ↳ ok (leídas {m.get('rows_read')}, escritas {m.get('rows_written')})\")
except Exception:
    print('    ↳ (no se pudo leer el resultado del ANALYZE)')"
}

# report_pending <competition_id...>:
#   lista los encuentros cuya FECHA YA PASÓ pero siguen en 'scheduled' (la FCTT/RFETM
#   aún no ha publicado el resultado, o está aplazado). Sirve para saber qué grupos
#   hay que volver a cargar más adelante. Lee el estado real de la D1 (refleja la web
#   aunque un grupo se haya saltado por hash en esta pasada).
report_pending() {
  [ "$#" -gt 0 ] || return 0
  local in
  in="$(printf "'%s'," "$@")"; in="${in%,}"
  echo "🕓 Encuentros con fecha pasada y aún SIN resultado (re-lanzar más tarde):"
  d1_json "
      SELECT competition_id AS comp, group_id AS grp, matchday_number AS j,
             team_local_name AS loc, team_visitor_name AS vis, date
      FROM encounter
      WHERE competition_id IN (${in})
        AND status='scheduled' AND date IS NOT NULL AND date(date) < date('now')
      ORDER BY date, competition_id, group_id;" \
    | "$PY" -c "import json,sys
try:
    r=json.load(sys.stdin)[0]['results']
except Exception:
    print('    ↳ (no se pudo consultar la D1)'); sys.exit(0)
if not r:
    print('    ✅ ninguno — todos los encuentros disputados tienen resultado.'); sys.exit(0)
LIMIT=60
for x in r[:LIMIT]:
    d=(x.get('date') or '')[8:10]+'/'+(x.get('date') or '')[5:7]
    print(f\"    · {x['comp']:<11} {x['grp']:<16} J{x['j']:<3} {d}  {x['loc']} vs {x['vis']}\")
if len(r)>LIMIT:
    print(f'    · … y {len(r)-LIMIT} más')
grp={(x['comp'],x['grp']) for x in r}
print(f'    → {len(r)} pendiente(s) en {len(grp)} grupo(s). Vuelve a lanzar la carga cuando se publiquen.')"
}

# report_integrity <competition_id...>:
#   chequeo de COHERENCIA de la BD (solo SQL, sin tocar la web). Detecta los
#   fantasmas que deja una carga solo-upsert y que la reconciliación por grupo
#   (FcttScraper._reconcile / RfetmScraper._reconcile_*) debería haber limpiado; si aparece algo aquí, la
#   reconciliación se ha saltado ese grupo (ver avisos "reconciliación omitida")
#   o el grupo no se ha recargado desde el cambio (--force sobre ese grupo):
#     · INVERSIÓN DE CAMPO: encuentro 'scheduled' cuyo inverso (misma jornada,
#       local↔visitante) ya está jugado.
#     · EQUIPO SIN ENCUENTROS (0 jugados y ausente del calendario) en un grupo
#       que sí tiene: retirado (p.ej. CTT VILABLAREIX B en rtg-tercera).
#     · ACTA EN NO JUGADO: individuales de un encuentro que ya no está jugado
#       (equipo retirado: la federación anula sus encuentros). La carga los borra
#       desde dic-2026 (D1Client._prune_individuals) al recargar ese grupo.
#     · POSICIÓN DUPLICADA en la clasificación: fila vieja de un equipo RENOMBRADO
#       (el id es slug del nombre: "CTT COLLBATO" → "CTT COLLBATO LA CASSOLA").
report_integrity() {
  [ "$#" -gt 0 ] || return 0
  local in
  in="$(printf "'%s'," "$@")"; in="${in%,}"
  echo "🧪 Coherencia de la BD (fantasmas de equipos retirados/renombrados o campo invertido):"
  d1_json "
      SELECT 'campo invertido' AS kind, a.competition_id AS comp, a.group_id AS grp,
             'J'||a.matchday_number||' '||a.team_local_name||' vs '||a.team_visitor_name AS what
      FROM encounter a JOIN encounter b
        ON b.competition_id=a.competition_id AND b.group_id=a.group_id
       AND b.matchday_number=a.matchday_number
       AND b.team_local_id=a.team_visitor_id AND b.team_visitor_id=a.team_local_id
      WHERE a.competition_id IN (${in}) AND a.status='scheduled' AND b.status='completed'
      UNION ALL
      SELECT 'equipo sin encuentros', t.competition_id, t.group_id,
             t.name||' (pos '||IFNULL(t.position,'-')||', jugados '||IFNULL(t.played,0)||')'
      FROM team t
      WHERE t.competition_id IN (${in}) AND IFNULL(t.played,0)=0
        AND EXISTS (SELECT 1 FROM encounter e WHERE e.competition_id=t.competition_id
                    AND e.group_id=t.group_id)
        AND NOT EXISTS (SELECT 1 FROM encounter e WHERE e.competition_id=t.competition_id
                    AND e.group_id=t.group_id
                    AND (upper(e.team_local_name)=upper(t.name)
                         OR upper(e.team_visitor_name)=upper(t.name)))
      UNION ALL
      SELECT 'acta en no jugado', e.competition_id, e.group_id,
             'J'||e.matchday_number||' '||e.team_local_name||' vs '||e.team_visitor_name
      FROM encounter e
      WHERE e.competition_id IN (${in}) AND IFNULL(e.status,'')<>'completed'
        AND EXISTS (SELECT 1 FROM individual_match im
                    WHERE im.competition_id=e.competition_id AND im.encounter_id=e.id)
      UNION ALL
      SELECT 'posición duplicada', competition_id, group_id,
             'pos '||position||': '||group_concat(name, ' / ')
      FROM team WHERE competition_id IN (${in}) AND position IS NOT NULL
      GROUP BY competition_id, group_id, position HAVING COUNT(*)>1
      ORDER BY 1, 2, 3;" \
    | "$PY" -c "import json,sys
try:
    r=json.load(sys.stdin)[0]['results']
except Exception:
    print('    ↳ (no se pudo consultar la D1)'); sys.exit(0)
if not r:
    print('    ✅ sin incidencias.'); sys.exit(0)
for x in r[:60]:
    print(f\"    · {x['kind']:<22} {x['comp']:<11} {x['grp']:<16} {x['what']}\")
if len(r)>60:
    print(f'    · … y {len(r)-60} más')
grp=sorted({(x['comp'],x['grp']) for x in r})
print(f'    → {len(r)} incidencia(s) en {len(grp)} grupo(s). Recarga esos grupos con --force')
print('      (la reconciliación borra lo que ya no está en la web) o audita con scripts/detect_orphans.py.')"
}

# report_no_individuals <competition_id...>:
#   JORNADAS con encuentros jugados en las que NINGUNO tiene partidos individuales.
#   Es la huella de un parser de actas roto: en nov-2026 la RFETM pasó a la clase
#   `table-bordered` (el parser buscaba `table-borderer`) y las últimas jornadas se
#   cargaron sin individuales, mientras las antiguas conservaban los suyos (por eso
#   se mira por jornada y no por grupo). Tampoco se mira por encuentro, para no
#   avisar de las incomparecencias (resultado sin acta), que son legítimas.
#   Solo para competiciones que SÍ cargan actas (hoy RFETM; las territoriales FCTT
#   aún no las cargan).
report_no_individuals() {
  [ "$#" -gt 0 ] || return 0
  local in
  in="$(printf "'%s'," "$@")"; in="${in%,}"
  echo "🧾 Jornadas con encuentros jugados y SIN ningún partido individual (¿parser roto?):"
  d1_json "
      SELECT e.competition_id AS comp, e.group_id AS grp, e.matchday_number AS j,
             COUNT(*) AS jugados
      FROM encounter e
      WHERE e.competition_id IN (${in}) AND e.status='completed'
        AND IFNULL(e.score_local,0)+IFNULL(e.score_visitor,0) > 0
      GROUP BY e.competition_id, e.group_id, e.matchday_number
      HAVING SUM(EXISTS (SELECT 1 FROM individual_match im
                         WHERE im.competition_id=e.competition_id
                           AND im.encounter_id=e.id)) = 0
      ORDER BY 1, 2, 3;" \
    | "$PY" -c "import json,sys
try:
    r=json.load(sys.stdin)[0]['results']
except Exception:
    print('    ↳ (no se pudo consultar la D1)'); sys.exit(0)
if not r:
    print('    ✅ todas las jornadas jugadas tienen actas individuales.'); sys.exit(0)
for x in r[:60]:
    print(f\"    · {x['comp']:<11} {x['grp']:<16} J{x['j']:<3} {x['jugados']} jugados, 0 individuales\")
if len(r)>60:
    print(f'    · … y {len(r)-60} más')
grp={(x['comp'],x['grp']) for x in r}
print(f'    → {len(r)} jornada(s) en {len(grp)} grupo(s). Revisa el parser de actas y recarga con --force.')"
}
