import os
import sys
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
os.environ.setdefault('OMP_NUM_THREADS','1')
import json
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from pathlib import Path
from dataclasses import asdict
from audio import Engine, InstanceLock, devices
from remap_audio_pause import restart_pending
from core import Controls
from battery import BatteryMonitor,battery_text,BatteryIcon
from process_list import process_list, process_identity
from feature_settings import FeatureStore
from mute_shortcut import ShortcutMonitor, parse_keys
from studio_ui import msg
from session_settings import SessionStore
from remap_state import has_pending_edits
from shutdown_cleanup import shutdown_phase
from presets import PresetStore, SLOT_COUNT, match_game, game_channel_preference
from localization import tr, AUTO_KO, LANGUAGE, save_language, canonical_device, display_device

from pad_layout import LANGUAGE_LABEL, Switch
from pad_theme import configure_theme, palette, themed
from ui_help import help_icon
AUTO=tr(AUTO_KO)
CHANNELS={tr('5.1채널 (홈시어터)'):6,tr('2채널 (스테레오)'):2,tr('7.1채널 (후방·측면)'):8}
PROCESS_SORT={('이름순 A–Z' if LANGUAGE=='ko' else 'Name A–Z'):'name',('CPU 사용률순' if LANGUAGE=='ko' else 'CPU usage'):'cpu',tr('오디오 활동순'):'audio'}
LIMITERS={tr('초과분 자르기'):'hard',tr('부드러운 제한'):'soft'}

