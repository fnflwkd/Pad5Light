"""Explicit synthetic test of the production Bridge classes; never a default I/O provider."""
from copy import deepcopy
import hashlib
import struct
import threading
import time
from unittest.mock import Mock, patch


class SyntheticBridgeDevice:
    """Only OS endpoints/PortAudio/WinUSB reports and capture PCM are fake."""
    interface = r'\\?\usb#vid_054c&pid_0ce6&mi_05#synthetic#{e4c8b2a9-87f5-4c4c-9e52-2b4c1b8b4f62}'
    def __init__(self):
        from scripts.bridge_simulation import ManualClock, capture_device
        self.clock = ManualClock()
        self.source = capture_device(mix_rate=48000)
        self.expected = dict(endpoint_id='test-bridge-render', container_id='test-bridge-container',
                             name='Synthetic Bridge', mix_rate=48000, mix_channels=4,
                             channel_mask=0x33, maxOutputChannels=4)
        self.events, self.writes, self.reports, self.captures, self.pipelines = [], [], [], [], []
        self.fail_render_open = self.fail_render_close = self.fail_control_close = False
        self.fail_write = False
        self.session_check = lambda endpoint_id, *, rendering: None
        self.fail_stop_once = False
        self.render_open_hook = self.control_open_hook = lambda:None
        self.control_read_hook = lambda:None
        self.packet_factory = lambda index: self.packet() if index == 0 else None
        self.status = bytearray(64)
        self.identity = bytearray(64)
        self.ack = bytearray(64)
        self.ack[:7] = b'\x03DS5B\x01\x18'
        self.ack[7] = 0x22
        struct.pack_into('<HI', self.ack, 11, 5, 12345)
        for data, report in ((self.status,1), (self.identity,13)):
            data[0:7] = bytes((report,)) + b'DS5B' + bytes((1,24))
        self.status[7] = self.status[8] = self.status[12] = 1
        self.status[25:29] = bytes((2,0,1,1))
        struct.pack_into('<H',self.status,13,100)
        struct.pack_into('<H',self.status,17,5)
        struct.pack_into('<I',self.status,21,12345)
        self.identity[7:9] = bytes((2,5))
        self.identity[10:27] = b'01:23:45:67:89:AB'
        struct.pack_into('<HH',self.identity,52,0x054c,0x0ce6)
        self.identity[56:64] = b'board001'

    def packet(self):
        from xinput_capture import CapturePacket
        return CapturePacket(b'\x10\0\x20\0'*480,self.clock()-.05,48000,2)

    def endpoint_snapshot(self, include_sessions):
        if include_sessions:raise AssertionError('Unexpected session enumeration')
        return dict(complete=True,endpoints=[dict(id=self.expected['endpoint_id'],
                    name=self.expected['name'],container_id=self.expected['container_id'],
                    mix_channels=4,mix_rate=48000,channel_mask=0x33),
                    dict(id=self.source['endpoint_id'], name=self.source['name'].removesuffix(' [Loopback]'),
                         mix_channels=self.source['mix_channels'], mix_rate=self.source['mix_rate'],
                         channel_mask=self.source['channel_mask'])])

    def audio_client(self):
        fixture = self
        class Stream:
            def write(self,data,**_kwargs):
                fixture.events.append('pcm_write')
                if fixture.fail_write:raise OSError('Synthetic render write failed')
                fixture.writes.append(data)
            def stop_stream(self):
                fixture.events.append('stream_stop')
                if fixture.fail_stop_once:
                    fixture.fail_stop_once=False
                    raise OSError('Synthetic stream stop failed once')
            def close(self):
                fixture.events.append('stream_close')
                if fixture.fail_render_close:raise OSError('Synthetic stream close failed')
        class Client:
            def get_host_api_info_by_type(self,_api):return dict(index=9)
            def get_device_info_generator(self):
                return iter([dict(name=fixture.expected['name'],index=2,hostApi=9,maxOutputChannels=4,
                                  maxInputChannels=0,defaultSampleRate=48000)])
            def is_format_supported(self,_rate,**_kwargs):return True
            def open(self,**kwargs):
                fixture.events.append('stream_open')
                fixture.render_open_hook()
                if fixture.fail_render_open:raise OSError('Synthetic render open failed')
                if kwargs['channels'] != 4 or kwargs['rate'] != 48000 or kwargs['output_device_index'] != 2:
                    raise AssertionError('Wrong render route/format')
                return Stream()
            def terminate(self):fixture.events.append('audio_terminate')
        return Client()

    def reports_factory(self,_path):
        fixture = self
        class Reports:
            opened=False
            def open(self):
                self.opened=True
                fixture.events.append('control_open')
                fixture.control_open_hook()
                return self
            def read(self,report):
                fixture.events.append(('control_read',report))
                fixture.control_read_hook()
                if report == 1:return bytes(fixture.status)
                if report == 3:return bytes(fixture.ack)
                if report == 13:return bytes(fixture.identity)
                raise AssertionError('A non-read-only control operation was requested')
            def close(self):
                fixture.events.append('control_close')
                if fixture.fail_control_close:raise OSError('Synthetic control close failed')
                self.opened=False
                return True
        reports=Reports()
        self.reports.append(reports)
        return reports

    def renderer_factory(self, expected, **kwargs):
        from bridge_audio_transport import BridgeAudioTransport
        return BridgeAudioTransport(expected,client_factory=self.audio_client,
                                    session_check=self.session_check,
                                    endpoint_reader=self.endpoint_snapshot,**kwargs)

    def observer_factory(self,container):
        from bridge_control import BridgeControlObserver
        return BridgeControlObserver(container,paths=lambda:['test-bridge-interface'],
              container=lambda _path:self.expected['container_id'],reports_factory=self.reports_factory)

    def transport(self,**kwargs):
        from bridge_live_device import BridgeDeviceTransport
        return BridgeDeviceTransport(self.expected,manual_raw_confirmed=True,
               renderer_factory=self.renderer_factory,observer_factory=self.observer_factory,
               clock=self.clock,**kwargs)

    def capture_factory(self,config):
        from scripts.bridge_simulation import SyntheticCapture
        capture=SyntheticCapture(config,packet_factory=lambda index:self.packet_factory(index))
        self.captures.append(capture)
        return capture

    def pipeline_factory(self,controls,studio):
        from bridge_pipeline import BridgePipeline
        actual=BridgePipeline(controls,studio)
        class Pipeline:
            calls=0
            def process(self,pcm,*,sample_rate):
                self.calls+=1
                return actual.process(pcm,sample_rate=sample_rate)
        pipeline=Pipeline()
        self.pipelines.append(pipeline)
        return pipeline

    def engine(self,transport=None):
        from bridge_capture_engine import BridgeCaptureEngine
        from bridge_live_output import BridgeLiveOutputAdapter
        return BridgeCaptureEngine(transport or self.transport(),input_timeout=.25,max_packet_frames=4800,
               output_factory=BridgeLiveOutputAdapter,capture_factory=self.capture_factory,
               pipeline_factory=self.pipeline_factory,clock=self.clock)

    def settings(self):
        from core import Controls
        from studio_pipeline import StudioSettings
        from xinput_capture import CaptureConfig
        return dict(capture=CaptureConfig(expected_device=self.source),controls=Controls(),
                    studio=StudioSettings(),input_timeout=.25,max_packet_frames=4800,poll_interval=.002,
                    expected_output=deepcopy(self.expected),manual_raw_confirmed=True)

    def initial_state(self):
        self.status[17:20] = bytes(3)
        self.ack[7:13] = bytes(6)

    def discovery(self, **options):
        from bridge_discovery import BridgeDiscovery
        def inventory():
            client = self.audio_client()
            rows = [*client.get_device_info_generator(), dict(self.source, hostApi=9)]
            client.get_device_info_generator = lambda: iter(rows)
            client.get_default_wasapi_loopback = lambda: self.source
            client.get_default_wasapi_device = lambda **_: dict(name=self.source['name'].removesuffix(' [Loopback]'))
            return client
        defaults = dict(reader=self.endpoint_snapshot, client_factory=inventory,
                        paths=lambda: [self.interface], container=lambda _: self.expected['container_id'],
                        observer_factory=self.observer_factory, session_check=self.session_check)
        return BridgeDiscovery(**dict(defaults, **options))


