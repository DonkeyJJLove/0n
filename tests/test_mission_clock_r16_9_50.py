"""Clock rollback must not halt a live phase or extend its fixed deadline."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from lion_studio import help_mission as hm

BASE=datetime(2026,10,27,tzinfo=timezone.utc)

class MissionClockTests(unittest.TestCase):
    def clock(self,wall=None,tick=100.0):
        current=[wall or BASE];ticks=[tick]
        class ControlledDateTime(datetime):
            @classmethod
            def now(cls,tz=None):return current[0]
        a=patch.object(hm,'datetime',ControlledDateTime);b=patch.object(hm,'monotonic',side_effect=lambda:ticks[0])
        a.start();b.start();self.addCleanup(a.stop);self.addCleanup(b.stop)
        return hm._forward_only_clock(),current,ticks

    def parsed(self,now):return datetime.fromisoformat(now().replace('Z','+00:00'))

    def guard(self,now,*,activated=BASE,deadline=BASE+timedelta(seconds=600)):
        value=object.__new__(hm.HelpMission);value.now=now
        program={'binding':{'deadline_unix':deadline.timestamp(),'budget':{'max_seconds':600}}}
        value._bound=lambda *a:({'activated_at':activated.isoformat()},program)
        return value,program

    def test_in_process_wall_clock_rollback_uses_elapsed_monotonic_progress(self):
        now,wall,ticks=self.clock();self.assertEqual(self.parsed(now),BASE)
        wall[0]-=timedelta(seconds=30);ticks[0]+=2
        self.assertEqual(self.parsed(now),BASE+timedelta(seconds=2))

    def test_forward_wall_jump_is_never_hidden_by_monotonic_clock(self):
        now,wall,ticks=self.clock();wall[0]+=timedelta(hours=1);ticks[0]+=.1
        self.assertEqual(self.parsed(now),wall[0])

    def test_fixed_deadline_expires_after_original_duration_despite_rollback(self):
        now,wall,ticks=self.clock();value,program=self.guard(now)
        wall[0]-=timedelta(hours=1);ticks[0]+=599
        self.assertIs(value._guard(None,'clock-private',1),program)
        ticks[0]+=2
        with self.assertRaisesRegex(hm.HelpMissionError,'TIME_BUDGET_EXHAUSTED'):value._guard(None,'clock-private',1)
        self.assertEqual(program['binding']['deadline_unix'],(BASE+timedelta(seconds=600)).timestamp())

    def test_forward_jump_expires_absolute_deadline_immediately(self):
        now,wall,ticks=self.clock();value,_=self.guard(now)
        wall[0]+=timedelta(seconds=601);ticks[0]+=.1
        with self.assertRaisesRegex(hm.HelpMissionError,'TIME_BUDGET_EXHAUSTED'):value._guard(None,'clock-private',1)

    def test_observed_high_water_never_regresses_after_a_forward_jump(self):
        now,wall,ticks=self.clock();wall[0]+=timedelta(seconds=5);observed=self.parsed(now)
        wall[0]=BASE-timedelta(seconds=1);ticks[0]+=1
        self.assertGreaterEqual(self.parsed(now),observed)

    def test_new_instance_cannot_rebase_a_historical_activation_after_rollback(self):
        now,wall,ticks=self.clock(BASE-timedelta(hours=1))
        value,program=self.guard(now)
        with self.assertRaisesRegex(hm.HelpMissionError,'TIME_BUDGET_EXHAUSTED'):value._guard(None,'clock-private',1)
        self.assertEqual(program['binding']['deadline_unix'],(BASE+timedelta(seconds=600)).timestamp())

    def test_injected_clock_is_preserved_exactly(self):
        supplied=lambda:BASE.isoformat()
        with tempfile.TemporaryDirectory() as folder,patch.object(hm,'_forward_only_clock') as factory:
            mission=hm.HelpMission(Path(folder),now_fn=supplied)
            self.assertIs(mission.now,supplied);factory.assert_not_called()

    def test_default_adapter_uses_its_own_forward_only_clock(self):
        supplied=lambda:BASE.isoformat()
        with tempfile.TemporaryDirectory() as folder,patch.object(hm,'_forward_only_clock',return_value=supplied) as factory:
            mission=hm.HelpMission(Path(folder))
            self.assertIs(mission.now,supplied);factory.assert_called_once_with()

if __name__=='__main__':unittest.main()
