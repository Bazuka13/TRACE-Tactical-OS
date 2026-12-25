# tracecore/parse/validate.py
"""Data-quality checks for a parsed match. Errors mean the match must not be used;
warnings are recorded for review but the match stays usable."""
import numpy as np

from tracecore.config import STEP, TICK_RATE
from tracecore.maps import MAP_DATA, world_to_norm


def validate_match(md):
    t = md.tables
    fr, rounds = t['frames'], t['rounds']
    errors, warnings, stats = [], [], {}

    def check(cond, msg, level='error'):
        if not cond:
            (errors if level == 'error' else warnings).append(msg)

    # frames
    per_frame = fr.groupby(['round_num', 'tick']).size()
    stats['frames'] = int(len(per_frame))
    stats['full_frame_ratio'] = round(float(per_frame.eq(10).mean()), 4)
    check(stats['full_frame_ratio'] > 0.99, 'frames missing players (%.3f complete)' % stats['full_frame_ratio'])
    step = fr.sort_values('tick').groupby(['round_num', 'slot']).tick.diff().dropna()
    check(bool((step == STEP).all()), 'frame ticks are not evenly spaced')
    check(bool(np.isfinite(fr[['x', 'y', 'z', 'yaw']].to_numpy(float)).all()), 'non-finite positions or angles')
    check(bool(fr.health.between(0, 100).all()), 'health outside 0..100')
    check(bool(fr.armor.between(0, 100).all()), 'armor outside 0..100')
    stats['filled_ratio'] = round(float(fr['filled'].mean()), 4)
    check(stats['filled_ratio'] < 0.02, 'more than 2%% of player-frames were gap-filled (%.3f)' % stats['filled_ratio'], 'warning')
    map_name = md.meta.get('map_name')
    if map_name in MAP_DATA:
        px, py = world_to_norm(fr.x, fr.y, map_name)
        inside = ((px > -0.02) & (px < 1.02) & (py > -0.02) & (py < 1.02)).mean()
        stats['inside_radar_ratio'] = round(float(inside), 4)
        check(inside > 0.99, 'positions fall outside the radar (%.3f inside); wrong map metadata?' % inside)
    else:
        warnings.append('map %s has no radar metadata yet' % map_name)
    stats['spotted_ratio'] = round(float((fr.spotted_by > 0).mean()), 4)

    # rounds
    stats['rounds'] = int(len(rounds))
    check(len(rounds) > 0, 'no rounds')
    check(len(rounds) >= 16, 'only %d rounds (incomplete match?)' % len(rounds), 'warning')
    check(bool(rounds.round_num.diff().dropna().eq(1).all()), 'round numbers not consecutive')
    check(bool((rounds.end_tick > rounds.start_tick).all()), 'round ends before it starts')
    score = md.meta.get('final_score', {})
    top = max(score.values()) if score else 0
    check(top >= 13, 'no team reached 13 rounds (final score %s)' % score, 'warning')
    sides = rounds[['t_team_id', 'ct_team_id']]
    check(bool(sides.notna().all().all() and (sides.t_team_id != sides.ct_team_id).all()),
          'could not tell which team was on which side in some rounds')

    # kills vs frames: the victim must be dead in the first frame at/after the kill
    kills = t.get('kills')
    if kills is not None and len(kills):
        stats['kills'] = int(len(kills))
        k = kills.dropna(subset=['victim_slot'])
        alive = fr.set_index(['round_num', 'tick', 'slot']).is_alive
        ticks_by_round = fr.groupby('round_num').tick.unique()
        matched = after_last = 0
        for row in k.itertuples():
            tk = np.sort(ticks_by_round.get(row.round_num, np.array([])))
            j = np.searchsorted(tk, row.tick, side='left')
            if j >= len(tk):
                after_last += 1  # kill ended the round after the last frame was taken
                continue
            matched += not bool(alive.get((row.round_num, int(tk[j]), int(row.victim_slot)), True))
        checkable = len(k) - after_last
        stats['kills_after_last_frame'] = int(after_last)
        stats['kill_frame_agreement'] = round(matched / checkable, 4) if checkable else 1.0
        check(stats['kill_frame_agreement'] >= 0.97,
              'only %.1f%% of kills show the victim dead in the next frame' % (100 * stats['kill_frame_agreement']),
              'warning')
    else:
        warnings.append('no kill events')

    # utility
    util = t.get('utility')
    if util is not None and len(util):
        est = int(util.end_estimated.sum())
        stats['utility_areas'] = int(len(util))
        stats['utility_end_estimated'] = est
        dur = (util.end_tick - util.start_tick) / TICK_RATE
        smokes = dur[util.type == 'smoke']
        if len(smokes):
            stats['smoke_duration_median_s'] = round(float(smokes.median()), 2)
    for name in ('damage', 'shots', 'grenades', 'flashes', 'bomb', 'purchases'):
        df = t.get(name)
        stats[name] = 0 if df is None else int(len(df))
    check(stats.get('purchases', 0) > 0, 'no purchases recorded', 'warning')

    return {'ok': not errors, 'errors': errors, 'warnings': warnings, 'stats': stats}
