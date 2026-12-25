# tracecore/analytics/reference.py
"""Check computed stats against the game's own scoreboard (the store's `scoreboard` table).

The scoreboard is cumulative; the value after the last round is the match total and the
difference between consecutive snapshots is the per-round value.
"""
import pandas as pd

# computed column (players / player_rounds) -> scoreboard counter
PAIRS = {
    'kills_sb': 'kills_total',
    'deaths_sb': 'deaths_total',
    'assists': 'assists_total',
    'hs_kills': 'headshot_kills_total',
    'damage': 'damage_total',
    'utility_damage': 'utility_damage_total',
    'enemies_flashed': 'enemies_flashed_total',
    'k3': '3k_rounds_total',
    'k4': '4k_rounds_total',
    'k5': 'ace_rounds_total',
}


def scoreboard_kills(df):
    """The scoreboard's kills are enemy kills: team kills and suicides (bomb, fall, own molotov) take
    nothing away (checked on 17 matches, logbook entry 017)."""
    return df.kills


# Game builds up to 14107 leave bomb-explosion deaths off the scoreboard; from 14117 on they count
# (220 matches: the split by build is clean, logbook entry 019).
BOMB_DEATHS_COUNT_FROM = 14110


def scoreboard_deaths(df, patch=None):
    """TRACE counts every death; older game builds did not put dying to the bomb on the scoreboard."""
    if patch is not None and 'bomb_deaths' in df and int(patch) < BOMB_DEATHS_COUNT_FROM:
        return df.deaths - df.bomb_deaths
    return df.deaths


def patch_of(meta):
    try:
        return int((meta or {}).get('header', {}).get('patch_version'))
    except (TypeError, ValueError):
        return None


def match_totals(scoreboard):
    """Scoreboard counters over the recorded rounds: final snapshot minus the round-0 baseline."""
    if scoreboard is None or scoreboard.empty:
        return pd.DataFrame()
    num = [c for c in scoreboard.columns if c not in ('round_num', 'slot', 'tick')]
    final = scoreboard[scoreboard.round_num == scoreboard.round_num.max()].set_index('slot')[num].astype(float)
    base = scoreboard[scoreboard.round_num == 0].set_index('slot')[num].astype(float)
    return final.sub(base.reindex(final.index).fillna(0), fill_value=0)


def round_values(scoreboard):
    """Per-round scoreboard values (difference between consecutive snapshots)."""
    num = [c for c in scoreboard.columns if c not in ('round_num', 'slot', 'tick')]
    s = scoreboard.sort_values(['slot', 'round_num'])
    d = s.groupby('slot')[num].diff()
    out = pd.concat([s[['round_num', 'slot']], d], axis=1)
    return out[out.round_num > 0].dropna(subset=num, how='all').reset_index(drop=True)


def compare(players, scoreboard, patch=None):
    """One row per (player, stat): computed, scoreboard, diff. Empty if the store has no scoreboard.
    `patch` is the demo's game build (meta header `patch_version`; see `patch_of`)."""
    if scoreboard is None or scoreboard.empty:
        return pd.DataFrame(columns=['slot', 'name', 'stat', 'computed', 'scoreboard', 'diff'])
    final = match_totals(scoreboard)
    p = players.set_index('slot').copy()
    p['kills_sb'] = scoreboard_kills(p)
    p['deaths_sb'] = scoreboard_deaths(p, patch)
    rows = []
    for col, ref in PAIRS.items():
        if ref not in final or col not in p:
            continue
        for slot in p.index:
            c = float(p.at[slot, col])
            r = final[ref].get(slot)
            r = float(r) if pd.notna(r) else None
            rows.append((int(slot), p.at[slot, 'name'], col, c, r, None if r is None else round(c - r, 3)))
    return pd.DataFrame(rows, columns=['slot', 'name', 'stat', 'computed', 'scoreboard', 'diff'])


def summary(cmp):
    """Per stat: players compared, exact matches, total absolute difference."""
    if cmp.empty:
        return pd.DataFrame(columns=['stat', 'players', 'exact', 'abs_diff'])
    c = cmp.dropna(subset=['diff'])
    g = c.groupby('stat', sort=False)
    return pd.DataFrame({'players': g.size(), 'exact': g['diff'].apply(lambda s: int((s.abs() < 0.5).sum())),
                         'abs_diff': g['diff'].apply(lambda s: float(s.abs().sum()))}).reset_index()
