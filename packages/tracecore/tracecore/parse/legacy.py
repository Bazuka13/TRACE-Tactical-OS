# tracecore/parse/legacy.py
"""Adapter: v2 match store -> the original data/ticks format used by features.py,
labels.py, the baseline models and the replay server. Lets the existing pipeline run
unchanged on top of parser v2 until those parts are rewritten."""
import numpy as np
import pandas as pd

from tracecore.config import TICKS, AUX, TICK_RATE
from tracecore.maps import world_to_norm, units_to_norm
from tracecore.ingest import weapon_rating, add_team_power

LEGACY_SMOKE_SECONDS = 18  # the original pipeline assumed fixed-length smokes


def to_legacy(md):
    """Returns (ticks_df, smokes_df, hurt_df, rounds_df) in the original formats."""
    fr, rounds = md.tables['frames'], md.tables['rounds']
    map_name = md.meta['map_name']
    roster = md.tables['roster'].set_index('slot')

    plant = rounds.set_index('round_num').plant_tick
    planted = fr.round_num.map(plant)
    px, py = world_to_norm(fr.x, fr.y, map_name)
    df = pd.DataFrame({
        'round_num': fr.round_num.to_numpy(),
        'tick': fr.tick.to_numpy(),
        'slot': fr.slot.to_numpy(),
        'game': 'cs2',
        'match_id': md.match_id,
        'map_name': map_name,
        'round_clock_s': fr.round_clock_s.to_numpy(float),
        'player_id': fr.slot.map(roster.steamid).astype('int64').to_numpy(),
        'team': fr.side.astype(int).to_numpy(),
        'pos_x': np.asarray(px), 'pos_y': np.asarray(py),
        'yaw': ((-fr.yaw) % 360).to_numpy(),
        'hp_pct': (fr.health / 100).clip(0, 1).to_numpy(),
        'armor_pct': (fr.armor / 100).clip(0, 1).to_numpy(),
        'weapon_dps': fr.weapon.map(weapon_rating).to_numpy(),
        'is_alive': fr.is_alive.astype(bool).to_numpy(),
        'cash': fr.money.to_numpy(float),
        'bomb_planted': ((fr.tick >= planted) & planted.notna()).astype(int).to_numpy(),
        'round_winner': fr.round_num.map(rounds.set_index('round_num').winner_side).astype(int).to_numpy(),
        'filled': fr['filled'].to_numpy(bool),
    })
    # team power is computed on the players actually present in each frame, then carried
    # forward into gap-filled rows, exactly like the original ingest.
    real = add_team_power(df[~df.filled])
    df['team_power_idx'] = np.nan
    df.loc[~df.filled, 'team_power_idx'] = real.team_power_idx.to_numpy()
    df = df.sort_values(['round_num', 'tick', 'slot']).reset_index(drop=True)
    g = df.groupby(['round_num', 'slot']).team_power_idx
    df['team_power_idx'] = g.ffill()
    df['team_power_idx'] = df.groupby(['round_num', 'slot']).team_power_idx.bfill()
    df = df.drop(columns=['filled'])

    gr = md.tables['grenades']
    sm = gr[gr.type == 'smoke'] if len(gr) else gr
    if len(sm):
        sx, sy = world_to_norm(sm.x, sm.y, map_name)
        smokes = pd.DataFrame({'tick_start': sm.tick.to_numpy(),
                               'tick_end': sm.tick.to_numpy() + LEGACY_SMOKE_SECONDS * TICK_RATE,
                               'x': np.asarray(sx), 'y': np.asarray(sy),
                               'r': units_to_norm(144, map_name)})
    else:
        smokes = pd.DataFrame(columns=['tick_start', 'tick_end', 'x', 'y', 'r'])

    dmg = md.tables['damage']
    if len(dmg):
        h = dmg.dropna(subset=['attacker_slot', 'victim_slot'])
        hurt = pd.DataFrame({'tick': h.tick.to_numpy(), 'att_slot': h.attacker_slot.astype(int).to_numpy(),
                             'vic_slot': h.victim_slot.astype(int).to_numpy(), 'dmg_health': h.dmg_health.to_numpy()})
    else:
        hurt = pd.DataFrame(columns=['tick', 'att_slot', 'vic_slot', 'dmg_health'])

    r = pd.DataFrame({'start_tick': rounds.start_tick, 'end_tick': rounds.end_tick,
                      'winner': np.where(rounds.winner_side == 0, 'T', 'CT'),
                      'winner_team': rounds.winner_side.astype(float), 'round_num': rounds.round_num,
                      'plant_tick': rounds.plant_tick.astype('Float64').astype(float)})
    return df, smokes, hurt, r


def write_legacy(md):
    ticks, smokes, hurt, rounds = to_legacy(md)
    mid = md.match_id
    ticks.to_parquet(TICKS / (mid + '.parquet'))
    smokes.to_parquet(AUX / (mid + '_smokes.parquet'))
    hurt.to_parquet(AUX / (mid + '_hurt.parquet'))
    rounds.to_parquet(AUX / (mid + '_rounds.parquet'))
    return ticks
