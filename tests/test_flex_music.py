"""The reference files are the robot's own command logs of two takes played on 2026-12-17."""

import asyncio
import json
import pathlib
from unittest import mock

import pytest

from flex_music import player
from flex_music.planner import TAKES, plan

DATA = pathlib.Path(__file__).parent / "data"


class FakeFlex:
    """Records what the player sends, in the shape of the robot's log."""

    def __init__(self, channels=8, tips=(), fail_at=None):
        self.log, self.calls, self.fail_at = [], [], fail_at
        self.run_id = None
        self.right = mock.Mock(channels=channels, pipette_id="P")
        self.right.get_mounted_tips.return_value = list(tips)
        self.right.move_to_position = self._move_to_position

    async def _move_to_position(self, x, y, z):
        self.log.append(["moveToCoordinates", {"forceDirect": False, "coordinates": {"x": x, "y": y, "z": z}}])

    async def send_command(self, name, params, wait=True, timeout=None):
        if self.fail_at == len(self.log):
            raise asyncio.CancelledError
        assert params.get("pipetteId", "P") == "P"
        self.log.append([name, {k: v for k, v in params.items() if k != "pipetteId"}])
        self.calls.append(wait)

    async def connect(self): pass
    async def disconnect(self): self.calls.append("disconnect")
    async def stop(self): self.calls.append("stop")
    async def cancel_run(self): self.calls.append("cancel_run")

    async def create_run(self): self.run_id = "R"
    async def initialize(self): self.log.append(["loadPipette", {"pipetteName": "p50_multi_flex", "mount": "right"}])
    async def home(self): self.log.append(["home", {}])
    async def set_rail_lights(self, on): self.log.append(["setRailLights", {"on": on}])


def run(take, fake):
    z0, _, items = plan(take)
    with mock.patch.object(player, "Flex", return_value=fake), \
            mock.patch.object(player.asyncio, "sleep", mock.AsyncMock()), \
            mock.patch.object(player, "dismiss_run"):
        asyncio.run(player.play_take("robot", take, z0, items))


@pytest.mark.parametrize("take", list(TAKES))
def test_sends_exactly_what_the_robot_played(take):
    fake = FakeFlex()
    run(take, fake)
    assert fake.log == json.loads((DATA / f"{take}.json").read_text())
    # everything is queued except the last command, then the robot homes and is released
    assert set(fake.calls[:-2]) == {False} and fake.calls[-2:] == [True, "stop"]


@pytest.mark.parametrize("fake", [FakeFlex(channels=1), FakeFlex(tips=["tip"])])
def test_wrong_setup_never_moves(fake):
    with pytest.raises(RuntimeError):
        run("silent", fake)
    assert [name for name, _ in fake.log] == ["loadPipette"]
    assert fake.calls == ["cancel_run", "disconnect"]


def test_interrupt_releases_without_homing():
    fake = FakeFlex(fail_at=10)
    with pytest.raises(asyncio.CancelledError):
        run("silent", fake)
    assert fake.calls[-2:] == ["cancel_run", "disconnect"] and "stop" not in fake.calls


@pytest.mark.parametrize("item", [
    ("z", "too low", 90.0, 20.0, 1.0, (64.0, 80.0)),
    ("z", "too fast", 135.0, 41.0, 1.0, (64.0, 80.0)),
    ("move", "off the deck", 400.0, 200.0, 135.0, 100.0, 2.0, {"x": 90.0, "y": 90.0}, 800.0),
    ("move", "too fast", 200.0, 200.0, 135.0, 190.0, 2.0, {"x": 135.0, "y": 90.0}, 800.0),
])
def test_unsafe_items_are_refused(item):
    with pytest.raises(ValueError):
        player.check_items([item])


@pytest.mark.parametrize("take", list(TAKES))
def test_preview_writes_a_wav(take, tmp_path):
    from flex_music.preview import render_take
    z0, _, items = plan(take)
    render_take(take, z0, items, str(tmp_path / "out.wav"))
    assert (tmp_path / "out.wav").stat().st_size > 1_000_000


@pytest.mark.parametrize("take", list(TAKES))
def test_plays_through_the_real_pylabrobot_flex(take):
    """Only the robot server is mocked here, so this follows PyLabRobot's own API."""
    from pylabrobot.opentrons.flex.tests.mock_utils import make_api, make_flex
    api = make_api(pipette=("p50_multi_flex", 8, 1.0, 50.0))
    api.submit_command.side_effect = [f"c{i}" for i in range(500)]
    flex = make_flex(api=api)
    run(take, flex)
    sent = [(c.args[1], {k: v for k, v in c.args[2].items() if k != "pipetteId"})
            for c in api.submit_command.await_args_list]
    played = [tuple(x) for x in json.loads((DATA / f"{take}.json").read_text())]
    start = next(i for i, (name, _) in enumerate(played) if name == "moveToCoordinates")
    first = next(i for i, (name, _) in enumerate(sent) if name == "moveToCoordinates")
    # the move to the start position: same target, but it also states a travel height
    assert sent[first][1]["coordinates"] == played[start][1]["coordinates"]
    assert not sent[first][1].get("forceDirect") and sent[first][1]["minimumZHeight"] > 100
    music = played[start + 1:]
    assert sent[first + 1:first + 1 + len(music)] == music
    assert sent[-1][0] == "home"
    assert flex.run_id is None and flex.right is None      # released