def synthetic_live_bridge_self_test():
    """Run actual production composition/backend with explicit fake OS providers."""
    from bridge_live_device import BridgeDeviceTransport, LiveBridgeCaptureEngine
    from unified_bridge_backend import BridgeBackend
    from unified_session import SessionLease

    def require(condition,message):
        if not condition:raise AssertionError(message)
    def wait(predicate):
        deadline=time.perf_counter()+8
        while time.perf_counter()<deadline:
            if predicate():return
            time.sleep(.002)
        raise AssertionError('Live Bridge synthetic worker timed out')

    fixture=SyntheticBridgeDevice()
    created=[]
    release=threading.Event()
    backend=None
    def transport_factory(expected,**kwargs):
        transport=BridgeDeviceTransport(expected,renderer_factory=fixture.renderer_factory,
                     observer_factory=fixture.observer_factory,clock=fixture.clock,**kwargs)
        created.append(transport)
        return transport
    def engine_factory(*args,**kwargs):
        product_pipeline = kwargs.pop('pipeline_factory', fixture.pipeline_factory)
        def counted(*a, **kw):
            actual = product_pipeline(*a, **kw)
            class Pipeline:
                calls = 0
                def process(self, *pa, **pkw):
                    self.calls += 1
                    return actual.process(*pa, **pkw)
            pipeline = Pipeline()
            fixture.pipelines.append(pipeline)
            return pipeline
        return LiveBridgeCaptureEngine(*args,**kwargs,capture_factory=fixture.capture_factory,
                                  pipeline_factory=counted,clock=fixture.clock)
    try:
        # The product backend's _engine_factory remains None. Only its real
        # classes' OS providers and the PCM source are substituted by this test.
        with patch('bridge_live_device.BridgeDeviceTransport',transport_factory), \
             patch('bridge_live_device.LiveBridgeCaptureEngine',engine_factory):
            backend=BridgeBackend(fixture.settings())
            require(backend._engine_factory is None,'Default product factory was bypassed')
            idle_wait=backend._cancelled.wait
            def checked_wait(timeout):
                require(fixture.captures[0].read_count>1,'Worker slept after a processed PCM packet')
                return idle_wait(timeout)
            backend._cancelled.wait=checked_wait
            lease=SessionLease(1)
            require(backend.start(lease),'Default Bridge worker start rejected')
            wait(lambda:backend.snapshot().ready or backend.snapshot().finished)
            require(backend.snapshot().ready,str(backend.snapshot()))
            wait(lambda:len(fixture.writes)==1)
            require(fixture.pipelines[0].calls==1,'DSP duplicated')
            require(backend.engine.output._owner.last_captured_at==fixture.clock()-.05,'QPC timestamp rebased')
            entered=threading.Event()
            def late_read():
                entered.set()
                if not release.wait(5):raise TimeoutError('Synthetic late read')
            fixture.captures[0].hooks['read']=late_read
            require(entered.wait(5),'Capture gate not entered')
            fixture.packet_factory=lambda _index:fixture.packet()
            lease.invalidate()
            release.set()
            wait(lambda:backend.snapshot().finished)
            require(backend.close(),'Live synthetic cleanup failed')
            require(len(fixture.writes)==1 and fixture.pipelines[0].calls==1,'Late PCM reached DSP/render')
        transport=created[0]
        require(transport.snapshot().host_closed and not transport.snapshot().cleanup_pending,'Host owner leaked')
        require(fixture.events.index('stream_close') < fixture.events.index('control_close'),'Control released before renderer')
        require(all(not report.opened for report in fixture.reports),'Control handle leaked')
        require(transport.snapshot().firmware_queue_flushed is None
                and transport.snapshot().physical_zero_confirmed is None,'Fabricated firmware guarantee')
        require({event[1] for event in fixture.events if isinstance(event,tuple)}=={1,13},'Unexpected control command')
        result=dict(passed=True,actual_capture=False,actual_device_io=False,physical_controller_validation=False,
                    production_backend_factory=True,real_control_parser=True,real_host_renderer=True,
                    source_qpc_preserved=True,single_pipeline_pass=True,lease_cancel_blocks_late_pcm=True,
                    processed_packets_without_extra_wait=True,
                    host_cleanup_confirmed=True,firmware_queue_flushed=None,physical_zero_confirmed=None,
                    read_only_report_ids=[1,13],frames=480,bytes=len(fixture.writes[0]),
                    payload_sha256=hashlib.sha256(fixture.writes[0]).hexdigest())
        # Both real resource owners must survive their own partial cleanup error.
        cleanup=SyntheticBridgeDevice()
        live=cleanup.transport()
        engine=cleanup.engine(live)
        settings=cleanup.settings()
        request=engine.prepare(settings['capture'],settings['controls'],settings['studio'])
        token=engine.start(request)
        require(token is not None,'Cleanup fixture failed to open')
        try:
            cleanup.fail_render_close=True
            require(not engine.close(),'Failed renderer close lost debt')
            require(cleanup.reports[0].opened,'Control released while renderer remained owned')
            cleanup.fail_render_close=False
            cleanup.fail_control_close=True
            require(not engine.close(),'Failed control close lost debt')
            require(live.snapshot().cleanup_pending,'Control debt not reflected')
            cleanup.fail_control_close=False
            require(engine.close(),'Explicit real-owner cleanup retry failed')
            require(live.snapshot().host_closed,'Final host cleanup not confirmed')
            result['renderer_failure_retains_control']=True
            result['control_close_failure_retained_and_retried']=True
        finally:
            cleanup.fail_render_close=cleanup.fail_control_close=False
            engine.close()
        # An adapter's internal error cleanup is followed by the engine's abort
        # cleanup. That must report the first failed stop, not hide it by retrying
        # within the same start/step. Only the next explicit close may retire it.
        for failure in ('start', 'write'):
            stopped=SyntheticBridgeDevice()
            transport=stopped.transport()
            engine=stopped.engine(transport)
            settings=stopped.settings()
            request=engine.prepare(settings['capture'],settings['controls'],settings['studio'])
            try:
                if failure == 'start':
                    stopped.render_open_hook=lambda:struct.pack_into('<H',stopped.status,17,6)
                    stopped.fail_stop_once=True
                    require(engine.start(request) is None,'Changed control state was accepted')
                else:
                    token=engine.start(request)
                    require(token is not None,'Write failure fixture failed to open')
                    stopped.fail_write=stopped.fail_stop_once=True
                    require(engine.step(token) is None,'Failed write was accepted')
                require(engine.snapshot().phase=='cleanup_failed','Failed stream stop hidden by automatic retry')
                require(stopped.reports[0].opened,'Control released before failed stop was reported')
                require(stopped.events.count('stream_stop')==1,'Cleanup was duplicated in one operation')
                require('control_close' not in stopped.events,'Control owner was retired early')
                require(engine.close(),'Explicit retry after reported stop failure failed')
                require(transport.snapshot().host_closed,'Explicit retry left host debt')
            finally:
                stopped.fail_stop_once=stopped.fail_write=False
                engine.close()
        result['start_and_write_stop_failure_reported_before_retry']=True
        result.update(synthetic_live_monitor_self_test())
        result.update(synthetic_live_loopback_self_test())
        result['companion_audio_only'] = synthetic_live_loopback_self_test(companion=True)
        result.update(synthetic_bridge_boot_test())
        return result
    finally:
        release.set()
        if backend is not None:backend.close()


