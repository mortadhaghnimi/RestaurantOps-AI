from restaurantops.events.state_machine import TableStateMachine
from restaurantops.events.types import TableStatus


def test_occupancy_hysteresis_and_turnover():
    sm = TableStateMachine(
        table_id="T1",
        label="Table 1",
        capacity=2,
        occupied_confirm_frames=3,
        vacant_confirm_frames=3,
        cleaning_candidate_idle_seconds=5,
        min_dwell_seconds_for_turnover=10,
    )
    t = 1000.0
    # Warm up occupy confirm
    for i in range(3):
        state, events = sm.update(t + i, [1])
    assert state.status == TableStatus.OCCUPIED
    assert any(e.event_type == "table_occupied" for e in events)

    # Remain occupied for dwell
    for i in range(15):
        sm.update(t + 10 + i, [1])

    # Vacate
    events_all = []
    for i in range(3):
        state, events = sm.update(t + 30 + i, [])
        events_all.extend(events)
    assert state.status == TableStatus.VACANT
    assert any(e.event_type == "table_vacant" for e in events_all)
    assert any(e.event_type == "table_turnover" for e in events_all)

    # Cleaning candidate after idle
    state, events = sm.update(t + 40, [])
    assert state.status == TableStatus.CLEANING_CANDIDATE
    assert events[0].evidence.value == "inferred"
    assert events[0].event_type == "cleaning_candidate"


def test_short_dwell_skips_turnover():
    sm = TableStateMachine(
        table_id="T2",
        label="Table 2",
        capacity=2,
        occupied_confirm_frames=1,
        vacant_confirm_frames=1,
        min_dwell_seconds_for_turnover=60,
    )
    sm.update(0.0, [9])
    state, events = sm.update(5.0, [])
    assert state.status == TableStatus.VACANT
    assert not any(e.event_type == "table_turnover" for e in events)