class App:
    def __init__(self,root,*,studio_auto_read=None,enumerate_devices=True,auto_tasks=True,settings_dir=None):
        self.closing=False;self.stopping=False;self.intent_generation=0;self.last_game_path=None
        self.shortcut=ShortcutMonitor()
        self.session_timer=None;self.session_ready=False;self.games_busy=False;self.games_queue=queue.Queue()
        self.games_timer=None;self.games_initial_timer=None;self.games_initial_pending=auto_tasks
        self.games_worker=None
        self.root=root; self.engine=None; self.connection=None; self.last_render=None; self.device_channel_cache={}
        root.title('DS5 Light · 1.3.4'); configure_theme(root, self.dark_mode.get() if hasattr(self,'dark_mode') else False)
        icon_name = getattr(self, 'app_icon', 'dslight.ico')
        if icon_name and (Path(__file__).resolve().parent/'assets'/icon_name).is_file():
            root.iconbitmap(default=str(Path(__file__).resolve().parent/'assets'/icon_name))
        from ui_viewport import Viewport, fit, watch_popups, fit_content
        integrated=getattr(self,"dashboard",False)
        self.viewport=Viewport(root,palette(root).bg);body=self.viewport.body
        for widget in (self.viewport.frame,self.viewport.canvas,self.viewport.holder,body):
            themed(widget,bg='bg')
        fit(root,1040,900);watch_popups(root)
        config_path=Path(sys.executable).parent/'default_config.json' if getattr(sys,'frozen',False) else Path(__file__).with_name('default_config.json')
        self.controls=Controls(**json.loads(config_path.read_text(encoding='utf-8'))) if config_path.exists() else Controls()
        if self.controls.mode not in ('normal','pure') or not 0<=self.controls.strength<=1 or self.controls.limiter not in ('soft','hard'):
            raise ValueError(tr('PC 기본 설정 오류'))
        preset_path=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'DS5Light'/'presets.json'
        if settings_dir is not None:preset_path=Path(settings_dir)/'presets.json'
        if '--preset-test-path' in sys.argv: preset_path=Path(sys.argv[sys.argv.index('--preset-test-path')+1])
        session_path=preset_path.with_name('last_settings.json')
        if '--preset-test-path' in sys.argv:session_path=preset_path.with_suffix('.session.json')
        self.session=SessionStore(session_path)
        self.features=FeatureStore(preset_path.with_name("feature_settings.json"))
        self.process_order=tk.StringVar(value=list(PROCESS_SORT)[0])
        self.game_selection=tk.StringVar()
        self.store=PresetStore(preset_path); self.desired_game=''; self.game_map={}; self.game_names={}
        self.ds=devices() if enumerate_devices else []; self.inputs=[AUTO]+[d['name'] for d in self.ds if d.get('isLoopbackDevice') and 'dualsense' not in d['name'].lower()]
        self.outputs=[AUTO]+[d['name'] for d in self.ds if d['maxOutputChannels']>=4 and 'dualsense' in d['name'].lower()]
        c=self.controls
        self.scope=tk.StringVar(value='device')
        # Device detection is a readout, never a write to the user's game preference.
        self.channel=tk.StringVar(value=AUTO if integrated else next(iter(CHANNELS)))
        if integrated:
            self.device_channel=tk.StringVar(value=AUTO)
            self.input_summary=tk.StringVar()
        self.source=tk.StringVar(value=AUTO); self.destination=tk.StringVar(value=AUTO)
        self.mode=tk.StringVar(value=c.mode); self.filter_on=tk.BooleanVar(value=not c.bypass)
        self.strength=tk.DoubleVar(value=c.strength*100); self.bg=tk.BooleanVar(value=c.background); self.transient=tk.BooleanVar(value=c.transient)
        self.center=tk.BooleanVar(value=c.center); self.rear=tk.BooleanVar(value=c.rear); self.lfe=tk.BooleanVar(value=c.lfe)
        self.limiter=tk.StringVar(value=next(k for k,v in LIMITERS.items() if v==c.limiter))
        self.slot_name=tk.StringVar(value=tr('게임 설정')); self.notice=tk.StringVar(value=tr('사용할 설정을 고르고 불러오세요. 저장하면 선택한 칸을 덮어씁니다.'))
        self.status=tk.StringVar(value=tr('정지 · 기존 BAT를 종료한 후 시작하세요'))
        # Layout: header, source/profile card, two peer cards, connection, footer.
        self.shared_read_pending=False
        self.common_bar=ttk.Frame(body,padding=(8,5));self.common_bar.pack(fill='x')
        self.common_actions=ttk.Frame(self.common_bar);self.common_actions.pack(side='right')
        self.common_profile=ttk.Frame(body,padding=(10,0,10,2));self.common_profile.pack(fill='x')
        self.tabs=ttk.Notebook(body);self.tabs.pack(fill='both',expand=True)
        if integrated:
            self.studio_page=ttk.Frame(self.tabs,padding=18)
            self.diagnostics_page=ttk.Frame(self.tabs,padding=18)
        audio_tab=themed(tk.Frame(self.tabs),bg='bg');remap_tab=ttk.Frame(self.tabs)
        self.audio_tab=audio_tab;self.remap_tab=remap_tab
        self.tabs.add(audio_tab,text=tr('오디오햅틱'));self.tabs.add(remap_tab,text='리매핑 · 키 조합' if LANGUAGE=='ko' else 'Remapping · Key combos')
        if integrated:
            self.tabs.add(self.studio_page,text='출력 설정')
            self.tabs.add(self.diagnostics_page,text='진단 및 로그')
        outer=themed(tk.Frame(audio_tab),bg='bg'); outer.pack(fill='both',expand=True,padx=12,pady=5); outer.columnconfigure(0,weight=1); outer.rowconfigure(2,weight=1)
        head=themed(tk.Frame(outer),bg='bg'); head.grid(row=0,column=0,sticky='ew',pady=(0,4))
        themed(tk.Label(head,text=tr('오디오햅틱'),font=('맑은 고딕',21,'bold')),bg='bg',fg='fg').pack(side='left')
        self.route_label=themed(tk.Label(head,text=tr('게임 소리는 그대로, 동글로 보내는 복사본만 처리'),font=('맑은 고딕',10)),bg='bg',fg='muted');self.route_label.pack(side='left',padx=20,pady=(6,0))
        self._saved_language='한국어' if LANGUAGE=='ko' else 'English'
        self.language_name=tk.StringVar(master=root,value=self._saved_language)
        self.language_choice=ttk.Combobox(head,values=['한국어','English'],state='readonly',width=10,textvariable=self.language_name)
        self.language_choice.pack(side='right',padx=(12,0))
        self.language_choice.bind('<<ComboboxSelected>>',self.change_language)
        themed(tk.Label(head,text=LANGUAGE_LABEL,font=('맑은 고딕',9)),bg='bg',fg='muted').pack(side='right')
        self.badge=themed(tk.Label(head,text=tr('정지'),padx=12,pady=5),bg='card',fg='muted'); self.badge.pack(side='right')
        if integrated:
            head.grid_remove()
            cards=themed(tk.Frame(outer),bg='bg')
            cards.grid(row=0,column=0,sticky='nsew')
            cards.columnconfigure((0,1),weight=1,uniform='cards')
            top=self.card(cards)
            top.grid(row=1,column=0,sticky='nsew',padx=(0,6),pady=(12,0))
            source_area=ttk.Frame(top)
            source_area.pack(fill='x',padx=5,pady=(6,4))
            preset_area=ttk.Frame(top)
            preset_area.pack(fill='x',padx=5,pady=(4,6))
        else:
            top=self.card(outer); top.grid(row=1,column=0,sticky='ew',pady=(0,4)); top.columnconfigure(0,weight=1,uniform='top'); top.columnconfigure(1,weight=1,uniform='top')
            source_area=ttk.Frame(top); source_area.grid(row=0,column=0,sticky='nsew',padx=(0,10))
            preset_area=ttk.Frame(top); preset_area.grid(row=0,column=1,sticky='nsew')
        audio_head=ttk.Frame(source_area);audio_head.pack(fill='x')
        ttk.Label(audio_head,text=tr('소리 받을 곳') if not integrated else msg('오디오 입력','Audio input'),style='Heading.TLabel').pack(side='left')
        help_icon(audio_head,msg('장치 전체는 선택한 출력 장치의 소리를 사용합니다. 게임만 캡처하려면 Windows 빌드 20348 이상에서 실행 중인 게임을 고르세요. 실패해도 장치 전체로 바꾸지 않습니다.','Select a device or one running game. Per-game capture needs Windows build 20348 or newer.'))
        if integrated:
            self.channel_button=ttk.Button(audio_head,text=msg('채널 설정  ▸','Channels  ▸'),command=self.toggle_channels,style='Link.TButton')
            self.channel_button.pack(side='right')
        radios=ttk.Frame(source_area); radios.pack(fill='x',pady=(4,6)); self.scope_buttons=[]
        for text,value in [(tr('장치 전체'),'device'),(tr('선택한 게임만'),'process')]:
            b=ttk.Radiobutton(radios,text=text,value=value,variable=self.scope,command=self.render); b.pack(side='left',padx=(0,5)); self.scope_buttons.append(b)
        gr=ttk.Frame(source_area); gr.pack(fill='x')
        self.game=ttk.Combobox(gr,state='disabled',width=23,textvariable=self.game_selection); self.game.pack(side='left',fill='x',expand=True)
        self.game.bind('<<ComboboxSelected>>',self.game_selected)
        self.refresh_button=ttk.Button(gr,text=tr('새로고침'),command=self.refresh_games); self.refresh_button.pack(side='left',padx=(6,0))
        order_row=ttk.Frame(radios);order_row.pack(side='right')
        ttk.Label(order_row,text='정렬' if LANGUAGE=='ko' else 'Sort',style='Muted.TLabel').pack(side='left',padx=(0,5))
        self.order_box=ttk.Combobox(order_row,values=list(PROCESS_SORT),textvariable=self.process_order,state='readonly',width=13);self.order_box.pack(side='left')
        self.order_box.bind('<<ComboboxSelected>>',lambda e:self.refresh_games())
        if integrated:
            ttk.Label(source_area,textvariable=self.input_summary,style='Muted.TLabel',
                      wraplength=370,font=('맑은 고딕',9)).pack(anchor='w',fill='x',pady=(5,0))
        preset_head=ttk.Frame(preset_area);preset_head.pack(fill='x')
        ttk.Label(preset_head,text=tr('게임별 프리셋'),style='Sub.TLabel').pack(side='left')
        if integrated:
            help_icon(preset_head,'선택한 출력과 모드별 강도·곡선·장치 설정과 공통 오디오 값을 함께 저장합니다. Studio는 조회했거나 불러온 값만 포함됩니다. 덮어쓰면 기존 슬롯 값은 교체됩니다. 게임 연결은 연결 설정에서 관리하세요.')
        pr=ttk.Frame(preset_area); pr.pack(fill='x',pady=(6,0))
        self.slot=ttk.Combobox(pr,state='readonly',width=21); self.slot.pack(side='left',fill='x',expand=True)
        self.slot.bind('<<ComboboxSelected>>',self.slot_selected)
        self.load_button=ttk.Button(pr,text=tr('불러오기'),command=self.load_slot); self.load_button.pack(side='left',padx=5)
        ttk.Button(pr,text=tr('저장'),command=self.save_prompt).pack(side='left')
        ttk.Label(preset_area,textvariable=self.notice,style='Muted.TLabel',wraplength=365,font=('맑은 고딕',9)).pack(anchor='w',pady=(6,0))
        if integrated:
            left=self.channel_card=self.card(cards)
            right=self.card(cards)
            right.grid(row=1,column=1,sticky='nsew',padx=(6,0),pady=(12,0))
            studio_card=self.card(cards)
            studio_card.grid(row=0,column=0,columnspan=2,sticky='nsew')
        else:
            cards=themed(tk.Frame(outer),bg='bg'); cards.grid(row=2,column=0,sticky='nsew'); cards.columnconfigure(0,weight=1,uniform='cards'); cards.columnconfigure(1,weight=1,uniform='cards'); cards.rowconfigure(0,weight=0); cards.rowconfigure(1,weight=1)
            left=self.card(cards); left.grid(row=0,column=0,sticky='nsew',padx=(0,5))
            right=self.card(cards); right.grid(row=1,column=0,sticky='nsew',padx=(0,5),pady=(6,0))
            studio_card=self.card(cards);studio_card.grid(row=0,column=1,rowspan=2,sticky='nsew',padx=(5,0))
        self.studio_card=studio_card
        from studio_ui import StudioWindow
        self.studio_window=StudioWindow(self,parent=studio_card,controls_parent=self.common_bar,profile_parent=self.common_profile,auto_read=('--preset-test-path' not in sys.argv and '--smoke-test' not in sys.argv) if studio_auto_read is None else studio_auto_read)
        ttk.Label(left,text=msg('사용할 채널','Channels'),font=('맑은 고딕',12,'bold')).pack(anchor='w')
        self.channel_choice=ttk.Combobox(left,values=list(CHANNELS),textvariable=self.channel,state='readonly')
        self.channel_choice.pack(fill='x',pady=(6,0))
        self.channel_choice.bind('<<ComboboxSelected>>',lambda e:self.render())
        self.channel_note=ttk.Label(left,style='Muted.TLabel',wraplength=390,font=('맑은 고딕',9))
        self.channel_note.pack(anchor='w',pady=(3,0))
        self.front_label=ttk.Label(left,text=tr('전면 L / R     항상 사용 · 기본 100%')); self.front_label.pack(anchor='w',pady=3)
        self.channel_labels=[]; self.mix_switches=[]
        for label,var in [(tr('후방 L / R'),self.rear),(tr('센터 · 대사도 포함'),self.center),(tr('LFE 저음'),self.lfe)]:
            themed(tk.Frame(left,height=1),bg='border').pack(fill='x',pady=2)
            row=ttk.Frame(left); row.pack(fill='x',pady=1)
            lab=ttk.Label(row,text=label); lab.pack(side='left'); self.channel_labels.append(lab)
            sw=Switch(row,var,self.update_controls); sw.pack(side='right'); self.mix_switches.append(sw)
        limit_title=ttk.Frame(left);limit_title.pack(fill='x',pady=(8,4))
        self.limit_label=ttk.Label(limit_title,text=tr('채널 합산 시 큰 소리가 겹칠 때'),style='Muted.TLabel'); self.limit_label.pack(side='left')
        help_icon(limit_title,msg('5.1 또는 7.1채널을 합산할 때 큰 신호를 제한합니다. 초과분 자르기는 한계를 넘은 부분만 자르고, 부드러운 제한은 큰 신호를 완만하게 줄입니다.','Controls peaks after 5.1 or 7.1 downmix. Hard clips excess signal while soft reduces peaks gradually.'))
        self.limiter_box=ttk.Combobox(left,values=list(LIMITERS),textvariable=self.limiter,state='readonly'); self.limiter_box.pack(fill='x')
        self.limiter_box.bind('<<ComboboxSelected>>',lambda e:self.update_controls())
        self.mix_note=ttk.Label(left,style='Muted.TLabel',wraplength=390,font=('맑은 고딕',9)); self.mix_note.pack(anchor='w',pady=(6,0))
        fh=ttk.Frame(right); fh.pack(fill='x')
        ttk.Label(fh,text=msg('PC 억제 필터','PC suppression'),style='Heading.TLabel').pack(side='left')
        help_icon(fh,msg('기본값은 켜짐입니다. 배경음 진동을 줄이되 순간음을 보호합니다. 끄면 PC 억제만 생략하며 오디오햅틱과 채널 합산은 유지됩니다.','On by default. Reduces background vibration. Switching it off leaves audio haptics and channel mixing enabled.'))
        self.filter_switch=Switch(fh,self.filter_on,self.update_controls); self.filter_switch.pack(side='right')
        self.filter_badge=ttk.Label(fh); self.filter_badge.pack(side='right',padx=7)
        # Keep the integrated filter compact; detailed help remains available.
        self.filter_widgets=[]; self.style_buttons=[]
        sr=ttk.Frame(right); sr.pack(fill='x')
        for i,(label,v) in enumerate([(tr('디테일'),30),(tr('균형'),55),(tr('억제'),80)]):
            sr.columnconfigure(i,weight=1)
            b=ttk.Button(sr,text=label,command=lambda value=v:self.set_strength(value)); b.grid(row=0,column=i,sticky='ew',padx=(0,5) if i<2 else 0)
            self.filter_widgets.append(b); self.style_buttons.append((b,v))
        vr=ttk.Frame(right); vr.pack(fill='x',pady=(10,3)); ttk.Label(vr,text=tr('억제 강도'),style='Muted.TLabel').pack(side='left')
        self.value_label=ttk.Label(vr); self.value_label.pack(side='right')
        self.scale=ttk.Scale(right,from_=0,to=100,variable=self.strength,command=lambda v:self.update_controls()); self.scale.pack(fill='x'); self.filter_widgets.append(self.scale)
        ends=ttk.Frame(right); ends.pack(fill='x',pady=(3,5)); ttk.Label(ends,text=tr('효과 보존 우선'),style='Muted.TLabel').pack(side='left'); ttk.Label(ends,text=tr('억제 우선'),style='Muted.TLabel').pack(side='right')
        self.details_button=ttk.Button(right,text=tr('세부 필터 설정 ▸'),command=self.toggle_details); self.details_button.pack(anchor='w')
        self.advanced=ttk.Frame(right); self.advanced_open=False
        for text,var in [(tr('배경 대역 억제'),self.bg),(tr('변화량 보호'),self.transient)]:
            b=ttk.Checkbutton(self.advanced,text=text,variable=var,command=self.update_controls); b.pack(side='left',padx=(0,12)); self.filter_widgets.append(b)
        self.filter_note=ttk.Label(right,style='Muted.TLabel',wraplength=390,font=('맑은 고딕',9)); self.filter_note.pack(anchor='w',pady=(7,0))
        connect=themed(tk.Frame(outer),bg='bg'); connect.grid(row=3,column=0,sticky='ew',pady=(6,6))
        # Studio controls are embedded in the main window.
        if not integrated:ttk.Button(connect,text=tr('연결 설정 · 도움말'),command=self.open_connection).pack(side='left')
        self.connection_summary=themed(tk.Label(connect,font=('맑은 고딕',9)),bg='bg',fg='muted'); self.connection_summary.pack(side='left',padx=13)
        if integrated:
            self.connection_summary.pack_configure(padx=4,pady=4)
            footer=ttk.Frame(self.diagnostics_page);footer.pack(fill='x')
        else:
            footer=self.card(outer); footer.grid(row=4,column=0,sticky='ew')
        buttons=self.common_actions
        self.stop_button=ttk.Button(buttons,text=tr('정지'),command=self.stop,state='disabled'); self.stop_button.pack(side='left',padx=(0,5))
        self.start_button=ttk.Button(buttons,text=tr('▶  시작'),command=self.start,style='Accent.TButton',width=11); self.start_button.pack(side='left')
        self.flow=ttk.Label(footer,style='Accent.TLabel'); self.flow.pack(anchor='w')
        self.status_label=ttk.Label(footer,textvariable=self.status,style='Muted.TLabel',wraplength=620,font=('맑은 고딕',9)); self.status_label.pack(anchor='w',pady=(5,0))
        self.battery=BatteryMonitor()
        battery_row=ttk.Frame(footer);battery_row.pack(anchor='w',fill='x',pady=(5,0))
        p=palette(root)
        self.battery_icon=BatteryIcon(battery_row,self.battery.refresh,bg=p.card,fg=p.muted,fill=p.accent);self.battery_icon.pack(side='left',padx=(0,5))
        self.battery_label=ttk.Label(battery_row,text=battery_text(self.battery,LANGUAGE),style='Muted.TLabel',font=('맑은 고딕',9),cursor='hand2')
        self.battery_label.pack(side='left')
        self.battery_label.bind('<Button-1>',lambda e:self.battery.refresh())
        if integrated:battery_row.pack_forget()
        from remap_ui import RemapPanel
        self.remap_panel=RemapPanel(self,remap_tab)
        from xbox_ui import XboxUI
        self.xbox=XboxUI(self,self.common_profile)
        from task_progress import WorkIndicator
        self.work_indicator=WorkIndicator(self)
        self.refresh_slots(); self.restore_session(); self.render()
        if not integrated:root.after_idle(lambda:fit_content(root,body))
        self.session_ready=True
        for var in (self.scope,self.channel,self.source,self.destination,self.mode,self.filter_on,self.strength,self.bg,self.transient,self.center,self.rear,self.lfe,self.limiter,self.process_order):
            var.trace_add('write',self.schedule_session)
        if self.session.error:self.status.set(('마지막 설정 파일 오류 · 원본 보존: ' if LANGUAGE=='ko' else 'Last settings unreadable; preserved: ')+self.session.error)
        if self.store.error: self.preset_error_timer=root.after(100,lambda:messagebox.showerror(tr('프리셋 파일 오류'),str(self.store.path)+'\n'+tr(self.store.error)+tr('\n기존 파일을 보존하기 위해 저장이 차단됩니다.'),parent=root))
        if auto_tasks:
            self.games_initial_timer=root.after(150,self._initial_game_lookup)
            self.tick_timer=root.after(1000,self.tick)
    def toggle_channels(self):
        if self.channel_card.winfo_manager():
            self.channel_card.grid_remove()
            self.channel_button.configure(text=msg('채널 설정  ▸','Channels  ▸'))
        else:
            self.channel_card.grid(row=2,column=0,columnspan=2,sticky='ew',pady=(10,0))
            self.channel_button.configure(text=msg('채널 설정  ▾','Channels  ▾'))
            self.channel_card.update_idletasks()
            self.viewport.schedule()
            self.root.after_idle(lambda:self.viewport.canvas.yview_moveto(1))

    def game_selected(self,event=None):
        self.desired_game=self.game_names.get(self.game.get(),'');self.schedule_session()
        if self.engine:return
        identity=self.bind_game()
        path=identity[0] if identity else None
        if path==self.last_game_path:return
        self.last_game_path=path
        item=self.features.resolve(path,self.store.slots)
        if item:
            from output_presets import restore
            if not restore(self,item):
                self.last_game_path=None
                return
            c=Controls(**item['controls'])
            self._restore_channels(item)
            self.mode.set(c.mode);self.filter_on.set(not c.bypass);self.strength.set(c.strength*100)
            self.bg.set(c.background);self.transient.set(c.transient);self.center.set(c.center);self.rear.set(c.rear);self.lfe.set(c.lfe)
            self.limiter.set(next(k for k,v in LIMITERS.items() if v==c.limiter));self.update_controls()
            self.notice.set(tr('게임 프리셋 적용 · ')+item['name'])
    def link_game(self,remove=False):
        if self.engine:return
        try:
            identity=process_identity(self.game_map.get(self.game.get(),0))
            if not identity:raise ValueError('Executable path unavailable; select a running game')
            if remove:self.features.unlink(identity[0])
            else:
                i=self.slot.current();item=self.store.slots[i]
                if item is None:raise ValueError('Save a PC preset first')
                self.features.link(identity[0],i,item)
            self.notice.set(tr('게임 연결 해제됨') if remove else tr('게임 연결 저장됨 · 다음 선택 때 적용'))
        except Exception as exc:self.status.set(tr(str(exc)))
    def delete_slot(self):
        if self.engine:return
        try:
            i=self.slot.current();self.store.delete(i)
        except Exception as exc:
            self.status.set(tr(str(exc)));return
        self.refresh_slots(i)
        self.notice.set(tr(f'{i+1:02d}번 프리셋 삭제됨'))
        self.prune_preset_links()
    def prune_preset_links(self):
        # PC presets and game links are independent atomic files. A failed link
        # cleanup must not hide an already committed preset change. resolve()
        # checks the preset fingerprint, so retained links cannot apply stale data.
        try:self.features.prune(self.store.slots)
        except Exception as exc:
            prefix='프리셋 변경 완료 · 게임 연결 정리 실패: ' if LANGUAGE=='ko' else 'Preset change saved; game link cleanup failed: '
            self.status.set(prefix+str(exc))
    def configure_shortcut(self):
        config=self.features.value['shortcut']
        text=simpledialog.askstring(tr('음소거 단축키'),tr('현재 활성 창으로 전송 · 빈칸은 OFF · 예: CTRL+F13'),initialvalue=config['keys'] if config['enabled'] else '',parent=self.root)
        if text is None:return
        try:
            import copy
            keys=text.strip()
            if keys:
                parse_keys(keys)
                if self.remap_panel.stop_preview() is False:
                    self.status.set('입력 테스트 정리 후 음소거 단축키를 설정하세요.');return
            doc=copy.deepcopy(self.features.value);doc['shortcut']={'enabled':bool(keys),'keys':keys.upper() or 'F13'}
            self.features.save(doc);self.shortcut.stop();self.sync_shortcut()
        except Exception as exc:self.status.set(tr(str(exc)))
    def sync_shortcut(self):
        from task_exclusion import management_busy
        if management_busy(self):self.shortcut.stop();return
        if getattr(getattr(self,'xbox',None),'worker',None) and self.xbox.worker.alive:
            self.shortcut.stop();return
        config=self.features.value['shortcut'];panel=self.studio_window
        d=panel.device.current();path=panel.paths[d] if 0<=d<len(panel.paths) else None
        if config['enabled'] and path and not self.closing:
            try:self.shortcut.start(path,config['keys'])
            except Exception as exc:self.shortcut.status='단축키 작업 시작 실패: '+str(exc)
        else:self.shortcut.stop()
    def _restore_channels(self,item):
        count=game_channel_preference(item) if hasattr(self,'device_channel') else item['channels']
        self.channel.set(next((k for k,v in CHANNELS.items() if v==count),AUTO))

    def _channel_fields(self):
        if not hasattr(self,'device_channel'):
            return dict(channels=CHANNELS[self.channel.get()])
        ch=self.capture_channels()
        return dict(channels=ch if ch in (2,6,8) else 2,
                    game_channels=CHANNELS.get(self.channel.get(),0))

    def _channel_choices(self,ch):
        if self.scope.get()=='device' and ch in (2,6,8):
            return [next(k for k,v in CHANNELS.items() if v==ch)]
        if self.scope.get()=='process' and hasattr(self,'device_channel'):
            return [AUTO,*CHANNELS]
        return list(CHANNELS)

    def _channel_variable(self):
        return getattr(self,'device_channel',self.channel) if self.scope.get()=='device' else self.channel

    def schedule_session(self,*args):
        if not self.session_ready or '--smoke-test' in sys.argv:return
        if self.session_timer:self.root.after_cancel(self.session_timer)
        self.session_timer=self.root.after(800,self.save_session)
    def save_session(self):
        if self.session_timer:self.root.after_cancel(self.session_timer);self.session_timer=None
        if not self.session_ready or '--smoke-test' in sys.argv:return
        try:
            c=dict(mode=self.mode.get(),bypass=not self.filter_on.get(),strength=self.strength.get()/100,
                   background=self.bg.get(),transient=self.transient.get(),rear=self.rear.get(),lfe=self.lfe.get(),center=self.center.get(),limiter=LIMITERS[self.limiter.get()])
            settings=dict(name='Last settings',game_exe=self.game_names.get(self.game.get(),self.desired_game),scope=self.scope.get(),**self._channel_fields(),input=canonical_device(self.source.get()),output=canonical_device(self.destination.get()),controls=c)
            self.session.save(dict(version=3 if 'game_channels' in settings else 2 if settings['channels']==8 or PROCESS_SORT[self.process_order.get()]=='audio' else 1,settings=settings,sort=PROCESS_SORT[self.process_order.get()],slot=max(0,self.slot.current()),details=self.advanced_open))
        except Exception as exc:
            self.status.set(('마지막 설정 저장 실패: ' if LANGUAGE=='ko' else 'Could not save last settings: ')+str(exc))
            if self.closing:
                from shutdown_cleanup import record_failure
                self.shutdown_save_recorded=record_failure(exc)
            return False
    def restore_session(self):
        if '--smoke-test' in sys.argv or not self.session.value:return
        doc=self.session.value;item=doc['settings'];c=Controls(**item['controls'])
        self.desired_game=item['game_exe'];self.scope.set(item['scope'])
        self._restore_channels(item)
        self.source.set(display_device(item['input']));self.destination.set(display_device(item['output']))
        self.mode.set(c.mode);self.filter_on.set(not c.bypass);self.strength.set(c.strength*100)
        self.bg.set(c.background);self.transient.set(c.transient);self.center.set(c.center);self.rear.set(c.rear);self.lfe.set(c.lfe)
        self.limiter.set(next(k for k,v in LIMITERS.items() if v==c.limiter));self.controls=c
        self.process_order.set(next(k for k,v in PROCESS_SORT.items() if v==doc['sort']))
        self.slot.current(doc['slot']);self.slot_selected()
        if doc['details']:self.toggle_details()
        self.status.set('마지막 설정 복원 · 시작을 눌러 실행하세요.' if LANGUAGE=='ko' else 'Last settings restored. Press Start to run.')
    def open_studio(self):
        from studio_ui import StudioWindow
        previous=getattr(self,'studio_window',None)
        if previous is not None and previous.win.winfo_exists():
            previous.win.focus_set(); return
        self.studio_window=StudioWindow(self)
    def change_language(self,event=None):
        name=self.language_name.get()
        if name==self._saved_language:return
        code='ko' if name=='한국어' else 'en'
        try:
            save_language(code,getattr(self,'ui_path',None))
        except Exception as exc:
            self.language_name.set(self._saved_language)
            messagebox.showerror(tr('저장 실패'),tr(str(exc)),parent=self.root)
            return
        self._saved_language=name
        if code==LANGUAGE:
            self.notice.set('한국어를 유지합니다.' if code=='ko' else 'Keeping English.')
            return
        # The preset notice is not visible on every page of the unified app.
        message=('한국어를 적용하려면 앱을 종료하고 다시 실행하세요.\nClose and reopen the app to use Korean.'
                 if code=='ko' else 'Close and reopen the app to use English.\n영어를 적용하려면 앱을 종료하고 다시 실행하세요.')
        self.notice.set(message.splitlines()[0])
        messagebox.showinfo(LANGUAGE_LABEL,message,parent=self.root)
    def card(self,parent):
        return themed(tk.Frame(parent,highlightthickness=1,padx=9,pady=5),bg='card',highlightbackground='border')
    def capture_channels(self):
        if self.engine: return self.engine.capture_channels
        if self.scope.get()=='process': return CHANNELS[self.channel.get()]
        matches=[d for d in self.ds if d['name']==self.source.get() and d.get('isLoopbackDevice')]
        return int(matches[0]['maxInputChannels']) if len(matches)==1 else self.device_channel_cache.get(self.source.get())
    def update_controls(self):
        self.controls=Controls(mode=self.mode.get(),bypass=not self.filter_on.get(),strength=self.strength.get()/100,
            background=self.bg.get(),transient=self.transient.get(),rear=self.rear.get(),lfe=self.lfe.get(),center=self.center.get(),limiter=LIMITERS[self.limiter.get()])
        if self.engine:
            if hasattr(self.engine,'request_controls'):self.engine.request_controls(self.controls)
            else:self.engine.controls=self.controls
        self.render()
    def prepare_device_read(self):
        p=self.remap_panel
        from task_exclusion import management_busy
        if getattr(self,'closing',False) or management_busy(self):
            p.status.set('Xbox 시작·종료 또는 관리 작업이 끝난 뒤 조회하세요.');return False
        if self.engine or self.studio_window.busy or p.busy:
            p.status.set('오디오와 현재 작업을 정지한 뒤 조회하세요.');return False
        if p.stop_preview() is False:
            p.status.set('입력 테스트 정리 중입니다. 완료 후 다시 조회하세요.')
            return False
        if has_pending_edits(p):
            if not messagebox.askyesno('설정 다시 읽기','아직 적용하지 않은 버튼 편집을 버리고 장치 설정을 읽을까요?',parent=self.root):return False
            p.revert()
        self.shared_read_pending=True
        return True
    def refresh_device(self):
        engine=self.engine
        if engine:
            self.device_read_after_stop=True;self.stop();return
        if self.prepare_device_read():self.studio_window.discover()
    def load_device_profile(self):
        if self.prepare_device_read():
            self.studio_window.activate()
            if not self.studio_window.busy:self.shared_read_pending=False
    def finish_device_read(self):
        if not self.shared_read_pending or self.studio_window.busy:return
        from device_read_state import blocked,selected_path
        panel=self.studio_window
        controller=getattr(self,'recovery_controller',None)
        recovery_path=controller.path if getattr(controller,'phase',None)=='refresh' else getattr(self,'reconnect_path',None)
        if not panel.connected or panel.profile is None or (recovery_path is not None and selected_path(self)!=recovery_path):
            self.shared_read_pending=False;return
        if self.shared_read_pending is True:
            # Complete the option query before starting the remapping transaction.
            self.shared_read_pending='remap'
            settings=getattr(panel,'settings_dialog',None)
            if settings is not None:
                settings.read()
                if panel.busy:return
        self.shared_read_pending=False
        if blocked(self):return
        if recovery_path is None:self.remap_panel.read()
        else:self.remap_panel.read(recovery_path=recovery_path)

    def update_common_controls(self):
        if not hasattr(self,'remap_panel'):return
        from task_exclusion import management_busy
        p=self.studio_window
        read_busy=p.busy or self.remap_panel.busy or management_busy(self) or self.closing
        busy=read_busy or bool(self.engine)
        p.refresh.configure(state='disabled' if read_busy or self.closing else 'normal')
        if busy:
            p.apply.configure(state='disabled');p.choice.configure(state='disabled');p.device.configure(state='disabled')
        else:
            p.device.configure(state='readonly');p.choice.configure(state='readonly' if p.slots else 'disabled');p.selection()
        if not getattr(self,'_integrated_ready',False):
            self.start_button.configure(state='disabled' if busy or self.games_busy else 'normal')
            if hasattr(self,'stop_button'):self.stop_button.configure(state='normal' if self.engine or restart_pending(self) else 'disabled')
        settings=getattr(p,'settings_dialog',None)
        if settings is not None and settings.win.winfo_exists():settings.render()
        strengths=getattr(p,'strength_state',None)
        if callable(strengths):strengths()

    def render(self):
        self._render_audio_controls()
        # The unified app applies its route locks here, after the cached
        # audio controls. Run this even when the audio state did not change.
        self.update_common_controls()

    def _render_audio_controls(self):
        if hasattr(self,'remap_panel'):self.remap_panel.update_availability()
        ch=self.capture_channels(); active=bool(self.engine); filtering=self.filter_on.get()
        if self.scope.get()=='device':
            if hasattr(self,'device_channel'):
                channel=next((k for k,v in CHANNELS.items() if v==ch),AUTO if ch is None else f'{ch}ch')
                if self.device_channel.get()!=channel:self.device_channel.set(channel)
            elif ch in (2,6,8):
                self.device_channel_cache[self.source.get()]=ch
                channel=next(k for k,v in CHANNELS.items() if v==ch)
                if self.channel.get()!=channel:self.channel.set(channel)
        from audio import pending_cleanup
        cleanup_pending=pending_cleanup()
        phase=getattr(self.engine,'phase','running') if active else 'idle'
        state=(cleanup_pending,phase,self.stopping,ch,active,filtering,self.scope.get(),self.channel.get(),self.source.get(),self.destination.get(),self.mode.get(),round(self.strength.get(),3),self.rear.get(),self.lfe.get(),self.center.get(),self.limiter.get())
        if state==self.last_render: return
        self.last_render=state
        available=ch in (6,8) or ch is None and not hasattr(self,'device_channel') and CHANNELS[self.channel.get()] in (6,8)
        for sw in self.mix_switches: sw.set_enabled(available)
        for lab in self.channel_labels+[self.limit_label]: themed(lab,foreground='fg' if available else 'disabled')
        self.limiter_box.configure(state='readonly' if available else 'disabled')
        if hasattr(self,'device_channel') and self.scope.get()=='process' and self.channel.get()==AUTO:
            note=msg('게임 정보를 우선 사용하고, 확인이 어려우면 Windows 기본 장치의 형식을 참고합니다. 게임 소리만 받습니다.',
                     'Uses the game audio format when available, then the Windows default format. Only the game is captured.')
        elif self.scope.get()=='process':
            note=tr('게임별 캡처에 요청할 형식입니다. 게임의 원본 채널 수와 다를 수 있습니다.')
        elif ch is None or self.source.get()==AUTO and not active and not hasattr(self,'device_channel'):
            note=tr('장치 전체 · 표시된 값과 실제 캡처 형식이 다를 수 있습니다.')
        elif ch==1:
            note=tr('장치 전체 · 모노 입력을 좌우에 복사합니다.')
        elif ch not in (2,6,8):
            note=tr('장치 전체 · {channels}ch 입력의 첫 두 채널을 사용합니다.').format(channels=ch)
        else:
            note=tr('장치 전체 · Windows 캡처 형식을 따릅니다.')
        self.channel_note.configure(text=note)
        self.channel_labels[0].configure(text=tr('후방·측면 합산') if ch==8 else tr('후방 L / R'))
        self.channel_choice.configure(values=self._channel_choices(ch),textvariable=self._channel_variable(),
                                      state='disabled' if active or self.scope.get()=='device' and ch not in (2,6,8) else 'readonly')
        self.front_label.configure(text=tr('전면 L / R     항상 사용 · 기본 100%') if available else tr('입력 L / R     항상 사용'))
        if ch==8:
            mix=tr('7.1은 0x63f 배치가 필요합니다.\n후방을 켜면 후방과 측면을 좌우별로 평균해 더합니다.')
        elif ch==6:
            mix=tr('대사에 진동이 생기면 센터를 꺼 보세요.\nBGM 저음의 진동이 거슬리면 LFE를 꺼 보세요.')
        elif ch==2:
            mix=tr('2채널은 좌우만 사용하며 합산 제한이 적용되지 않습니다.\n5.1·7.1에서는 저장된 합산 설정을 다시 사용합니다.')
        else:
            mix=tr('센터·후방·LFE 합산과 제한은 5.1·7.1에서만 적용됩니다.')
        self.mix_note.configure(text=mix)
        self.filter_badge.configure(text=tr('켜짐') if filtering else tr('꺼짐'))
        themed(self.filter_badge,foreground='accent' if filtering else 'muted')
        for w in self.filter_widgets: w.configure(state='normal' if filtering else 'disabled')
        for b,v in self.style_buttons: b.configure(style='Selected.TButton' if abs(self.strength.get()-v)<.1 and filtering else 'TButton')
        self.value_label.configure(text=f'{self.strength.get():.0f}%')
        themed(self.value_label,foreground='fg' if filtering else 'disabled')
        self.filter_note.configure(text=tr('끄면 PC 억제만 생략합니다.\n채널 선택과 Studio 처리는 유지됩니다.') if filtering else tr('PC 억제를 생략 중입니다.\n채널 선택·합산 제한·Studio 처리는 그대로입니다.'))
        for b in self.scope_buttons: b.configure(state='disabled' if active else 'normal')
        self.game.configure(state='readonly' if self.scope.get()=='process' and not active and not self.games_busy else 'disabled')
        self.refresh_button.configure(state='normal' if self.scope.get()=='process' and not active and not self.games_busy else 'disabled')
        self.order_box.configure(state='disabled' if active or self.games_busy else 'readonly')
        self.load_button.configure(state='disabled' if active else 'normal')
        route=tr('선택 게임') if self.scope.get()=='process' else tr('장치 전체')
        self.flow.configure(text=tr(f'{route} → 채널 선택 → PC 필터 ')+(tr('켜짐') if filtering else tr('꺼짐'))+' → Studio' if self.mode.get()=='normal' else tr('퓨어 미지원 · 추가 오디오 출력 무음'))
        self.connection_summary.configure(text=tr(f"{'일반 모드' if self.mode.get()=='normal' else '퓨어 · 무음'}   ·   {self._channel_variable().get()} · 캡처 {self.engine.capture_channels if self.engine and self.engine.capture_channels else '대기'}ch   ·   출력: ")+(tr('자동 선택') if self.destination.get()==AUTO else self.destination.get()[:28]))
        badge='정리 미확인' if cleanup_pending else '정지 중' if active and self.stopping else '실행 중' if active and phase=='running' else '연결 중…' if active else '정지'
        self.badge.configure(text=tr(badge))
        themed(self.badge,bg='card',fg='accent' if active and phase=='running' and not self.stopping and not cleanup_pending else 'muted')
        if self.connection and self.connection.winfo_exists(): self.render_connection()
    def set_strength(self,value): self.strength.set(value); self.update_controls()
    def toggle_details(self):
        self.schedule_session()
        self.advanced_open=not self.advanced_open
        if self.advanced_open: self.advanced.pack(fill='x',after=self.details_button,pady=(6,0))
        else: self.advanced.pack_forget()
        self.details_button.configure(text=tr('세부 필터 설정 ▾') if self.advanced_open else tr('세부 필터 설정 ▸'))
    def _initial_game_lookup(self):
        self.games_initial_timer=None
        self.refresh_games()

    def refresh_games(self):
        if self.closing or getattr(self,'_close_requested',False) is True or self.games_busy or self.engine:return
        if getattr(self,'games_initial_timer',None) is not None:
            self.root.after_cancel(self.games_initial_timer)
            self.games_initial_timer=None
        self.games_initial_pending=False
        self.games_started=time.monotonic()
        self.games_busy=True;self.refresh_button.configure(state='disabled');self.order_box.configure(state='disabled')
        self.game.configure(state='disabled');self.start_button.configure(state='disabled')
        order=PROCESS_SORT[self.process_order.get()]
        results=self.games_queue
        def work():
            try:results.put((process_list(order),None))
            except Exception as exc:results.put((None,str(exc)))
        try:
            self.games_worker=threading.Thread(target=work,name='DS5Light-game-list',daemon=True)
            self.games_worker.start()
        except Exception as exc:self.games_queue.put((None,'작업 시작 실패: '+str(exc)))
        App._schedule_games_completion(self)
    def _schedule_games_completion(self):
        if getattr(self,'games_busy',False) is True and getattr(self,'games_timer',None) is None:
            self.games_timer=self.root.after(100,self.finish_games)
    def _resume_game_lookup(self):
        App._schedule_games_completion(self)
        if getattr(self,'games_initial_pending',False) is True and self.games_initial_timer is None:
            self.games_initial_timer=self.root.after(150,self._initial_game_lookup)
    def finish_games(self):
        timer=getattr(self,'games_timer',None)
        if timer is not None:self.root.after_cancel(timer)
        self.games_timer=None
        if self.closing or getattr(self,'_close_requested',False) is True or not self.games_busy:return
        try:rows,error=self.games_queue.get_nowait()
        except queue.Empty:App._schedule_games_completion(self);return
        self.games_busy=False
        if error:
            self.game_map.clear();self.game_names.clear();self.game.set('');self.game.configure(values=[])
            self.status.set(tr('게임 목록 조회 실패: ')+error)
        else:
            selected=self.game_map.get(self.game.get());selected_name=self.game_names.get(self.game.get());self.game_map.clear();self.game_names.clear()
            for name,pid,cpu in rows:
                suffix='' if PROCESS_SORT[self.process_order.get()]=='name' else (' · CPU —' if cpu is None else f' · CPU {cpu:.1f}%') if PROCESS_SORT[self.process_order.get()]!='audio' else ''
                if PROCESS_SORT[self.process_order.get()]=='audio':suffix=' · '+tr({'signal':'신호 관측','silent':'활성 세션 · 무신호','none':'활성 세션 없음','unknown':'조회 불가'}.get(cpu,'조회 불가'))
                key=f'{name} · PID {pid}'+suffix;self.game_map[key]=pid;self.game_names[key]=name
            self.game.configure(values=list(self.game_map));self.game.set('')
            if any(v==selected and self.game_names[k]==selected_name for k,v in self.game_map.items()):self.game.set(next(k for k,v in self.game_map.items() if v==selected and self.game_names[k]==selected_name))
            elif self.desired_game:
                pid=match_game(self.desired_game,[(self.game_names[k],v) for k,v in self.game_map.items()])
                self.game.set(next((k for k,v in self.game_map.items() if v==pid),''))
                if pid is None:self.status.set(self.desired_game+tr(' · 미실행 또는 같은 이름이 여러 개입니다. 실행 후 새로고침/직접 선택하세요.'))
        self.last_render=None;self.render()
        self.bind_game()
    def bind_game(self):
        import ntpath
        key=self.game.get();pid=self.game_map.get(key)
        identity=process_identity(pid) if pid else None
        if identity and ntpath.basename(identity[0]).casefold()!=self.game_names.get(key,'').casefold():identity=None
        self.selected_process=(pid,identity)
        return identity
    def refresh_slots(self,index=0):
        self.slot.configure(values=[f'{i+1:02d} · '+(item['name'] if item else tr('빈 슬롯')) for i,item in enumerate(self.store.slots)]); self.slot.current(index)
    def slot_selected(self,event=None):
        item=self.store.slots[self.slot.current()]; self.slot_name.set(item['name'] if item else tr('게임 설정'));self.schedule_session()
    def save_prompt(self):
        name=simpledialog.askstring(tr('프리셋 저장'),tr(f'{self.slot.current()+1:02d}번 슬롯 이름\n저장하면 해당 슬롯의 설정을 교체합니다.'),initialvalue=self.slot_name.get(),parent=self.root)
        if name is not None: self.slot_name.set(name.strip()); self.save_slot()
    def save_slot(self):
        try:
            self.update_controls(); i=self.slot.current()
            from output_presets import attach
            self.store.save(i,attach(self,dict(name=self.slot_name.get(),game_exe=self.game_names.get(self.game.get(),self.desired_game),
                scope=self.scope.get(),**self._channel_fields(),input=canonical_device(self.source.get()),output=canonical_device(self.destination.get()),controls=asdict(self.controls))))
        except Exception as exc:
            messagebox.showerror(tr('프리셋 저장 실패'),tr(str(exc)),parent=self.root);return
        self.refresh_slots(i); self.notice.set(tr(f'{i+1:02d}번 저장됨 · ')+self.slot_name.get())
        self.prune_preset_links()
    def load_slot(self):
        if self.engine: return
        item=self.store.slots[self.slot.current()]
        if item is None: self.notice.set(tr('빈 슬롯입니다. 설정을 맞춘 뒤 저장을 누르세요.')); return
        from output_presets import restore
        if not restore(self,item):return
        self.desired_game=item['game_exe']; self.game.set(''); self.scope.set(item['scope'])
        self._restore_channels(item)
        self.source.set(display_device(item['input'])); self.destination.set(display_device(item['output'])); c=Controls(**item['controls'])
        self.mode.set(c.mode); self.filter_on.set(not c.bypass); self.strength.set(c.strength*100)
        self.bg.set(c.background); self.transient.set(c.transient); self.rear.set(c.rear); self.lfe.set(c.lfe); self.center.set(c.center)
        self.limiter.set(next(k for k,v in LIMITERS.items() if v==c.limiter)); self.slot_name.set(item['name'])
        self.update_controls(); self.refresh_games(); self.notice.set(tr('불러옴 · ')+item['name']+tr(' · 시작을 눌러 적용'))
        if (self.scope.get()=='device' and self.source.get() not in self.inputs) or self.destination.get() not in self.outputs:
            self.status.set(tr('저장한 장치가 없습니다. 연결 설정에서 직접 선택하세요.'))
    def open_connection(self):
        if self.connection and self.connection.winfo_exists(): self.connection.lift(); return
        win=tk.Toplevel(self.root); self.connection=win; win.title(tr('연결 설정 · 도움말')); win.configure(bg=palette(win).card); win.geometry('660x660'); win.transient(self.root)
        area=ttk.Frame(win,padding=24); area.pack(fill='both',expand=True)
        ttk.Label(area,text=tr('연결 설정'),font=('맑은 고딕',15,'bold')).pack(anchor='w',pady=(0,15))
        actions=ttk.Frame(area);actions.pack(fill='x')
        for text,command in [(tr('게임 연결'),self.link_game),(tr('연결 해제'),lambda:self.link_game(True)),(tr('슬롯 삭제'),self.delete_slot),(tr('음소거 단축키'),self.configure_shortcut)]:
            ttk.Button(actions,text=text,command=command).pack(side='left',padx=2)
        self.conn_widgets={}
        for label,var,values,key in [(tr('입력 · 장치 전체에서 사용'),self.source,self.inputs,'source'),(tr('출력 · DualSense'),self.destination,self.outputs,'output'),(tr('처리할 채널 · 메인 화면과 동일'),self._channel_variable(),list(CHANNELS),'channel')]:
            ttk.Label(area,text=label,style='Muted.TLabel').pack(anchor='w',pady=(10,6))
            box=ttk.Combobox(area,values=values,textvariable=var,state='readonly'); box.pack(fill='x'); box.bind('<<ComboboxSelected>>',lambda e:self.render()); self.conn_widgets[key]=box
        if hasattr(self,'input_summary'):
            ttk.Label(area,textvariable=self.input_summary,wraplength=584,style='Muted.TLabel').pack(anchor='w',pady=(6,0))
        self.normal_button=ttk.Radiobutton(area,text=tr('일반 모드'),variable=self.mode,value='normal',command=self.update_controls); self.normal_button.pack(anchor='w',pady=(16,3))
        ttk.Label(area,text=tr('퓨어 모드: 현재 미지원. 기존 퓨어 프리셋은 무음으로 유지됩니다.'),style='Muted.TLabel').pack(anchor='w')
        ttk.Label(area,text=tr(
            '장치 전체는 Windows 캡처 형식을 따릅니다. 게임 설정과 다를 수 있습니다.\n'
            '2채널은 좌우만 사용합니다. 추가 채널 합산과 제한은 적용되지 않습니다.\n'
            '5.1·7.1은 전면 L/R에 센터·후방·LFE를 선택해 더합니다.\n'
            '7.1(0x63f)은 후방을 켜면 후방과 측면을 좌우별로 평균해 더합니다.\n'
            '이 화면에서 Studio 필터와 귀로 듣는 소리는 바뀌지 않습니다.'),
            style='Muted.TLabel',wraplength=590).pack(anchor='w',pady=15)
        ttk.Button(area,text=tr('닫기'),command=win.destroy).pack(anchor='e'); self.render_connection()
    def render_connection(self):
        active=bool(self.engine)
        for key,w in self.conn_widgets.items():
            enabled=not active and (key=='output' or key=='source' and self.scope.get()=='device' or key=='channel')
            if key=='channel':
                ch=self.capture_channels()
                w.configure(values=self._channel_choices(ch))
                if hasattr(self,'device_channel') and str(w.cget('textvariable'))!=str(self._channel_variable()):
                    w.configure(textvariable=self._channel_variable())
                enabled=enabled and (self.scope.get()=='process' or ch in (2,6,8))
            w.configure(state='readonly' if enabled else 'disabled')
    def start(self):
        from task_exclusion import management_reason
        reason=management_reason(self)
        if reason:
            self.status.set(reason);return
        if self.closing or self.games_busy:return
        if getattr(getattr(self,'remap_panel',None),'busy',False):
            self.status.set('리매핑 작업 완료 후 시작하세요.');return
        panel=getattr(self,'studio_window',None)
        if panel is not None and panel.busy:
            self.status.set('Studio '+('작업 완료 후 시작하세요.' if LANGUAGE=='ko' else 'operation in progress. Wait before starting.'));return
        if self.engine: return
        if self.destination.get() not in self.outputs or self.scope.get()=='device' and self.source.get() not in self.inputs:
            messagebox.showerror(tr('장치 선택'),tr('연결 설정에서 입출력 장치를 선택하세요.'),parent=self.root); return
        pid=self.game_map.get(self.game.get()) if self.scope.get()=='process' else None
        if self.scope.get()=='process' and not pid:
            messagebox.showerror(tr('게임 선택'),tr('게임을 실행하고 새로고침 후 실제 게임 exe를 선택하세요.'),parent=self.root); return
        expected=None
        if pid:
            selected,expected=getattr(self,'selected_process',(None,None))
            if selected!=pid or expected is None or process_identity(pid)!=expected:
                self.status.set('선택한 게임이 종료되었거나 변경되었습니다. 목록을 새로고침하고 다시 선택하세요.');return
        preview=getattr(self,'remap_panel',None)
        if preview is not None and preview.stop_preview() is False:
            self.status.set('입력 테스트 종료가 확인되지 않았습니다. 잠시 후 다시 시작하세요.');return
        self.update_controls()
        candidate=Engine(None if self.source.get()==AUTO else self.source.get(),None if self.destination.get()==AUTO else self.destination.get(),self.controls,process_pid=pid,process_channels=CHANNELS[self.channel.get()],studio_path=panel.paths[panel.device.current()] if panel and 0<=panel.device.current()<len(panel.paths) else None,expected_process=expected)
        try:
            candidate.start(); self.engine=candidate; self.status.set(tr('연결 중…')); self.render()
        except Exception as exc: messagebox.showerror(tr('시작 실패'),tr(str(exc)),parent=self.root)
    def stop(self):
        self.intent_generation+=1
        # Revoke output before ancillary UI cancellation, which can itself fail.
        if self.engine:self.engine.stop_event.set()
        panel=getattr(self,'studio_window',None)
        if panel:panel.cancel_pending()
        if not self.engine:return True
        if not self.stopping:
            self.stopping=True
        self.status.set(tr('정지 대기 중 · 드라이버 응답을 기다립니다.'))
        return False
    def close(self):
        # Tk dialogs run a nested event loop. Repeated close clicks/timers must
        # never enter another shutdown dialog or create another retry chain.
        if getattr(self,'close_advancing',False):return
        timer=getattr(self,'close_timer',None)
        if timer:
            self.root.after_cancel(timer);self.close_timer=None
        self.close_advancing=True
        try:App._close_step(self)
        finally:self.close_advancing=False
    def _close_step(self):
        if not self.closing:
            from shutdown_cleanup import CaptureCleanup
            shutdown_phase(self, 'worker_cleanup')
            self.shutdown_started=time.monotonic();self.shutdown_detail='진행 중인 작업을 정리합니다.'
            self.capture_cleanup=CaptureCleanup();self.temporary_cleanup=CaptureCleanup(temporary=True);self.closing=True
            controller=getattr(self,'recovery_controller',None)
            cancel=getattr(controller,'cancel_for_close',None)
            if callable(cancel):cancel()
            self.shutdown_stop_errors={}
            App._request_shutdown_stops(self)
            if hasattr(self,'work_indicator'):self.work_indicator.update()
        if getattr(self,'shutdown_stop_errors',None):
            from shutdown_cleanup import record_failure
            detail='; '.join(f'{name}: {error}' for name,error in self.shutdown_stop_errors.items())
            saved=record_failure(detail)
            prompt=('정리 요청 실패 · '+detail+'\n재시도: 남은 정리 요청 다시 실행\n취소: 종료 취소 (출력 자동 재시작 없음)' if LANGUAGE=='ko' else 'Cleanup request failed: '+detail+'\nRetry: retry the remaining cleanup requests\nCancel: cancel shutdown without restarting output')
            if not saved:prompt+=('\n오류 기록 저장 실패 · 화면 내용을 보관하세요.' if LANGUAGE=='ko' else '\nCould not save the error log. Keep this message.')
            if messagebox.askretrycancel('종료 준비 실패' if LANGUAGE=='ko' else 'Shutdown cleanup failed',prompt,parent=self.root):
                App._request_shutdown_stops(self,retry=True)
                self.close_timer=self.root.after(100,self.close);return
            App._cancel_close(self);return
        if hasattr(self,'work_indicator'):self.work_indicator.update()
        games_worker=getattr(self,'games_worker',None)
        if games_worker is not None and games_worker.is_alive():
            self.shutdown_detail='게임 목록 조회 작업의 종료를 기다립니다.'
            shutdown_phase(self, 'waiting', 'game_list')
            self.close_timer=self.root.after(100,self.close);return
        recovery_thread=getattr(self,'recovery_thread',None)
        if recovery_thread is not None and recovery_thread.is_alive():
            self.shutdown_detail='연결 복구의 임시 리맵 정리 완료를 기다립니다.'
            shutdown_phase(self, 'waiting', 'recovery')
            self.close_timer=self.root.after(100,self.close);return
        if self.engine and self.engine.thread and self.engine.thread.is_alive():
            self.shutdown_detail='오디오 출력과 캡처 종료 중 · 오디오 장치 응답 대기'
            shutdown_phase(self, 'waiting', 'audio_capture')
            self.close_timer=self.root.after(100,self.close);return
        if self.studio_window.busy or getattr(getattr(self,'remap_panel',None),'busy',False):
            self.shutdown_detail='장치 설정·프로필 작업이 끝나기를 기다립니다.'
            shutdown_phase(self, 'waiting', 'studio/remap')
            self.close_timer=self.root.after(100,self.close);return
        if hasattr(self,'xbox') and (self.xbox.worker.alive or self.xbox.busy):
            detail=getattr(self.xbox,'latest_progress',self.xbox.worker.status) if self.xbox.busy else getattr(self.xbox.worker,'progress_text',self.xbox.worker.status)
            self.shutdown_detail='Xbox·관리 작업 종료 대기: '+str(detail)
            shutdown_phase(self, 'waiting', 'xbox/management')
            self.xbox.tick();self.close_timer=self.root.after(100,self.close);return
        self.shutdown_detail='가상 패드·원본 숨김 복구 확인 중'
        if hasattr(self,'xbox') and not self.xbox.finish_close():
            shutdown_phase(self, 'waiting', 'xbox_restore')
            self.close_timer=self.root.after(100,self.close);return
        self.shutdown_detail='임시 리맵을 원래 설정으로 복원 중'
        if getattr(self,'shutdown_preview_pending',False):
            self.shutdown_preview_pending=False
            try:preview_stopped=self.remap_panel.stop_preview()
            except Exception as exc:
                self.shutdown_stop_errors['preview']=str(exc)
                self.close_timer=self.root.after(100,self.close);return
            if preview_stopped is False:
                from shutdown_cleanup import record_failure
                record_failure('입력 테스트 종료 미확인 · 임시 리맵 복구 기록을 다음 실행에 남겼습니다.')
                self.temporary_cleanup.done=True
        if hasattr(self,'temporary_cleanup') and not self.temporary_cleanup.finish(self.root):
            shutdown_phase(self, 'waiting', 'temporary_remap')
            self.close_timer=self.root.after(100,self.close);return
        self.shutdown_detail='남은 게임 오디오 캡처 정리 중'
        if not self.capture_cleanup.finish(self.root):
            shutdown_phase(self, 'waiting', 'capture_cleanup')
            if getattr(self.capture_cleanup,'cancelled',False) is True:
                App._cancel_close(self);return
            self.close_timer=self.root.after(100,self.close);return
        shutdown_phase(self, 'worker_cleanup_complete')
        self.shutdown_detail='마지막 설정 저장 중'
        if hasattr(self,'work_indicator'):
            self.work_indicator.update();self.root.update_idletasks()
        if self.save_session() is False:
            note=' 오류 기록도 저장하지 못했습니다. 화면 내용을 보관하세요.' if getattr(self,'shutdown_save_recorded',True) is False else ''
            if messagebox.askretrycancel('종료 전 설정 저장 실패','마지막 설정을 저장하지 못했습니다.'+note+' 다시 시도할까요?\n취소하면 저장하지 않고 종료합니다.',parent=self.root):
                self.close_timer=self.root.after(100,self.close);return
        # Only final shutdown retires these Tk owners. Retry/cancel paths
        # above still need their completion polls and progress indication.
        if hasattr(self,'work_indicator'):self.work_indicator.close()
        diagnostic=getattr(self,'rumble_window',None)
        if diagnostic is not None:diagnostic.cancel_timer()
        for name in ('tick_timer','games_initial_timer','games_timer','session_timer','preset_error_timer','_poll_id'):
            timer=getattr(self,name,None)
            if timer is not None:
                self.root.after_cancel(timer)
                setattr(self,name,None)
        shutdown_phase(self, 'timers_stopped')
        self.close_callback()
    def _request_shutdown_stops(self,retry=False):
        preview=getattr(self,'remap_panel',None)
        actions=[('preview',lambda:preview.stop_preview() if preview is not None else True),
                 ('audio',self.stop),('shortcut',self.shortcut.stop),('battery',self.battery.close),
                 ('studio',self.studio_window.cancel_pending)]
        if hasattr(self,'xbox'):actions.append(('xbox',self.xbox.close))
        for name,action in actions:
            if retry and name not in self.shutdown_stop_errors:continue
            try:
                result=action()
                if name=='preview':self.shutdown_preview_pending=result is False
                if name=='shortcut' and result is False:raise RuntimeError('음소거 단축키 정리 미확인: '+str(self.shortcut.status))
                self.shutdown_stop_errors.pop(name,None)
            except Exception as exc:self.shutdown_stop_errors[name]=str(exc)
    def _cancel_close(self):
        self.closing=False;self.close_timer=None
        self.device_read_after_stop=False;self.shared_read_pending=False
        self.shutdown_detail=('종료 취소 · 남은 정리 오류를 확인하고 종료를 다시 시도하세요.' if LANGUAGE=='ko' else 'Shutdown cancelled. Check the remaining cleanup error and try closing again.') if getattr(self,'shutdown_stop_errors',None) else ('종료 취소 · 정리되지 않은 오디오는 연결 복구 후 다시 시작하세요.' if LANGUAGE=='ko' else 'Shutdown cancelled. Recover the connection before restarting unconfirmed audio.')
        self.status.set(self.shutdown_detail)
        battery=getattr(self,'battery',None)
        if battery is not None:battery.resume()
        App._resume_game_lookup(self)
        self.last_render=None;self.render()
        timer=getattr(self,'tick_timer',None)
        if timer:self.root.after_cancel(timer)
        self.tick_timer=self.root.after(1000,self.tick)
        resumed=getattr(self,'shutdown_cancelled',None)
        if callable(resumed):resumed()
    def tick(self):
        # A transient UI/diagnostic error must not permanently stop all lifecycle
        # polling. Keep the next callback even if one component fails this tick.
        timer=getattr(self,'tick_timer',None)
        if timer:self.root.after_cancel(timer)
        self.tick_timer=None
        try:App._tick(self)
        except Exception as exc:
            from remap_diagnostics import log
            log('화면 상태 갱신 실패 · 다음 주기에 재시도: '+str(exc))
        finally:
            if not self.closing:
                try:self.tick_timer=self.root.after(1000,self.tick)
                except tk.TclError:pass  # Window already destroyed.
    def _tick(self):
        if hasattr(self,'work_indicator'):self.work_indicator.update()
        if hasattr(self,'xbox'):self.xbox.tick()
        self.update_common_controls()
        if hasattr(self,'remap_panel'):self.remap_panel.update_availability()
        if self.closing:return
        if self.engine and self.engine.thread and not self.engine.thread.is_alive():
            guard=getattr(self.engine,'guard',None)
            if guard is not None and guard.connection=='absent':
                from guard_ui_sync import sync
                sync(self.studio_window,guard)
            self.last_engine_stats=self.engine.stats()
            self.status.set(tr(self.engine.status));self.engine=None;self.stopping=False;self.last_render=None;self.render()
            if getattr(self,'device_read_after_stop',False):
                self.device_read_after_stop=False;self.refresh_device()
        panel=self.studio_window
        from task_exclusion import management_busy
        if self.engine and self.engine.guard:
            guard=self.engine.guard
            observation=(id(self.engine),guard.revision,guard.connection)
            if observation!=getattr(self,'guard_observation',None):
                if not panel.busy and not self.remap_panel.busy and not management_busy(self):
                    from guard_ui_sync import sync
                    sync(panel,guard);self.guard_observation=observation
        from automatic_recovery import tick as retry_recovery
        retry_recovery(self)
        # Reuse this existing timer. Battery workers only run every 5 min.
        panel=getattr(self,'studio_window',None);preferred=self.battery.preferred;panel_busy=False
        if panel is not None and panel.win.winfo_exists():
            panel_busy=panel.busy;d=panel.device.current()
            if 0<=d<len(panel.paths):preferred=panel.paths[d]
        self.battery.tick(paused=management_busy(self) or self.root.state()=='iconic' or panel_busy or '--smoke-test' in sys.argv,preferred=preferred)
        if self.root.state()!='iconic':
            text=battery_text(self.battery,LANGUAGE)
            if self.battery_label.cget('text')!=text:self.battery_label.configure(text=text)
            self.battery_icon.show(self.battery)
        # No animation or live plots; no hidden/minimized statistics work.
        if self.engine and self.root.state()!='iconic':
            from task_exclusion import recovery_busy
            if not recovery_busy(self):self.status.set(tr(self.engine.status)+f' · {self.engine.capture_channels}ch / mask {self.engine.capture_layout!s}')
            self.render()
        if self.features.value['shortcut']['enabled'] and self.root.state()!='iconic':
            self.notice.set(tr('음소거 단축키')+' · '+tr(self.shortcut.status))


