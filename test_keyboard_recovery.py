import unittest,threading
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
from remap_connection import Applied,complete_live_connection
from xbox_input import XboxInput,NEUTRAL,reopen_input
import test_xbox as fixtures
import connection_recovery
import test_xbox_live_settings as live_fixture

class LiveKeyboardTests(unittest.TestCase):
 start_worker=live_fixture.JobTests.start_worker
 def test_production_lease_uses_new_client_after_reconnect(self):
  session=Mock(reason='');session.begin.return_value=None
  w,old,backend=self.start_worker(session);new=fixtures.FakeDevice()
  import hid
  hid.device.return_value=new
  with patch('remap_connection.complete_live_connection',return_value=Applied(None,'ready')):
   w.settings_jobs.submit(w,lambda:Applied(None,'pending',True,False))
  self.assertIs(session.client.device,new);self.assertEqual(session.begin.call_count,2)
  self.assertTrue(old.closed);self.assertFalse(backend.closed);w.stop()
 def test_temporary_apply_preserves_deferred_connection_flag(self):
  from remap_connection import apply_connected
  snapshot=object()
  with patch('remap_connection.device_operation',return_value=snapshot),patch('remap_connection.ensure_connected',return_value=Applied(snapshot,'pending',True,False)):
   result=apply_connected(b'fake',snapshot,(),0,False,'unused',live=True,temporary=True)
  self.assertTrue(result.reconnect_required);self.assertFalse(result.ready)
 def test_reconnect_keeps_virtual_device_and_reopens_input(self):
  old=fixtures.FakeDevice();new=fixtures.FakeDevice();backend=fixtures.FakeBackend();devices=iter((old,new));w=XboxInput()
  self.addCleanup(w.stop);w.start(b'fake',lambda:next(devices),lambda:backend)
  fixtures.until(lambda:w.phase=='running')
  expected=Applied(object(),'ready')
  def connected(path,result,valid):
   self.assertTrue(old.closed);self.assertEqual(backend.states[-1],NEUTRAL)
   self.assertFalse(backend.closed);self.assertTrue(valid());return expected
  with patch('remap_connection.complete_live_connection',side_effect=connected):
   result=w.settings_jobs.submit(w,lambda:Applied(expected.snapshot,'pending',True,False))
  self.assertIs(result,expected);self.assertTrue(w.alive);self.assertFalse(new.closed);self.assertFalse(backend.closed)
  w.stop();fixtures.until(lambda:not w.alive);self.assertTrue(new.closed);self.assertEqual(backend.states[-1],NEUTRAL)
 def test_failed_connection_stops_without_false_success(self):
  old=fixtures.FakeDevice();backend=fixtures.FakeBackend();w=XboxInput();self.addCleanup(w.stop)
  w.start(b'fake',lambda:old,lambda:backend);fixtures.until(lambda:w.phase=='running')
  with patch('remap_connection.complete_live_connection',side_effect=RuntimeError('keyboard missing')):
   with self.assertRaisesRegex(RuntimeError,'keyboard missing'):
    w.settings_jobs.submit(w,lambda:Applied(None,'pending',True,False))
  fixtures.until(lambda:not w.alive);self.assertTrue(backend.closed);self.assertEqual(backend.states[-1],NEUTRAL)
 def test_failed_live_reconnect_does_not_resend_zero_on_closed_handle(self):
  from xbox_rumble import packet
  old=fixtures.FakeDevice();backend=fixtures.FakeBackend();w=XboxInput();self.addCleanup(w.stop)
  w.start(b'fake',lambda:old,lambda:backend);fixtures.until(lambda:w.updates>0)
  backend.receive(70,50);fixtures.until(lambda:bool(old.writes))
  with patch('remap_connection.complete_live_connection',side_effect=RuntimeError('keyboard missing')):
   with self.assertRaisesRegex(RuntimeError,'keyboard missing'):
    w.settings_jobs.submit(w,lambda:Applied(None,'pending',True,False))
  fixtures.until(lambda:not w.alive)
  self.assertEqual(old.writes[-1],packet(0,0))
  self.assertNotIn('rumble',{error.kind for error in w.cleanup_errors})
  self.assertTrue(old.closed);self.assertTrue(backend.closed)
 def test_connection_timeout_is_error_and_cancel_never_opens(self):
  with patch('remap_connection.ensure_connected',return_value=Applied(None,'timeout',ready=False)):
   with self.assertRaisesRegex(RuntimeError,'timeout'):complete_live_connection(b'fake',Applied(None,''),lambda:True)
  event=threading.Event();event.set();factory=Mock()
  with self.assertRaises(RuntimeError):reopen_input(factory,b'fake',event)
  factory.assert_not_called()
 def test_reopen_retries_only_same_path_and_closes_failed_handle(self):
  bad=Mock();bad.open_path.side_effect=OSError('not ready');good=fixtures.FakeDevice();factory=Mock(side_effect=[bad,good])
  event=Mock();event.is_set.return_value=False
  self.assertIs(reopen_input(factory,b'fake',event),good);bad.close.assert_called_once();self.assertEqual(good.path,b'fake')