def synthetic_bridge_boot_test():
    """Frozen discovery, boot ACK, repeated preflight and overlapping audio."""
    from bridge_live_device import BridgeDeviceTransport
    from unified_settings import validate_bridge_output
    fixture = SyntheticBridgeDevice()
    fixture.initial_state()
    other_active = False
    def check(endpoint_id, *, rendering):
        if endpoint_id != fixture.expected['endpoint_id']:
            raise AssertionError('Wrong session endpoint')
        if other_active:
            raise OSError('Synthetic active writer')
    fixture.session_check = check
    scan = fixture.discovery()
    scan.run(None, '')
    if (scan.error or scan.cleanup_error or not scan.inspection.boot_raw
            or fixture.reports[0].opened or 'stream_open' in fixture.events):
        raise AssertionError('Invalid read-only discovery: ' + scan.error)
    live = BridgeDeviceTransport(validate_bridge_output(scan.target), inspection=scan.inspection,
                                 renderer_factory=fixture.renderer_factory,
                                 observer_factory=fixture.observer_factory, clock=fixture.clock)
    try:
        live.open()
        if fixture.events.count(('control_read', 3)) != 2:
            raise AssertionError('Missing independent boot ACKs')
        other_active = True
        if live._monitor_once():
            raise AssertionError('Ignored overlapping writer')
        try:
            live.write(bytes(8))
        except OSError as exc:
            if 'Synthetic active writer' not in str(exc):
                raise
        else:
            raise AssertionError('Submitted PCM after writer conflict')
    finally:
        live.close()
    return dict(verified_single_bridge=True, boot_ack_rechecked=True,
                conflict_blocks_pcm=True, boot_test_report_ids=[1, 3, 13])


