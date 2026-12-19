"""On-demand Studio UI. HID work never runs on the audio or Tk thread."""
import queue
import time
import threading
from copy import deepcopy
import tkinter as tk
from tkinter import ttk
from localization import LANGUAGE
from studio_slots import devices, run_device
from device_read_state import retry as retry_device_read, selected_path

def msg(ko,en): return ko.replace('동글','Pico 2 W') if LANGUAGE=='ko' else en

def validate_studio_preset(value):
    from device_settings import OPTIONS, encode_settings
    if (not isinstance(value,dict) or set(value)!={'strengths','options'}
            or not isinstance(value['strengths'],dict) or not isinstance(value['options'],dict)
            or set(value['strengths'])-{'gain','intensity','trigger'}
            or set(value['options'])-set(OPTIONS)
            or not (value['strengths'] or value['options'])):
        raise ValueError('Studio 게임 프리셋 형식 오류')
    encode_settings({**value['strengths'],**value['options']})

class StudioWindow:
    def __init__(self,app,parent=None,auto_read=True,controls_parent=None,profile_parent=None):
        self.app=app; self.busy=False; self.slots=[]; self.paths=[]; self.queue=queue.Queue(); self.connected=False; self.intensity_known=False; self.generation=0; self.poll_id=None; self.edit_id=None; self.startup_id=None; self.confirmed={};self.profile=None;self.ah=None;self.cancelled=threading.Event()
        self.embedded=parent is not None
        self.slot_match=None
        self.slot_match_path=None
        self.slot_match_kind='previous'
        if self.embedded:
            self.win=ttk.Frame(parent);self.win.pack(fill='both',expand=True)
        else:
            self.win=tk.Toplevel(app.root);self.win.title(msg('Studio 설정','Studio settings'))
            self.win.geometry('520x720');self.win.minsize(500,720);self.win.protocol('WM_DELETE_WINDOW',self.close)
        box=ttk.Frame(self.win,padding=0 if self.embedded else 18);box.pack(fill='both',expand=True)
        self.wrapped=[]
        def note(text,pady=(5,0)):
            label=ttk.Label(box,text=text,wraplength=440,style='Muted.TLabel');label.pack(anchor='w',fill='x',pady=pady);self.wrapped.append(label);return label
        heading=ttk.Frame(box);heading.pack(fill='x',pady=(0,10))
        ttk.Label(heading,text=msg('Studio 동글 설정','Studio dongle settings'),style='Heading.TLabel').pack(side='left')
        from device_settings_ui import DeviceSettingsWindow
        from ui_help import help_icon
        help_icon(heading,msg('강도는 슬라이더에서 손을 놓으면 현재 장치에 적용됩니다. 프로필 불러오기는 전체 설정을 바꿉니다. PC 게임 프리셋과 Studio 저장 슬롯은 별개입니다.','Sliders apply on release. Loading a profile replaces device settings. PC game presets and Studio slots are separate.'))
        controls=controls_parent or box
        dr=ttk.Frame(controls);dr.pack(side='left' if controls_parent is not None else 'top',fill='x',padx=4)
        self.device=ttk.Combobox(dr,state='readonly',width=34 if controls_parent is not None else 18);self.device.pack(side='left',fill='x',expand=True)
        self.device.bind('<<ComboboxSelected>>',self.invalidate)
        self.refresh=ttk.Button(dr,text=msg('연결 확인·설정 읽기','Read device'),command=getattr(app,'refresh_device',self.discover));self.refresh.pack(side='left',padx=(6,0))
        from connection_recovery import request as recover_connection
        self.recover=ttk.Button(dr,text=msg('연결 복구','Recover connection'),command=lambda:recover_connection(app));self.recover.pack(side='left',padx=(6,0))
        help_icon(dr,msg('입력이나 설정 화면이 응답하지 않을 때 사용하세요. 오디오·Xbox·입력 테스트를 정지하고 임시 리맵을 복원합니다. 연결된 Studio 저장 슬롯이 있으면 저장본을 불러오고, 슬롯이 없으면 현재 설정을 다시 읽습니다. 미적용 편집은 취소하며 저장된 프로필·프리셋은 지우지 않습니다. 완료 후 오디오와 Xbox는 직접 시작하세요. 작업 중에도 복구 요청을 받으며, USB가 빠져 있으면 재연결을 기다립니다. 시간 초과 시 로딩 대신 사유를 표시합니다.','Stops audio, Xbox and input testing and restores temporary mappings. It reloads the active Studio slot if there is one and reads the current device settings otherwise. Unsaved edits are discarded; saved profiles and presets are preserved. Start audio and Xbox manually afterwards. A pending request waits for device reconnection. Timeouts show a reason.'))
        if profile_parent is None:self.loaded_label=note(msg('현재 장치 설정 · 조회 전','Current device settings · not read yet'),(10,6))
        else:
            self.loaded_label=ttk.Label(profile_parent,text=msg('현재 장치 설정 · 조회 전','Current device settings · not read yet'),style='Muted.TLabel');self.loaded_label.pack(side='left',anchor='w')
        row=ttk.Frame(controls);row.pack(side='left' if controls_parent is not None else 'top',fill='x',padx=4)
        self.choice=ttk.Combobox(row,state='disabled',width=22);self.choice.pack(side='left',fill='x',expand=True)
        self.apply=ttk.Button(row,text=msg('프로필 불러오기','Load profile'),command=getattr(app,'load_device_profile',self.activate),state='disabled');self.apply.pack(side='left',padx=(6,0))
        self.choice.bind('<<ComboboxSelected>>',self.selection)
        note(msg('오디오 정지 후 설정·저장하세요.','Stop audio before applying or saving.'),(0,0))
        self.extra={};self.strength_order=[]
        for key,title,description,lo,hi in (
            ('gain',msg('햅틱 전체 강도 (Gain) 조절','Overall haptics strength (Gain)'),msg('100~200% · 네이티브·오디오햅틱 모두에 영향','100–200% · affects native and audio-derived haptics'),1,2),
            ('intensity',msg('오디오햅틱 강도','Audio-haptics strength'),msg('Studio Intensity · PC 억제 강도와 별개','Studio Intensity · separate from PC suppression'),0,200),
            ('trigger',msg('적응형 트리거 강도 감소','Adaptive-trigger strength reduction'),msg('좌우 공통 · 10은 최대 감소 요청. 효과에 따라 적용되지 않을 수 있습니다.','Both sides · 10 requests maximum reduction. Some effects may not respond.'),0,10)):
            self.strength_order.append(key)
            title_row=ttk.Frame(box);title_row.pack(fill='x',pady=(8,2))
            ttk.Label(title_row,text=title).pack(side='left');help_icon(title_row,description)
            row=ttk.Frame(box);row.pack(fill='x');value=tk.DoubleVar(value=100 if key=='intensity' else lo)
            scale=ttk.Scale(row,from_=lo,to=hi,variable=value,state='disabled');scale.pack(side='left',fill='x',expand=True)
            number=ttk.Label(row,text='—',width=7,anchor='e');number.pack(side='left',padx=(8,0))
            if key=='intensity':
                self.intensity_value=value;self.intensity_scale=scale;self.intensity_number=number
                value.trace_add('write',lambda *args:self.intensity_number.configure(text=f'{round(self.intensity_value.get())}%'))
                self.intensity_read=ttk.Button(row,command=self.read_intensity,state='disabled')
                self.intensity_apply=ttk.Button(row,command=self.apply_intensity,state='disabled')
            else:
                value.trace_add('write',lambda *a,k=key:self.extra_number(k))
                read=ttk.Button(row,command=lambda k=key:self.extra_task(k,False),state='disabled')
                apply=ttk.Button(row,command=lambda k=key:self.extra_task(k,True),state='disabled')
                self.extra[key]=dict(value=value,scale=scale,number=number,read=read,apply=apply,known=False)
            self.bind_strength(scale,key)
        self.preset_pending=None
        page=getattr(app,'studio_page',None)
        if not isinstance(page,ttk.Frame):
            page=box
            ttk.Separator(box).pack(fill='x',pady=(18,10))
        else:
            ttk.Label(page,text='Studio 출력 설정',style='Heading.TLabel').pack(anchor='w')
            preset_row=ttk.Frame(page)
            preset_row.pack(fill='x',pady=(12,8))
            self.preset_label=ttk.Label(preset_row,text='게임 프리셋에 저장된 Studio 값이 없습니다.',wraplength=435,style='Muted.TLabel')
            self.preset_label.pack(side='left')
            self.preset_load=ttk.Button(preset_row,text='화면에 불러오기',command=self.load_staged,state='disabled')
            self.preset_load.pack(side='left',padx=5)
            self.preset_clear=ttk.Button(preset_row,text='대기 취소',command=lambda:self.stage_preset(None),state='disabled')
            self.preset_clear.pack(side='left')
            help_icon(preset_row,'게임 프리셋은 조회한 강도와 장치 설정만 PC에 보관합니다. 현재 장치와 설정을 읽은 뒤 화면에 불러오세요. 장치 기록은 현재 프로필에 저장에서 따로 확인합니다.')
            ttk.Separator(page).pack(fill='x',pady=(4,16))
        self.settings_dialog=DeviceSettingsWindow(self,parent=page)
        if page is not box:
            self.preset_alert=ttk.Label(box,style='Warning.TLabel')
            self.preset_alert.pack(anchor='w')
        self.status=tk.StringVar(value=msg('조회 버튼을 누르세요.','Select Refresh.'))
        self.status_label=note('');self.status_label.configure(textvariable=self.status)
        box.bind('<Configure>',lambda event:[w.configure(wraplength=max(200,event.width-4)) for w in self.wrapped])
        self.win.bind('<Destroy>',self.destroyed,add='+')
        if auto_read:self.startup_id=self.win.after(100,self.initial_read)
    def preset_snapshot(self):
        if self.preset_pending is not None:
            return deepcopy(self.preset_pending)
        if not self.profile or not self.connected or self.current_path() is None:
            return None
        strengths={}
        if self.intensity_known:strengths['intensity']=round(self.intensity_value.get())
        for key,entry in self.extra.items():
            if entry['known']:
                value=entry['value'].get()
                strengths[key]=round(value,2) if key=='gain' else round(value)
        settings=self.settings_dialog
        options={}
        if settings.data and settings.data['path']==self.current_path() and settings.data['profile']==self.profile:
            options=dict(settings.data['values'])
            options.update(settings.edits())
        if not strengths and not options:return None
        result=dict(strengths=strengths,options=options)
        validate_studio_preset(result)
        return result

    def stage_preset(self,value):
        # A game link must never issue writes or replace the verified device snapshot.
        if value is not None:validate_studio_preset(value)
        self.cancel_edit()
        self.preset_pending=deepcopy(value)
        if not hasattr(self,'preset_load'):return
        for button in (self.preset_load,self.preset_clear):
            button.configure(state='normal' if value else 'disabled')
        labels={'gain':'Gain','intensity':'감도','trigger':'트리거 감소','polling':'폴링',
                'idle_minutes':'대기(분)','never_disconnect':'해제 방지'}
        summary='  ·  '.join(f'{labels[k]} {v}' for group in ('strengths','options')
                            for k,v in value[group].items()) if value else ''
        self.preset_label.configure(text=summary or '불러오기 대기 중인 Studio 값이 없습니다.')
        self.preset_alert.configure(text='게임 프리셋의 Studio 값이 대기 중입니다. 출력 설정에서 확인하세요.' if value else '')

    def load_staged(self):
        values=self.preset_pending
        settings=self.settings_dialog
        if not values:return
        if not settings.ready(True) or not self.connected or not self.profile or self.current_path() is None:
            self.app.status.set('오디오와 장치 작업을 정지하고 Studio 장치를 읽어 주세요.')
            return
        current=self.preset_pending
        try:
            self.preset_pending=None
            read=self.preset_snapshot()
        finally:
            self.preset_pending=current
        if not read or any(set(values[group])-set(read[group]) for group in values):
            self.app.status.set('장치 연결 확인과 설정 다시 읽기를 마친 뒤 불러오세요.')
            return
        self.cancel_edit()
        for key,value in values['strengths'].items():
            (self.intensity_value if key=='intensity' else self.extra[key]['value']).set(value)
        options=values['options']
        if 'polling' in options:settings.rate.current(options['polling'])
        if 'idle_minutes' in options:
            settings.idle_value.set(options['idle_minutes'])
            settings.minutes.set(str(options['idle_minutes']))
        if 'never_disconnect' in options:settings.never.set(bool(options['never_disconnect']))
        self.stage_preset(None)
        self.app.status.set('Studio 화면에 불러왔습니다. 장치 적용은 설정 확인 후 현재 프로필에 저장을 누르세요.')

    def destroyed(self,event):
        if event.widget is not self.win:return
        self.cancelled.set();self.generation+=1
        for name in ('startup_id','poll_id','edit_id'):
            timer=getattr(self,name)
            if timer:
                try:self.win.after_cancel(timer)
                except tk.TclError:pass
            setattr(self,name,None)
    def initial_read(self):
        self.startup_id=None
        getattr(self.app,'refresh_device',self.discover)()
    def bind_strength(self,widget,key):
        widget.bind('<ButtonRelease-1>',lambda e:self.schedule_strength(key,40))
        widget.bind('<KeyRelease>',lambda e:self.schedule_strength(key,300))
    def cancel_edit(self):
        if self.edit_id:self.win.after_cancel(self.edit_id);self.edit_id=None
    def schedule_strength(self,key,delay=40):
        if self.busy:return
        self.cancel_edit();self.edit_id=self.win.after(delay,lambda:self.commit_strength(key))
    def commit_strength(self,key):
        self.edit_id=None
        if self.busy or not self.connected or self.profile is None:return
        value=round(self.intensity_value.get()) if key=='intensity' else round(self.extra[key]['value'].get(),2) if key=='gain' else round(self.extra[key]['value'].get())
        if value==self.confirmed.get(key):return
        if key=='intensity':self.apply_intensity()
        else:self.extra_task(key,True)
    def read_strengths(self):
        d=self.device.current()
        if not 0<=d<len(self.paths):return
        path=self.paths[d]
        def read():return self.io(path,action='read_strengths')
        self.task('strengths',read,readonly=True)
    def show_profile(self,profile):
        if profile is not None:self.profile_observed_at=time.monotonic()
        previous=self.profile
        if previous is not None and (profile is None or (previous.get('index'),previous.get('name'))!=(profile.get('index'),profile.get('name'))):
            self.cancel_edit();self.confirmed.clear();self.intensity_known=False;self.ah=None
            self.intensity_number.configure(text='—')
            for entry in self.extra.values():
                entry['known']=False;entry['number'].configure(text='—')
            self.strength_state()
        self.profile=profile
        inline=getattr(self,'settings_dialog',None)
        if inline:inline.update_profile(profile)
        if profile is None:
            self.clear_slot_match()
        elif profile['index'] is not None:
            self.clear_slot_match()
            idx=profile['index']
            if 0<=idx<len(self.slots) and self.slots[idx].state=='saved':self.choice.current(idx)
        self.loaded_label.configure(text=self.profile_caption(profile))
    def current_path(self):
        index=self.device.current()
        return self.paths[index] if 0<=index<len(self.paths) else None
    def profile_caption(self,profile):
        if profile is None:
            return msg('현재 장치 설정 조회 실패 · 다시 읽으세요.','Current device settings unavailable · read again.')
        idx,name=profile.get('index'),profile.get('name','')
        if idx is not None:
            text=msg('현재 적용 프로필: ','Current slot: ')+f'{idx+1:02d} · '+(name or msg('이름 없음','Unnamed'))
            if idx>=10:text+=msg(' · 1~10 목록 밖',' · outside slots 1–10')
        elif self.slot_match is not None and self.slot_match_path==self.current_path():
            slot=self.slot_match
            names={
                'current':('현재 설정과 일치하는 슬롯: ','Slot matching current settings: '),
                'base':('임시 리맵 적용 전 일치 슬롯: ','Slot matching settings before temporary remap: '),
                'previous':('최근 확인한 일치 슬롯: ','Last matching slot: '),
            }
            text=msg(*names[self.slot_match_kind])+f'{slot.index+1:02d} · '+(slot.name or msg('이름 없음','Unnamed'))
        else:
            text=msg('현재 장치 설정 사용 중 · 슬롯 번호 미확인','Using current device settings · slot number unavailable')
            if name:text+=' · '+name
        if profile.get('edited'):text+=msg(' (수정됨)',' (edited)')
        return text
    def clear_slot_match(self):
        if self.slot_match is None:return
        self.slot_match=None
        self.slot_match_path=None
        self.slot_match_kind='previous'
        self.loaded_label.configure(text=self.profile_caption(self.profile))
    def mark_previous_slot_match(self):
        if self.slot_match is None:return
        self.slot_match_kind='previous'
        self.loaded_label.configure(text=self.profile_caption(self.profile))
    def set_slot_match(self,path,match):
        from studio_slot_match import SlotMatch
        if path!=self.current_path():return
        if self.profile is not None and self.profile.get('index') is not None:return
        if isinstance(match,SlotMatch):
            self.slot_match,self.slot_match_path=match,path
            self.slot_match_kind='base' if match.temporary_base else 'current'
            self.loaded_label.configure(text=self.profile_caption(self.profile))
        else:self.mark_previous_slot_match()
    def query_slot_match(self,path):
        try:return self.io(path,action='match_slot')
        except (OSError,ValueError,RuntimeError) as exc:
            from remap_diagnostics import log
            log('Studio 슬롯 비교 보류 · '+str(exc))
            return None
    def refresh_slot_match_after_xbox(self,path):
        """One silent comparison after a clean stop; do not reload other settings."""
        from task_exclusion import management_busy
        if getattr(self.app,'closing',False) or self.app.engine is not None or path!=self.current_path():
            return True
        remap=getattr(self.app,'remap_panel',None)
        if self.busy or getattr(remap,'busy',False) or management_busy(self.app):
            return False
        if not self.connected or self.profile is None or self.profile.get('index') is not None:
            return True
        if self.slot_match_path==path and self.slot_match_kind=='current':
            return True
        if getattr(remap,'preview_timer',None) is not None:return True
        self.task('slot_lookup',lambda:(path,self.query_slot_match(path)),readonly=True)
        return True
    def sync_remap_profile(self,profile):
        # Reuse the verified macro snapshot; no extra idle device queries.
        previous=self.profile
        changed=previous is None or (previous.get('index'),previous.get('name'))!=(profile.get('index'),profile.get('name'))
        self.show_profile(profile)
        self.connected=True
        self.strength_state();self.selection()
        if changed:self.read_strengths()
    def extra_number(self,key):
        e=self.extra[key];v=e['value'].get();e['number'].configure(text=f'{round(v*100)}%' if key=='gain' else str(round(v)))
    def extra_task(self,key,write):
        d=self.device.current();e=self.extra[key]
        if self.busy or not self.connected or not 0<=d<len(self.paths) or (write and (not e['known'] or self.profile is None)):return
        value=(round(e['value'].get(),2) if key=='gain' else round(e['value'].get())) if write else None
        action=('set_' if write else 'read_')+key
        self.task(key,lambda:self.io(self.paths[d],action=action,value=value),readonly=not write)
    def io(self,path,index=None,action=None,value=None):
        token=self.cancelled
        return run_device(path,index,action,value,valid=lambda:not token.is_set() and not getattr(self.app,'closing',False),
                          expected_profile=self.profile if action and action.startswith('set_') else None)
    def cancel_pending(self):
        self.cancel_edit();self.cancelled.set();self.generation+=1
    def close(self):
        if self.busy:
            self.status.set(msg('장치 응답을 기다린 뒤 닫아 주세요.','Wait for the device operation before closing.'));return
        self.cancel_edit()
        if self.startup_id:self.win.after_cancel(self.startup_id)
        if self.poll_id:self.win.after_cancel(self.poll_id)
        self.win.destroy()
    def invalidate(self,event=None,*,keep_slot_match=False):
        self.query_profile_hint=None
        if keep_slot_match:self.slot_match_kind='previous'
        else:self.clear_slot_match()
        self.cancel_pending();self.confirmed.clear();self.profile=None;self.ah=None
        inline=getattr(self,'settings_dialog',None)
        if inline and inline.embedded:
            inline.invalidate()
        if hasattr(self.app,"shortcut"):self.app.shortcut.stop()
        self.loaded_label.configure(text=msg('현재 장치 설정 · 재조회 필요','Current device settings · refresh required'))
        for e in self.extra.values():
            e['known']=False;e['number'].configure(text='—')
            for w in ('scale','read','apply'):e[w].configure(state='disabled')
        self.generation+=1
        self.connected=False;self.intensity_known=False;self.intensity_scale.configure(state='disabled');self.intensity_read.configure(state='disabled');self.intensity_apply.configure(state='disabled');self.intensity_number.configure(text='—');self.slots=[];self.choice.set('');self.choice.configure(values=[],state='disabled');self.apply.configure(state='disabled')
    def selection(self,event=None):
        from task_exclusion import management_busy
        i=self.choice.current(); enabled=self.connected and not self.busy and not management_busy(self.app) and 0<=i<len(self.slots) and self.slots[i].state=='saved'
        self.apply.configure(state='normal' if enabled else 'disabled')
    def task(self,kind,fn,readonly=False):
        from task_exclusion import source_settings_blocked
        if source_settings_blocked(self.app) and not readonly:
            self.status.set('Xbox를 끈 뒤 장치 설정을 변경하세요. 복구 기록이 남았다면 Xbox 문제 해결에서 먼저 복원하세요.');return
        from task_exclusion import management_busy
        if management_busy(self.app,readonly=readonly):
            self.status.set('Xbox 시작·종료 또는 드라이버 관리 작업이 끝난 뒤 진행하세요.');return
        if self.busy or getattr(self.app,"closing",False):return
        if getattr(getattr(self.app,'remap_panel',None),'busy',False):
            self.status.set(msg('리매핑 작업 완료 후 진행하세요.','Wait for the remapping operation.'));return
        if hasattr(self.app,'remap_panel') and self.app.remap_panel.stop_preview() is False:
            self.status.set('입력 테스트 정리 후 다시 시도하세요.');return
        if kind=='activate':self.clear_slot_match()
        elif not readonly:self.mark_previous_slot_match()
        if hasattr(self.app,'xbox'):self.app.xbox.pause()
        self.cancel_edit()
        self.generation+=1
        generation=self.generation;self.cancelled=threading.Event()
        self.active_generation=generation
        self.operation_started=time.monotonic()
        self.task_kind=kind
        self.busy=True;self.refresh.configure(state='disabled');self.apply.configure(state='disabled');self.device.configure(state='disabled');self.choice.configure(state='disabled')
        self.intensity_scale.configure(state='disabled');self.intensity_apply.configure(state='disabled');self.intensity_read.configure(state='disabled')
        for e in self.extra.values():
            for w in ('scale','read','apply'):e[w].configure(state='disabled')
        self.status.set(msg('처리 중…','Working…'))
        from xbox_settings_job import bind
        binding=bind(self.app)
        target_path=selected_path(self.app)
        def work():
            try:
                from xbox_settings_job import run
                self.queue.put((generation,kind,run(self.app,fn,binding,readonly=readonly,path=target_path),None))
            except Exception as exc:self.queue.put((generation,kind,None,str(exc)))
        try:threading.Thread(target=work,daemon=True).start()
        except Exception as exc:self.queue.put((generation,kind,None,'작업 시작 실패: '+str(exc)))
        if self.poll_id is None:self.poll_id=self.win.after(100,self.poll)
    def discover(self,*,restore=True,preferred_path=None):
        if self.busy or getattr(getattr(self.app,'remap_panel',None),'busy',False):return
        # Explicit discovery can retry a retained observer handle. Other reads
        # and writes remain gated; an ordinary live shortcut is unchanged.
        shortcut=getattr(self.app,'shortcut',None)
        if not getattr(self.app,'closing',False) and getattr(shortcut,'device_cleanup_pending',False) is True:
            if shortcut.stop() is False:
                self.status.set(msg('음소거 단축키 장치 정리 후 다시 시도하세요.','Retry after mute shortcut input cleanup.'));return
        from task_exclusion import management_busy
        if getattr(self.app,'closing',False) or management_busy(self.app,readonly=True):
            self.status.set('Xbox 시작·종료 또는 관리 작업이 끝난 뒤 조회하세요.');return
        preview=getattr(self.app,'remap_panel',None)
        if preview is not None and preview.stop_preview() is False:
            self.status.set('입력 테스트 정리 후 다시 시도하세요.');return
        if self.app.engine is not None:self.app.stop()
        path=self.current_path()
        keep_match=(restore and self.connected and path is not None and self.slot_match_path==path
                    and preferred_path in (None,path) and path not in getattr(self.app,'disconnected_paths',()))
        self.invalidate(keep_slot_match=keep_match)
        self.recovery_warning=None
        if restore and preferred_path is None:preferred_path=getattr(self.app,'reconnect_path',None)
        if not restore:
            self.task('recovered_devices',lambda:(preferred_path,devices()),readonly=True)
            return
        lost_paths=tuple(getattr(self.app,'disconnected_paths',()))
        def query():
            worker=getattr(getattr(self.app,'xbox',None),'worker',None)
            if not getattr(worker,'alive',False):
                from connection_recovery import release_retained_outputs
                release_retained_outputs(worker)
                # Explicit refresh is also the recovery entry point after a
                # disconnected shutdown. Restore only our journals.
                from xbox_backend import pending_cleanup,recover_pending
                import hidhide
                warnings=[]
                try:
                    if pending_cleanup():recover_pending()
                    if hidhide.pending(hidhide.journal_path()) or hidhide.pending(hidhide.access_path()):hidhide.recover_all()
                except Exception as exc:warnings.append(str(exc))
                rows=devices()
                paths=[r['path'] for r in rows]
                from temporary_remap import recover_previous,release
                # End confirmed disconnected sessions only after the old Xbox
                # and settings owners have stopped. Keep journals if absent.
                for path in lost_paths:release(path)
                targets=paths if preferred_path is None else [p for p in paths if p==preferred_path]
                if targets:
                    from xbox_remap_session import pending,recover,recover_all
                    try:
                        if preferred_path is not None:
                            if pending(preferred_path):recover(preferred_path,preserve_current=True)
                        elif pending():recover_all(connected_only=True,preserve_current=True,connected_paths=paths)
                    except Exception as exc:warnings.append(str(exc))
                    # Only prior-run temporary edits; never undo this session's
                    # active temporary settings or an uncertain flash save.
                    warnings.extend(recover_previous(targets))
                    if worker and getattr(worker,'path',None) in (None,*targets) and not warnings:
                        worker.clear_cleanup_kinds({'remap','hide','access','backend'})
                self.recovery_warning=' · '.join(warnings) or None
                return rows
            return devices()
        if preferred_path is None:self.task('devices',query,readonly=True)
        else:self.task('recovered_devices',lambda:(preferred_path,query()),readonly=True)
    def target_changed(self,event=None):
        if hasattr(self.app,'shared_read_pending'):self.app.shared_read_pending=True
        # Selecting a new HID target revokes the old engine's run intent too.
        # Read-only discovery may continue after cancellation; it never restarts audio.
        if self.app.engine is not None:self.app.stop()
        path=selected_path(self.app)
        lost=path is not None and path in getattr(self.app,'disconnected_paths',())
        self.app.reconnect_path=path if lost else None
        self.invalidate()
        worker=getattr(getattr(self.app,'xbox',None),'worker',None)
        if getattr(worker,'alive',False) is True and worker.path!=path:
            retry_device_read(self.app);return
        if lost:self.discover(preferred_path=path)
        else:self.read()
    def read(self):
        i=self.device.current()
        if 0<=i<len(self.paths):
            self.query_profile_hint=None
            path=self.paths[i];generation=self.generation+1
            if self.slot_match_path!=path:self.clear_slot_match()
            else:self.mark_previous_slot_match()
            worker=getattr(getattr(self.app,'xbox',None),'worker',None)
            allow_match=self.app.engine is None and getattr(worker,'alive',False) is not True
            def first():
                try:profile=self.io(path,action='read_profile')
                except Exception:profile=None
                self.queue.put((generation,'profile_hint',profile,None))
                slots=self.io(path)
                if allow_match and profile is not None and profile['index'] is None and any(slot.state!='unavailable' for slot in slots):
                    self.queue.put((generation,'slot_match',(path,self.query_slot_match(path)),None))
                return slots
            self.task('slots',first,readonly=True)
    def read_intensity(self):
        d=self.device.current()
        if self.connected and 0<=d<len(self.paths):self.task('intensity',lambda:self.io(self.paths[d],action='read_intensity'),readonly=True)
    def apply_intensity(self):
        d=self.device.current()
        if not self.connected or not self.intensity_known or self.profile is None or not 0<=d<len(self.paths):return
        value=round(float(self.intensity_value.get()))
        self.task('intensity',lambda:self.io(self.paths[d],action='set_intensity',value=value))
    def strength_state(self):
        from task_exclusion import management_busy
        busy=self.busy or management_busy(self.app)
        for e in self.extra.values():
            e['read'].configure(state='normal' if self.connected and not busy else 'disabled')
            for w in ('scale','apply'):e[w].configure(state='normal' if self.connected and not busy and e['known'] and self.profile is not None else 'disabled')
        self.intensity_read.configure(state='normal' if self.connected and not busy else 'disabled')
        state='normal' if self.connected and self.intensity_known and self.profile is not None and not busy else 'disabled'
        self.intensity_scale.configure(state=state);self.intensity_apply.configure(state=state)
    def activate(self):
        if not self.connected:return
        if self.app.engine is not None:
            self.status.set(msg('메인 화면에서 오디오를 정지한 뒤 적용하세요.','Stop audio in the main window before applying.'));return
        i=self.choice.current();d=self.device.current()
        if not (0<=i<len(self.slots) and self.slots[i].state=='saved' and 0<=d<len(self.paths)):return
        self.task('activate',lambda:self.io(self.paths[d],i))
    def poll(self):
        if self.poll_id:self.win.after_cancel(self.poll_id)
        self.poll_id=None
        if not self.win.winfo_exists():return
        try:
            while True:
                generation,kind,result,error=self.queue.get_nowait()
                if kind not in ('profile_hint','slot_match'):break
                if generation==self.generation:
                    if kind=='slot_match':self.set_slot_match(*result)
                    else:
                        self.query_profile_hint=result
                        self.show_profile(result)
        except queue.Empty:pass
        else:
            if generation!=self.generation:
                if generation!=getattr(self,'active_generation',generation):
                    if self.busy and self.poll_id is None:self.poll_id=self.win.after(100,self.poll)
                    return
                retry_device_read(self.app)
                self.busy=False;self.invalidate();self.refresh.configure(state='normal');self.device.configure(state='readonly')
                self.status.set(msg('취소됨 · 전송된 쓰기 결과는 미확인, 다시 조회하세요.','Cancelled; any sent write is unconfirmed. Refresh.'))
                if kind=='extension':self.extension_done(None,'작업 취소 · 다시 설정을 읽으세요.')
                self.strength_state();return
            self.busy=False;self.refresh.configure(state='normal');self.device.configure(state='readonly')
            if error and kind=='slot_lookup':
                self.mark_previous_slot_match()
                self.status.set(msg('슬롯 비교 미완료','Slot comparison did not complete'))
            elif error:
                from firmware_compat import terminal
                if terminal(error):
                    from device_read_state import unsupported
                    unsupported(self.app,error)
                else:
                    retry_device_read(self.app)
                    self.invalidate()
                from remap_diagnostics import log
                log('Studio 조회/작업 실패 · '+kind+' · '+str(error))
                self.status.set(msg('실패/결과 미확인: ','Failed / outcome unconfirmed: ')+error)
                if kind=='extension':self.extension_done(None,error)
            elif kind=='extension':self.extension_done(result,None)
            elif kind=='slot_lookup':
                self.set_slot_match(*result)
                self.status.set(msg('현재 슬롯 표시 확인 완료','Slot display refreshed'))
            elif kind in ('devices','recovered_devices'):
                previous_index=self.device.current()
                previous_path=self.paths[previous_index] if 0<=previous_index<len(self.paths) else None
                if kind=='recovered_devices':previous_path,result=result
                self.paths=[d['path'] for d in result]
                self.device.configure(values=[f"{i+1}. {d.get('product_string') or 'HID'}" for i,d in enumerate(result)])
                if kind=='recovered_devices' and previous_path not in self.paths:
                    self.device.set('');retry_device_read(self.app)
                    self.status.set('복구한 Pico를 찾지 못했습니다. 다른 장치로 전환하지 않았습니다.')
                elif self.paths:
                    self.device.current(self.paths.index(previous_path) if previous_path in self.paths else 0);self.status.set(msg('장치를 선택하고 조회하세요.','Select a device and read its slots.'))
                    self.device.bind('<<ComboboxSelected>>',self.target_changed)
                    if len(self.paths)==1 or previous_path in self.paths:self.read()
                    else:self.device.set('')
                else:
                    retry_device_read(self.app)
                    self.status.set(msg('연결된 후보 장치가 없습니다.','No candidate device connected.'))
            elif kind=='slots':
                self.connected=any(s.state!='unavailable' for s in result);self.slots=result;self.choice.configure(values=[s.label() for s in result],state='readonly');self.choice.set('');self.selection()
                if not self.connected:retry_device_read(self.app)
                self.status.set(msg('동글에서 읽었습니다. 목록 선택만으로는 적용되지 않습니다.','Read from dongle. Selecting a row does not apply it.'))
                if self.connected:self.read_strengths()
            elif kind=='strengths':
                values,errors=result
                profile=values.pop('profile',None)
                hint=getattr(self,'query_profile_hint',None)
                self.query_profile_hint=None
                # A name hint may remain visible, but it cannot authorize
                # writes when the strength query could not confirm the slot.
                self.show_profile(profile)
                self.ah=values.pop('ah',None)
                if hasattr(self.app,'sync_shortcut'):self.app.sync_shortcut()
                self.connected=bool(values) or self.connected
                for key in ('intensity','gain','trigger'):
                    if key in values:continue
                    self.confirmed.pop(key,None)
                    if key=='intensity':self.intensity_known=False;self.intensity_number.configure(text='—')
                    else:self.extra[key]['known']=False;self.extra[key]['number'].configure(text='—')
                for key,value in values.items():
                    self.confirmed[key]=round(value,2) if key=='gain' else value
                    if key=='intensity':self.intensity_known=True;self.intensity_value.set(value)
                    else:self.extra[key]['known']=True;self.extra[key]['value'].set(value)
                if profile is None and hint and hint.get('name'):
                    self.loaded_label.configure(text=msg('마지막 조회 프로필: ','Last read profile: ')+hint['name']+msg(' · 재확인 대기',' · awaiting confirmation'))
                if self.profile is None:retry_device_read(self.app)
                from firmware_compat import terminal
                if terminal(getattr(self,'recovery_warning','')):
                    from device_read_state import unsupported
                    unsupported(self.app,self.recovery_warning)
                worker=getattr(getattr(self.app,'xbox',None),'worker',None)
                if worker and not worker.alive and getattr(worker,'path',None) in (None,selected_path(self.app)) and self.connected and self.profile is not None and not getattr(self,'recovery_warning',None):
                    worker.run_error=None;worker.clear_cleanup_kinds(set())
                self.choice.configure(state='readonly' if self.slots else 'disabled');self.selection()
                self.status.set(msg('강도 준비 완료 · 슬라이더에서 손을 놓으면 적용됩니다.','Strength controls ready. Release a slider to apply.') if not errors else msg('일부 강도 조회 실패 · 새로고침으로 재시도: ','Some controls unavailable; refresh to retry: ')+', '.join(errors))
            elif kind in self.extra:
                self.loaded_label.configure(text=self.loaded_label.cget('text').replace(' (수정됨)','').replace(' (edited)','')+msg(' (수정됨)',' (edited)'))
                self.confirmed[kind]=round(result,2) if kind=='gain' else result
                e=self.extra[kind];e['known']=True;e['value'].set(result);self.selection()
                self.choice.configure(state='readonly' if self.slots else 'disabled')
                self.status.set(msg('현재 동글 설정을 확인했습니다.','Current dongle setting verified.'))
                self.read_strengths()
            elif kind=='intensity':
                self.loaded_label.configure(text=self.loaded_label.cget('text').replace(' (수정됨)','').replace(' (edited)','')+msg(' (수정됨)',' (edited)'))
                self.confirmed['intensity']=result
                self.connected=True;self.intensity_known=True;self.intensity_value.set(result);self.strength_state();self.selection()
                self.choice.configure(state='readonly' if self.slots else 'disabled')
                self.status.set(msg('현재 동글 강도: ','Current dongle strength: ')+str(result)+'%')
                self.read_strengths()
            else:
                self.invalidate()
                text=msg('적용 완료: ','Applied: ')+result['slot'].label()
                if result['deferred']:text+=msg(' · 전원 재연결 후 유지 여부 미확인',' · Persistence deferred')
                if result['reconnect']:text+=msg(' · USB 설정 반영에 동글 재연결 필요. 재연결 후 다시 조회하세요.',' · Reconnect dongle for USB settings, then refresh.')
                self.status.set(text)
                # The flag describes pending USB options, not loss of the HID
                # connection. Verify the loaded RAM profile even when it is set.
                self.read()
        self.strength_state()
        if not self.busy and getattr(self,'recovery_warning',None):
            self.status.set('설정 조회 완료 · 리맵 복구 확인 필요: '+self.recovery_warning)
        if not self.busy and hasattr(self.app,'finish_device_read'):self.app.finish_device_read()
        # No idle polling or strength reads. Only pending operations wake this timer.
        if self.busy and self.poll_id is None:self.poll_id=self.win.after(100,self.poll)