class RecoveryTests(unittest.TestCase):
 def make(self):
  app=NS(closing=False,status=Mock(),engine=None,stop=Mock(),root=Mock(),
   remap_panel=NS(busy=False,stop_preview=Mock(return_value=True),revert=Mock(),invalidate_snapshot=Mock()),
   studio_window=NS(busy=False,connected=False,discover=Mock(),invalidate=Mock()),xbox=NS(busy=False,worker=NS(alive=False),disable=Mock()))
  def start_discovery(**kwargs):app.studio_window.busy=True
  app.studio_window.discover.side_effect=start_discovery
  app.root.after.side_effect=lambda ms,fn:self.callbacks.append(fn);self.callbacks=[]
  return app
 def inline(self,target,**kw):return NS(start=lambda:target())
 def test_stops_then_restores_and_reads_without_starting(self):
  app=self.make()
  with patch('connection_recovery.threading.Thread',side_effect=self.inline),patch('task_exclusion.device_work_active',return_value=False),patch('connection_recovery.reset_device',return_value=connection_recovery.RecoveryResult(b'a',True)) as restore:
   connection_recovery.request(app);self.callbacks.pop()()
  app.stop.assert_called_once();app.xbox.disable.assert_called_once();restore.assert_called_once()
  app.remap_panel.revert.assert_called_once();app.studio_window.discover.assert_called_once();self.assertFalse(app.recovery_active);self.assertTrue(app.shared_read_pending)
 def test_restore_failure_unlocks_without_discard_or_read(self):
  app=self.make()
  with patch('connection_recovery.threading.Thread',side_effect=self.inline),patch('task_exclusion.device_work_active',return_value=False),patch('connection_recovery.reset_device',side_effect=OSError('unplugged')):
   connection_recovery.request(app);self.callbacks.pop()()
  self.assertFalse(app.recovery_active);app.studio_window.discover.assert_not_called();app.remap_panel.revert.assert_not_called()
 def test_busy_write_queues_request_without_concurrent_restore(self):
  app=self.make();app.remap_panel.busy=True
  with patch('task_exclusion.device_work_active',return_value=True),patch('connection_recovery.reset_device') as reset:
   connection_recovery.request(app);connection_recovery.request(app);reset.assert_not_called()
  app.stop.assert_called_once();self.assertTrue(app.recovery_active);app.studio_window.discover.assert_not_called()
 def test_shutdown_during_wait_cancels_recovery(self):
  app=self.make()
  with patch('task_exclusion.device_work_active',return_value=True):connection_recovery.request(app)
  self.assertTrue(app.recovery_active);app.closing=True;self.callbacks.pop()()
  self.assertFalse(app.recovery_active);app.studio_window.discover.assert_not_called()
 def test_timeout_hides_spinner_but_keeps_exclusion(self):
  from task_progress import current_work
  from task_exclusion import management_busy
  app=self.make()
  with patch('task_exclusion.device_work_active',return_value=True):
   connection_recovery.request(app);app.recovery_controller.deadline=0;self.callbacks.pop()()
  self.assertTrue(app.recovery_waiting);self.assertIsNone(current_work(app));self.assertTrue(management_busy(app))
 def test_absent_device_retries_without_second_click(self):
  app=self.make()
  with patch('connection_recovery.threading.Thread',side_effect=self.inline),patch('task_exclusion.device_work_active',return_value=False),patch('connection_recovery.reset_device',side_effect=[connection_recovery.DeviceAbsent('wait'),connection_recovery.RecoveryResult(b'a',True)]) as reset:
   connection_recovery.request(app)
   for _ in range(3):self.callbacks.pop(0)()
  self.assertEqual(reset.call_count,2);self.assertFalse(app.recovery_active);app.studio_window.discover.assert_called_once()
 def test_restore_timeout_cancels_and_rejects_late_success(self):
  app=self.make()
  with patch('connection_recovery.threading.Thread',return_value=NS(start=lambda:None)),patch('task_exclusion.device_work_active',return_value=False):connection_recovery.request(app)
  r=app.recovery_controller;r.deadline=0;self.callbacks.pop()()
  self.assertTrue(r.cancel.is_set());self.assertTrue(app.recovery_waiting)
  r.results.put((connection_recovery.RecoveryResult(b'a',True),None));self.callbacks.pop()()
  app.studio_window.discover.assert_not_called();self.assertFalse(app.recovery_active)
