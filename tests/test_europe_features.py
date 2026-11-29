import numpy as np
import pandas as pd

from fpl_engine.features.europe import FEATURES, add_europe_features

T = lambda s: pd.Timestamp(s, tz="UTC")


def frame():
    # two PL fixtures for club 1 (player 10) in 2024-25 and one in 2019-20 (no European data that season)
    return pd.DataFrame({
        "player_id": [10, 10, 10], "fixture_id": [1, 2, 3], "team_id": [1, 1, 1],
        "season": ["2024-25", "2024-25", "2019-20"],
        "kickoff_time": [T("2024-10-05 14:00"), T("2024-10-26 14:00"), T("2019-10-05 14:00")],
        "deadline": [T("2024-10-04 17:30"), T("2024-10-25 17:30"), T("2019-10-04 17:30")]})


def europe():
    club_fx = pd.DataFrame({
        "match_id": ["a", "b"], "season": ["2024-25", "2024-25"], "competition": ["UCL", "UCL"],
        "kickoff": [T("2024-10-02 19:00"), T("2024-10-24 19:00")], "status": ["finished", "finished"],
        "team_id": [1, 1]})
    apps = pd.DataFrame({"match_id": ["a", "b"], "player_pa": ["x", "x"], "team_pa": ["p", "p"],
                         "minutes": [90.0, 75.0], "season": ["2024-25", "2024-25"],
                         "kickoff": [T("2024-10-02 19:00"), T("2024-10-24 19:00")], "team_id": [1, 1],
                         "player_id": [10, 10]})
    return club_fx, apps


def test_minutes_before_deadline_count_and_schedule_is_known():
    f = add_europe_features(frame(), *europe())
    r = f.iloc[0]
    assert r.team_in_europe == 1 and r.eu_mins_prev == 90 and r.eu_started_prev == 1
    assert np.isclose(r.eu_prev_days, 2.79, atol=0.01)       # Wed 19:00 -> Sat 14:00
    assert r.eu_next_days == 14                                # next tie is 19 days later -> capped
    assert f.iloc[1].eu_mins_14d == 75


def test_tie_after_deadline_is_not_used():
    club_fx, apps = europe()
    # move tie b to after fixture 2's deadline (but before its kickoff): the schedule is known, the minutes are not
    club_fx.loc[1, "kickoff"] = apps.loc[1, "kickoff"] = T("2024-10-25 19:00")
    r = add_europe_features(frame(), club_fx, apps).iloc[1]
    assert r.eu_mins_prev == 0 and r.eu_mins_14d == 0
    assert np.isclose(r.eu_prev_days, 0.79, atol=0.01)


def test_seasons_without_european_data_are_unknown_not_zero():
    r = add_europe_features(frame(), *europe()).iloc[2]
    assert r[FEATURES].isna().all()