def synthetic_live_loopback_self_test(*, companion=False):
    """Run the frozen device capture owner against a synthetic PortAudio stream."""
    from bridge_live_device import BridgeDeviceTransport, LiveBridgeCaptureEngine
    from bridge_live_output import BridgeLiveOutputAdapter

    def require(condition, message):
        if not condition:
            raise AssertionError(message)

    fixture = SyntheticBridgeDevice()
    client = Mock()
    client.get_host_api_info_by_type.return_value = dict(index=fixture.source['hostApi'])
    client.get_device_info_generator.return_value = [fixture.source]
    client.get_default_wasapi_loopback.return_value = fixture.source
    stream = client.open.return_value
    stream.is_active.return_value = True
    stream.read.return_value = struct.pack('<hh', 24000, 24000) * 480
    if companion:
        no_control = Mock(side_effect=AssertionError('Companion mode attempted WinUSB'))
        providers = dict(paths=lambda: [fixture.interface], container=lambda _: fixture.expected['container_id'],
                         observer_factory=no_control)
        scan = fixture.discovery(companion=True, **providers)
        scan.run(None, '')
        require(scan.target and not scan.error and not scan.cleanup_error, 'Companion scan failed')
        from unified_settings import validate_bridge_output
        live = BridgeDeviceTransport(validate_bridge_output(scan.target), companion=True,
                                     companion_confirmed=True, inspection=scan.inspection,
                                     renderer_factory=fixture.renderer_factory, clock=fixture.clock,
                                     source_endpoint_id=fixture.source['endpoint_id'], **providers)
    else:
        live = fixture.transport(source_endpoint_id=fixture.source['endpoint_id'])
    engine = LiveBridgeCaptureEngine(live, input_timeout=.25, max_packet_frames=4800,
                                     output_factory=BridgeLiveOutputAdapter, clock=fixture.clock)

    def tick(frames):
        fixture.clock.advance(.05)
        require(live._monitor_once(), 'Loopback monitor failed')
        stream.get_read_available.return_value = frames
        block = engine.step(token)
        require(engine.snapshot().running, str(engine.snapshot()))
        return block

    # Drive the real monitor manually so the fake QPC does not race a wall-clock tick.
    with patch('xinput_capture.pa.PyAudio', return_value=client), \
         patch('windows_audio.snapshot', fixture.endpoint_snapshot), \
         patch('xinput_capture.time', perf_counter=fixture.clock), \
         patch.object(live, '_watch', live._cancelled.wait):
        try:
            token = engine.start(engine.prepare(fixture.settings()['capture']))
            require(token is not None, str(engine.snapshot()))
            for _ in range(10):
                require(tick(0) is None and engine.waiting_for_input, 'First input wait lost')
            require(not fixture.writes and not stream.read.called, 'Empty loopback emitted PCM')
            first = tick(480)
            require(first is not None and any(first.data), 'No active waveform')
            for _ in range(10):
                require(tick(0) is None, 'Empty loopback generated a capture block')
            require(engine.waiting_for_input and engine.snapshot().packets == 1, 'Gap counted as input')
            require(fixture.writes == [first.data, bytes(2048 * 8)], 'Expected one zero tail')
            resumed = tick(480)
            require(resumed == first and not engine.waiting_for_input, 'Resume leaked DSP history')
            require(client.open.call_count == fixture.events.count('stream_open') == 1,
                    'Capture or render reopened on resume')
            engine.request_stop()
            require(engine.step(token) is None and stream.read.call_count == 2
                    and fixture.writes == [first.data, bytes(2048 * 8), resumed.data],
                    'Stopped owner accepted more input or output')
            require(engine.close() and live.snapshot().host_closed, 'Loopback cleanup incomplete')
        finally:
            engine.close()
    evidence = dict(loopback_first_wait=True, loopback_idle_tail_frames=2048,
                    loopback_same_session_resume=True, loopback_stop_blocks_late_input=True)
    if companion:
        require(not no_control.called and not fixture.reports and engine.battery_source is None,
                'Unexpected Companion control or battery access')
        evidence.update(observer_calls=no_control.call_count, control_handles=len(fixture.reports))
    return evidence