def smoke(app,report):
    from types import SimpleNamespace
    results={"default_limiter_hard":app.controls.limiter=="hard", "channel_order": [w.cget("text") for w in app.channel_labels]==[tr("후방 L / R"),tr("센터 · 대사도 포함"),tr("LFE 저음")]}
    app.scope.set('process'); app.channel.set(list(CHANNELS)[0]); app.center.set(True); app.rear.set(True); app.lfe.set(True); app.filter_on.set(True); app.strength.set(73); app.limiter.set(tr('초과분 자르기')); app.update_controls()
    results['six_channel_enabled']=all(s.enabled for s in app.mix_switches) and str(app.limiter_box['state'])=='readonly'
    app.filter_switch.invoke()
    results['filter_off_maps_to_bypass']=app.controls.bypass and all(str(w['state'])=='disabled' for w in app.filter_widgets) and app.controls.rear and app.controls.lfe
    app.filter_switch.invoke()
    results['filter_on_maps_to_processing']=not app.controls.bypass
    app.channel.set(list(CHANNELS)[1]); app.render()
    app.mix_switches[0].invoke()
    results['center_enabled_six']=len(app.mix_switches)==3 and app.controls.center
    results['two_channel_disabled']=all(not s.enabled for s in app.mix_switches) and str(app.limiter_box['state'])=='disabled' and app.rear.get() and app.center.get() and not app.controls.bypass
    app.device_channel_cache.clear(); app.channel.set(list(CHANNELS)[0]); app.scope.set('device'); app.source.set(AUTO); app.render()
    results['unknown_device_five_one_configurable']=all(s.enabled for s in app.mix_switches) and app.capture_channels() is None
    app.engine=SimpleNamespace(capture_channels=2); app.render()
    results['actual_device_two_disabled']=all(not s.enabled for s in app.mix_switches)
    app.engine.capture_channels=6; app.render()
    results['actual_device_six_enabled']=all(s.enabled for s in app.mix_switches)
    app.engine=None; app.scope.set('process'); app.channel.set(list(CHANNELS)[0]); app.update_controls()
    if '--preset-test-path' in sys.argv:
        app.slot_name.set(tr('UI 시험')); app.desired_game='test_game.exe'; app.save_slot()
        app.filter_on.set(False); app.strength.set(12); app.center.set(False); app.rear.set(False); app.lfe.set(False); app.limiter.set(tr('부드러운 제한')); app.update_controls(); app.load_slot()
        results['preset_roundtrip']=app.filter_on.get() and app.strength.get()==73 and app.rear.get() and app.lfe.get() and app.center.get() and app.controls.center and app.controls.limiter=='hard' and app.desired_game=='test_game.exe'
    app.toggle_details(); app.root.update_idletasks()
    clipped=[]
    def bounds(widget):
        for child in widget.winfo_children():
            if child.winfo_viewable() and not isinstance(child,tk.Toplevel):
                x=child.winfo_rootx()-app.viewport.body.winfo_rootx(); y=child.winfo_rooty()-app.viewport.body.winfo_rooty()
                if x<0 or y<0 or x+child.winfo_width()>app.viewport.body.winfo_width()+1 or y+child.winfo_height()>app.viewport.body.winfo_height()+1:
                    clipped.append(str(child))
                bounds(child)
    bounds(app.viewport.body)
    results['scrollable_content_fits']=app.viewport.body.winfo_height()>=app.viewport.body.winfo_reqheight()
    results['widgets_outside_window']=clipped
    app.open_connection(); app.root.update_idletasks()
    app.scope.set('process'); app.render()
    results['process_connection_fields']=str(app.conn_widgets['source']['state'])=='disabled' and str(app.conn_widgets['channel']['state'])=='readonly'
    app.scope.set('device'); app.render()
    results['device_connection_fields']=str(app.conn_widgets['source']['state'])=='readonly' and str(app.conn_widgets['channel']['state'])=='readonly'
    app.connection.destroy(); app.connection=None
    results.update(language=LANGUAGE,controls=asdict(app.controls),tk_window_created=True,audio_started=False,width=app.root.winfo_width(),height=app.root.winfo_height(),requested_height=app.root.winfo_reqheight(),inputs=app.inputs,outputs=app.outputs,preset_slots=SLOT_COUNT)
    app.open_studio(); app.root.update_idletasks()
    panel=app.studio_window
    results['process_sort_options']=set(PROCESS_SORT.values())=={'name','cpu','audio'}
    results['battery_label_present']=app.battery_label.winfo_exists()==1
    results['studio_panel_embedded']=panel.embedded and not isinstance(panel.win,tk.Toplevel)
    results['studio_strength_order']=panel.strength_order==['gain','intensity','trigger']
    results['battery_icon_present']=app.battery_icon.winfo_exists()==1
    results['studio_dialog_fits']=panel.win.winfo_reqheight()<=panel.win.winfo_height()
    required=[app.start_button,app.stop_button,app.details_button,app.order_box,app.battery_icon,panel.status_label,panel.choice,panel.intensity_scale]+[e['scale'] for e in panel.extra.values()]
    results['required_controls_visible']=all(w.winfo_ismapped() and w.winfo_height()>=w.winfo_reqheight() and w.winfo_width()>10 for w in required)
    results['natural_height_fits']=app.root.winfo_reqheight()<=app.root.winfo_height()
    results['studio_extra_initially_disabled']=all(str(e['apply']['state'])=='disabled' for e in panel.extra.values())
    results['studio_strength_initially_disabled']=str(panel.intensity_apply['state'])=='disabled'
    results['studio_apply_initially_disabled']=str(panel.apply['state'])=='disabled'
    import hid
    results['hid_module_available']=hasattr(hid,'device')
    report.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    return results


