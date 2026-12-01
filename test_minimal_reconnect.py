import unittest,threading
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import automatic_recovery as recovery
import test_studio_ui as fixture

class RecoveryTests(unittest.TestCase):
 def app(self):
  studio=NS(busy=False,connected=True,paths=[b'a'],device=Mock(),discover=Mock(),read=Mock())
  studio.device.current.return_value=0
  panel=NS(busy=False,preview_timer=None,revert=Mock(),status=Mock())
  return NS(closing=False,studio_window=studio,remap_panel=panel,xbox=NS(busy=False,worker=NS(alive=False,run_error='read error',cleanup_error=None)),engine=None,stop=Mock(),recovery_retry_at=0)
 def tick(self,app,now):
  with patch('remap_state.has_pending_edits',return_value=False),patch('xbox_remap_session.pending',return_value=False),patch('temporary_remap.previous_pending',return_value=False),patch('hidhide.pending',return_value=False):recovery.tick(app,now)
 def test_long_wait_stops_audio_once_then_recovers(self):
  app=self.app();app.engine=NS(thread=Mock());app.engine.thread.is_alive.return_value=True
  app.disconnected_paths={b'a'}
  for now in (4200,4216,8000):self.tick(app,now)
  app.stop.assert_called_once();app.studio_window.discover.assert_not_called()
  app.engine=None;self.tick(app,8020);app.studio_window.discover.assert_called_once()
 def test_healthy_audio_not_stopped(self):
  app=self.app();app.xbox.worker.run_error=None;app.engine=NS(thread=Mock());app.engine.thread.is_alive.return_value=True
  self.tick(app,4200);app.stop.assert_not_called();app.studio_window.discover.assert_not_called()
 def test_closing_never_stops_or_queries(self):
  app=self.app();app.closing=True;app.engine=NS(thread=Mock())
  self.tick(app,4200);app.stop.assert_not_called();app.studio_window.discover.assert_not_called()
 def test_metadata_retry_reads_same_target_without_invalidation(self):
  app=self.app();app.xbox.worker.run_error=None;app.device_read_retry_pending=True
  self.tick(app,4200);app.studio_window.read.assert_called_once();app.studio_window.discover.assert_not_called()
 def test_stop_exception_is_retryable(self):
  app=self.app();app.engine=NS(thread=Mock());app.engine.thread.is_alive.return_value=True;app.stop.side_effect=[OSError('busy'),None]
  app.disconnected_paths={b'a'}
  self.tick(app,4200);self.tick(app,4201);self.assertEqual(app.stop.call_count,2)
 def test_write_in_progress_not_interrupted(self):
  app=self.app();app.engine=NS(thread=Mock());app.remap_panel.busy=True
  app.disconnected_paths={b'a'}
  self.tick(app,4200);app.stop.assert_not_called()

class ProfileTests(unittest.TestCase):
 setUp=fixture.StudioUITests.setUp
 tearDown=fixture.StudioUITests.tearDown
 pump=fixture.StudioUITests.pump
 def test_hint_survives_following_optional_profile_failure(self):
  self.pump();original=self.p.io
  def io(*args,**kwargs):
   if kwargs.get('action')=='read_strengths':return ({'intensity':100},{'profile':'temporary failure'})
   return original(*args,**kwargs)
  with patch.object(self.p,'io',side_effect=io):self.p.read();self.pump(.9)
  self.assertIsNone(self.p.profile);self.assertIn('Audio',self.p.loaded_label.cget('text'));self.assertIn('재확인 대기',self.p.loaded_label.cget('text'))
  self.assertEqual(str(self.p.intensity_apply['state']),'disabled')
  self.assertIsNone(self.p.query_profile_hint)
  self.assertFalse(any(c[0] is not None or (c[1] or '').startswith('set_') for c in self.calls))
 def test_old_hint_not_used_in_independent_read(self):
  self.pump();self.failed_field='profile';self.p.read_strengths();self.pump()
  self.assertIsNone(self.p.profile);self.assertTrue(self.app.device_read_retry_pending)
 def test_invalidation_revokes_hint(self):
  self.pump();self.p.query_profile_hint=dict(self.p.profile);self.p.invalidate()
  self.assertIsNone(self.p.query_profile_hint);self.assertIsNone(self.p.profile)