def synthetic_live_monitor_self_test():
    """Frozen regression: slow USB reads do not sit between DSP and PCM I/O."""
    def require(condition,message):
        if not condition:raise AssertionError(message)
    fixture=SyntheticBridgeDevice()
    live=fixture.transport(monitor_interval=.002,monitor_join_timeout=.02)
    engine=fixture.engine(live)
    settings=fixture.settings()
    entered,release=threading.Event(),threading.Event()
    def blocked_read():
        entered.set()
        if not release.wait(4):raise TimeoutError('Synthetic monitor read')
    try:
        token=engine.start(engine.prepare(settings['capture'],settings['controls'],settings['studio']))
        require(token is not None,'Monitor fixture failed to start')
        fixture.control_read_hook=blocked_read
        require(entered.wait(2),'Binding monitor did not run')
        require(engine.step(token) is not None,'Slow monitor blocked or rejected fresh PCM')
        require(len(fixture.writes)==1,'Fresh PCM not accepted once')
        fixture.clock.advance(.251)
        require(engine.step(token) is None,'Stale binding was accepted')
        require(engine.snapshot().phase=='cleanup_failed','Blocked monitor lost cleanup debt')
        require(fixture.reports[0].opened and 'control_close' not in fixture.events,'Active monitor control handle released')
        require('stream_close' in fixture.events,'Renderer was not stopped before monitor join')
        release.set()
        live._monitor.join(2)
        require(engine.close(),'Joined monitor owner could not be released')
        require(live.snapshot().host_closed,'Monitor cleanup not confirmed')
    finally:
        release.set()
        engine.close();engine.close()

    fixture=SyntheticBridgeDevice()
    live=fixture.transport()
    engine=fixture.engine(live)
    settings=fixture.settings()
    waiting=threading.Event()
    worker=None
    original=live.write
    def write(pcm,**kwargs):
        waiting.set()
        return original(pcm,**kwargs)
    live.write=write
    try:
        token=engine.start(engine.prepare(settings['capture'],settings['controls'],settings['studio']))
        require(token is not None,'Write guard fixture failed to start')
        result=[]
        with live.renderer._operation:
            worker=threading.Thread(target=lambda:result.append(engine.step(token)))
            worker.start()
            require(waiting.wait(2),'Render-lock gate not reached')
            fixture.clock.advance(.251)
            require(live._monitor_once(),'Binding could not refresh independently of PCM lock')
        worker.join(2)
        require(not worker.is_alive() and result==[None],'Expired render request did not finish')
        require(fixture.writes==[],'Expired PCM reached the OS write')
        require(engine.close(),'Write guard owner cleanup failed')
    finally:
        if worker is not None:worker.join(3)
        engine.close();engine.close()
    return dict(periodic_observation_off_pcm_thread=True,stale_observation_blocks_output=True,
                blocked_monitor_retains_control_owner=True,prewrite_qpc_age_rechecked=True)