def main():
    from ui_viewport import enable_dpi_scaling
    enable_dpi_scaling()
    root=tk.Tk(); lock=None
    try:
        lock=InstanceLock(); app=App(root)
    except Exception as exc:
        if '--smoke-test' in sys.argv:
            Path(sys.argv[sys.argv.index('--smoke-test')+1]).write_text(json.dumps({'error':str(exc)},ensure_ascii=False),encoding='utf-8')
        else: messagebox.showerror(tr('실행 실패'),tr(str(exc)),parent=root)
        if lock: lock.close()
        root.destroy(); return
    app.close_callback=lambda:(lock.close(),root.destroy())
    def close():app.close()
    root.protocol('WM_DELETE_WINDOW',close)
    if '--smoke-test' in sys.argv:
        report=Path(sys.argv[sys.argv.index('--smoke-test')+1])
        def run_smoke():
            try: smoke(app,report)
            except Exception as exc: report.write_text(json.dumps({'error':str(exc)},ensure_ascii=False),encoding='utf-8')
            finally: close()
        root.after(2000,run_smoke)
    if '--silent-probe-report' in sys.argv:
        report=Path(sys.argv[sys.argv.index('--silent-probe-report')+1])
        def begin_probe():
            try:
                app.engine=Engine(controls=Controls(bypass=True),silent=True); app.engine.start()
                root.after(8000,end_probe)
            except Exception as exc:
                report.write_text(json.dumps({'error':str(exc)},ensure_ascii=False),encoding='utf-8'); close()
        def end_probe():
            if app.engine:
                app.engine.stop(); report.write_text(json.dumps(app.engine.stats(),ensure_ascii=False,indent=2),encoding='utf-8')
            close()
        root.after(100,begin_probe)
    if '--process-probe-report' in sys.argv:
        report=Path(sys.argv[sys.argv.index('--process-probe-report')+1])
        def process_probe():
            import time
            from process_audio import ProcessCaptureStream
            stream=None
            try:
                stream=ProcessCaptureStream(os.getpid(),6); until=time.perf_counter()+2; frames=0
                while time.perf_counter()<until:
                    if stream.get_read_available()>=480: stream.read(480); frames+=480
                    else: time.sleep(.001)
                result=dict(process_api_opened=True,frames=frames,channels=6,drops=stream.drops,stale=stream.stale,dongle_output=False,audio_recorded=False)
            except Exception as exc: result=dict(error=str(exc))
            finally:
                if stream: stream.close()
            report.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8'); close()
        root.after(100,process_probe)
    root.mainloop()

if __name__=='__main__': main()