class AudioTabOrderingTests(unittest.TestCase):
 def test_stale_guard_never_overwrites_manual_slot_in_four_modes(self):
  from guard_ui_sync import sync
  for audio in (False,True):
   for xbox in (False,True):
    with self.subTest(audio=audio,xbox=xbox):
     profile=dict(index=3,name='Website slot',edited=False)
     panel=NS(profile_observed_at=200.,profile=profile,connected=True,paths=[b'a'],device=Mock(),show_profile=Mock(),invalidate=Mock(),read=Mock(),strength_state=Mock())
     panel.device.current.return_value=0
     guard=NS(lock=threading.RLock(),observed_at=100.,connection='confirmed',identity={'path':b'a'},profile=dict(index=0,name='Old',edited=False),ah=1)
     if audio:sync(panel,guard)
     panel.show_profile.assert_not_called();panel.invalidate.assert_not_called();panel.read.assert_not_called()
     self.assertEqual(panel.profile,profile)
 def test_fresh_disconnect_still_revokes_controls(self):
  from guard_ui_sync import sync
  panel=NS(profile_observed_at=100.,device=Mock(),paths=[b'a'],invalidate=Mock());panel.device.current.return_value=0
  guard=NS(lock=threading.RLock(),observed_at=200.,connection='absent',identity={'path':b'a'},profile=None,ah=None)
  sync(panel,guard);panel.invalidate.assert_called_once()
 def test_newer_external_slot_change_is_still_observed(self):
  from guard_ui_sync import sync
  panel=NS(profile_observed_at=100.,profile={'index':0,'name':'Old'},connected=True,device=Mock(),paths=[b'a'],invalidate=Mock(),show_profile=Mock(),strength_state=Mock(),read=Mock());panel.device.current.return_value=0
  guard=NS(lock=threading.RLock(),observed_at=200.,connection='confirmed',identity={'path':b'a'},profile={'index':3,'name':'New'},ah=1)
  sync(panel,guard);panel.show_profile.assert_called_once_with(guard.profile);panel.read.assert_called_once()

class AudioTabIntegrationTests(unittest.TestCase):
 setUp=fixture.StudioUITests.setUp
 def tearDown(self):
  for timer in self.root.tk.call('after','info'):self.root.after_cancel(timer)
  fixture.StudioUITests.tearDown(self)
 pump=fixture.StudioUITests.pump
 def test_audio_xbox_four_modes_preserve_new_manual_settings(self):
  from app import App
  from device_settings_ui import DeviceSettingsWindow
  self.pump();p=self.p;app=self.app
  app.studio_window=p;app.closing=False;app.shared_read_pending=False;app.device_read_retry_pending=False
  app.remap_panel=NS(busy=False,preview_timer=None,update_availability=Mock())
  app.update_common_controls=Mock();app.render=Mock();app.status=Mock();app.tick=Mock()
  app.battery=NS(preferred=b'mock',tick=Mock());app.battery_label=Mock();app.battery_label.cget.return_value='ready'
  app.battery_icon=Mock();app.features=NS(value={'shortcut':{'enabled':False}})
  for audio in (False,True):
   for xbox in (False,True):
    with self.subTest(audio=audio,xbox=xbox):
     new=dict(index=1,name='Website slot',edited=False)
     settings=NS(data={'profile':new,'values':{'idle_minutes':30}},embedded=True)
     settings.invalidate=Mock(side_effect=lambda:setattr(settings,'data',None))
     settings.update_profile=lambda profile:DeviceSettingsWindow.update_profile(settings,profile)
     p.settings_dialog=settings;p.show_profile(new);p.connected=True
     guard=NS(lock=threading.RLock(),observed_at=0.,revision=1,connection='confirmed',identity={'path':b'mock'},profile=dict(index=0,name='Old',edited=False),ah=1)
     thread=Mock();thread.is_alive.return_value=True
     app.engine=NS(thread=thread,guard=guard,status='running',capture_channels=2,capture_layout=None) if audio else None
     app.xbox=NS(tick=Mock(),busy=False,worker=NS(alive=xbox,phase='running' if xbox else 'idle',run_error=None,cleanup_error=None))
     app.guard_observation=None
     with patch('app.battery_text',return_value='ready'),patch('xbox_remap_session.pending',return_value=False),patch('temporary_remap.previous_pending',return_value=False),patch('hidhide.pending',return_value=False),patch.object(p,'read') as read,patch.object(p,'discover') as discover:
      App.tick(app)
     self.assertEqual(p.profile,new);self.assertEqual(settings.data['values']['idle_minutes'],30)
     settings.invalidate.assert_not_called();read.assert_not_called();discover.assert_not_called()
  p.settings_dialog=None
