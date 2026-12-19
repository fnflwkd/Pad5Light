"""On-demand native Tk macro editor; no background input monitoring."""
from ps_policy import ps_rows
from pathlib import Path
import queue
import threading
import time
from collections import deque
import tkinter as tk
from tkinter import ttk, messagebox
from tkinter import font as tkfont
from remap_connection import Applied, apply_connected, apply_common_connected
from key_capture import KeyCapture, event_key
from remap_state import has_pending_edits
from pad_theme import LIGHT, palette
from ui_viewport import place_popup, message_area
from remapping import BUTTONS, OUTPUTS, GYRO_OUTPUTS, EMPTY, describe, editable, make_record, keys_text, device_operation, make_swipe, is_swipe, SWIPE_DIRECTIONS, easy_swipe

OUTPUT_LABELS={'×':'✕','Keyboard':'키보드','Mouse left':'마우스 왼쪽 클릭','Mouse right':'마우스 오른쪽 클릭',
    'Mouse middle':'마우스 휠 클릭','Wheel up':'휠 위로','Wheel down':'휠 아래로',
    'Touchpad':'터치패드 클릭','Create':'공유 버튼','Options':'옵션 버튼',
    'Gyro toggle':'자이로 토글','Gyro off':'자이로 끄기','Gyro on':'자이로 켜기'}

def history_lines(names,measure,width,rows=4):
    lines=[];line=''
    for name in names:
        label=name
        while measure(label)>width and len(label)>1:label=label[:-2]+'…'
        candidate=line+'  ·  '+label if line else label
        if line and measure(candidate)>width:lines.append(line);line=label
        else:line=candidate
    if line:lines.append(line)
    return lines[-rows:]

class PicoKey(str):
    """Preserve key names while distinguishing them from controller events."""

class OutputChoice(ttk.Combobox):
    """Readable labels while keeping protocol names stable."""
    def __init__(self,parent,**kwargs):
        kwargs['values']=[OUTPUT_LABELS.get(v,v) for v in OUTPUTS]
        super().__init__(parent,**kwargs)
    def get(self):
        label=super().get()
        return next((key for key,value in OUTPUT_LABELS.items() if value==label),label)
    def set(self,value):super().set(OUTPUT_LABELS.get(value,value))

class RemapPanel:
    def __init__(self,app,parent):
        self.app=app;self.busy=False;self.snapshot=None;self.edit_baseline=None;self.path=None
        self.rows=[EMPTY]*32;self.disabled=0xffffffff;self.results=queue.Queue()
        from remap_presets import RemapPresets
        self.preset_store=RemapPresets(app.store.path.parent/'remap_presets.json')
        self.gesture=0;self.preview_mask=0;self.preview_timer=None
        from input_preview import InputPreview
        self.preview=InputPreview();self.device_preview=self.preview;self.preview_mode='device'
        from keyboard_preview import KeyboardPreview
        self.keyboard_preview=KeyboardPreview();self.recent_inputs=deque(maxlen=32);self.history_drawn=None;self.keyboard_notice=''
        self.swipe_group=None;self.dialogs={}
        self.selected_button=5;self.capture=KeyCapture();self.pending_keyboard=False
        self.frame=ttk.Frame(parent,padding=6);self.frame.pack(fill='both',expand=True)
        self.status=tk.StringVar(value='Pico 2 W에서 읽은 후 패드의 버튼을 선택하세요.')
        self.enabled=tk.BooleanVar(value=True);self.hold=tk.BooleanVar(value=True);self.replace=tk.BooleanVar(value=True)
        self.common_apply=tk.BooleanVar();self.progress=queue.Queue()
        self.ps_enabled=tk.BooleanVar();self.keys=tk.StringVar();self.label=tk.StringVar()
        self.inputs=[tk.BooleanVar() for _ in BUTTONS]
        self.selection_title=tk.StringVar(value='× 버튼')
        self.mapping_summary=tk.StringVar(value='기본 동작')
        self.preset_index=0;self.preset_name=tk.StringVar(value='프리셋 1')
        from ui_help import help_icon, attach_help
        from xbox_turbo import SourceTurboPanel
        main=self.frame
        self.in_test=False
        self.touch_start=None
        self.pad_mode='패드'
        header=ttk.Frame(main,padding=(6,6));header.pack(fill='x')
        ttk.Label(header,text='PC 프리셋',font=('맑은 고딕',10,'bold')).pack(side='left')
        help_icon(header,'이 PC에 보관할 슬롯을 선택합니다. 이름을 바꾼 뒤 PC에 저장하세요.\n불러온 설정은 임시 적용 또는 Pico에 저장을 눌러야 패드에 반영됩니다.')
        self.preset_buttons=[]
        for i in range(4):
            b=ttk.Button(header,width=3,command=lambda j=i:self.choose_preset(j))
            attach_help(b,lambda j=i:f'{j+1:02}  '+(self.preset_store.slots[j] or {}).get('name','빈 프리셋'))
            b.pack(side='left',padx=2)
            self.preset_buttons.append(b)
        ttk.Entry(header,textvariable=self.preset_name,width=13).pack(side='left',padx=5,expand=True,fill='x')
        self.save_preset_button=ttk.Button(header,text='PC에 저장',command=self.save_preset)
        self.save_preset_button.pack(side='left',padx=(0,12))
        self.preview_button=tk.Button(header,text='입력 테스트 시작',command=self.toggle_preview,width=18,
                                      font=('맑은 고딕',9,'bold'),relief='flat',padx=3,pady=6)
        self.preview_button.pack(side='left')
        help_icon(header,'오디오햅틱을 정지한 뒤 시작하세요. PC가 받은 패드 버튼 또는 Xbox로 전달한 버튼과 Pico 키보드 입력을 보여 줍니다. 테스트를 종료하거나 탭을 옮기면 감시를 멈춥니다.')
        self.read_button=ttk.Button(header,text='리맵 다시 읽기',command=self.read)
        self.read_button.pack(side='right',padx=(6,0))

        body=ttk.Frame(main);body.pack(fill='x',pady=(5,3))
        body.columnconfigure(0,weight=3);body.columnconfigure(2,weight=2)
        left=ttk.Frame(body,padding=(6,3));left.grid(row=0,column=0,sticky='nsew')
        ttk.Separator(body,orient='vertical').grid(row=0,column=1,sticky='ns',padx=6)
        right=ttk.Frame(body,padding=(6,3));right.grid(row=0,column=2,sticky='nsew')
        right.columnconfigure(0,weight=1);right.rowconfigure(0,weight=1)
        selector=ttk.Frame(left);selector.pack(fill='x')
        self.input_title=ttk.Label(selector,text='입력 선택',font=('맑은 고딕',11,'bold'))
        self.input_title.pack(side='left')
        help_icon(selector,'그림의 버튼을 누르거나 방향키로 선택합니다. 터치패드의 클릭과 드래그는 다릅니다.\n왼쪽 또는 오른쪽 절반에서 한 손가락으로 클릭하지 않고 밀고 떼면 그 방향의 스와이프가 한 번 실행됩니다.')
        self.list_button=ttk.Button(selector,text='설정 목록',command=self.toggle_advanced)
        self.list_button.pack(side='right')
        self.swipe_tab=ttk.Button(selector,text='스와이프',command=lambda:self.show_pad('스와이프'))
        self.swipe_tab.pack(side='right',padx=4)
        self.pad_tab=ttk.Button(selector,text='패드',command=lambda:self.show_pad('패드'))
        self.pad_tab.pack(side='right')
        original=tk.PhotoImage(master=self.frame,file=str(Path(__file__).parent/'assets'/'dualsense-ui.png'))
        self.controller_image=original.zoom(3).subsample(4)
        self.history_font=tkfont.Font(root=self.frame,family='맑은 고딕',size=10,weight='bold')
        self.pad=tk.Canvas(left,width=428,height=326,highlightthickness=1,takefocus=True)
        self.pad.bind('<Button-1>',self.pad_press)
        self.pad.bind('<ButtonRelease-1>',self.pad_release)
        self.frame.bind('<Unmap>',lambda e:self.stop_preview() if e.widget is self.frame else None)
        self.frame.bind('<Destroy>',lambda e:self.stop_preview() if e.widget is self.frame else None)
        self.pad.bind('<Motion>',self.pad_hover)
        self.pad.pack(fill='x',pady=(4,2));self.pad.bind('<Configure>',self.draw_pad)
        self.pad.bind('<Left>',lambda e:self.step_button(-1))
        self.pad.bind('<Right>',lambda e:self.step_button(1))
        self.mapping_hint=ttk.Label(left,text='',width=1,anchor='center',style='Muted.TLabel')
        self.mapping_hint.pack(fill='x')

        self.monitor=tk.Canvas(right,width=288,height=355,highlightthickness=0)
        self.monitor.bind('<Configure>',lambda event:self.draw_history(force=True))
        editor=ttk.Frame(right);self.editor=editor;editor.grid(row=0,column=0,sticky='nsew')
        heading=ttk.Frame(editor);heading.pack(fill='x')
        ttk.Label(heading,text='동작 편집',font=('맑은 고딕',11,'bold')).pack(side='left')
        help_icon(heading,'입력 조건과 실행할 동작을 지정합니다. 그림의 주황색 점과 *은 아직 패드에 적용하지 않은 변경입니다. 설정 목록에서 기존 고급 매크로도 확인할 수 있습니다.')
        self.help_button=ttk.Button(heading,text='도움말',command=self.help)
        self.help_button.pack(side='right')
        summary=ttk.Frame(editor);summary.pack(fill='x',pady=(7,4))
        ttk.Label(summary,textvariable=self.selection_title,wraplength=118,width=18).pack(side='left')
        ttk.Label(summary,text=' → ',style='Accent.TLabel').pack(side='left')
        ttk.Label(summary,textvariable=self.mapping_summary,style='Accent.TLabel',wraplength=116,width=12).pack(side='left',fill='x',expand=True)
        fields=ttk.Frame(editor);fields.pack(fill='x',pady=(4,5))
        ttk.Label(fields,text='실행 동작').pack(side='left',padx=(0,8))
        self.output=OutputChoice(fields,state='readonly',width=16);self.output.set('Keyboard')
        self.output.pack(side='left',fill='x',expand=True)
        self.output.bind('<<ComboboxSelected>>',lambda e:self.output_selected())
        help_icon(fields,'자이로 켜기·끄기·토글은 Studio 1.43.0 이상에서 자이로 마우스를 먼저 설정해야 합니다. 원래 버튼 입력도 전달되며 PC 터보·토글은 사용할 수 없습니다.')
        key_line=ttk.Frame(editor);key_line.pack(fill='x')
        self.key_entry=ttk.Entry(key_line,textvariable=self.keys,width=14,state='readonly',takefocus=True)
        self.key_entry.pack(side='left',fill='x',expand=True,padx=(0,5))
        self.key_entry.bind('<Button-1>',lambda e:self.key_entry.focus_set())
        self.key_entry.bind('<KeyPress>',self.capture_press)
        self.key_entry.bind('<KeyRelease>',self.capture_release)
        self.key_entry.bind('<FocusOut>',self.capture_blur)
        ttk.Button(key_line,text='특수키·숫자패드',command=self.key_picker).pack(side='right')
        self.key_hint=ttk.Label(editor,text='',wraplength=280,width=1,style='Muted.TLabel')
        self.key_hint.pack(fill='x',pady=(4,8))
        modes=ttk.Frame(editor);modes.pack(fill='x',pady=(0,6))
        ttk.Label(modes,text='추가 기능').pack(side='left',padx=(0,8))
        self.action_mode=tk.StringVar(value='기본 키 지정')
        self.mode_choice=ttk.Combobox(modes,textvariable=self.action_mode,values=('기본 키 지정','패드 키 조합','키보드 조합'),state='readonly',width=18)
        self.mode_choice.pack(side='left',fill='x',expand=True)
        self.mode_choice.bind('<<ComboboxSelected>>',lambda e:self.action_changed())
        help_icon(modes,'패드 키 조합은 한 버튼으로 여러 버튼을 함께 누릅니다. 키보드 조합은 수정키를 포함해 최대 네 키입니다. 스와이프는 밀고 떼면 한 번 실행됩니다.')
        keep=ttk.Frame(editor);keep.pack(fill='x',pady=(2,8))
        self.keep_original=ttk.Checkbutton(keep,text='원래 버튼도 함께 누르기',variable=self.replace,onvalue=False,offvalue=True,command=self.edit)
        self.keep_original.pack(side='left')
        help_icon(keep,'✕를 A 키로 바꾼 경우 이 옵션을 켜면 ✕와 A가 함께 입력됩니다. 스와이프에는 적용되지 않습니다.')
        ttk.Button(editor,text='여러 패드 버튼 함께 누르기',command=self.chord_picker).pack(fill='x',pady=3)
        actions=ttk.Frame(editor);actions.pack(fill='x',pady=3)
        ttk.Button(actions,text='선택한 동작 초기화',command=self.clear).pack(side='left',fill='x',expand=True)
        help_icon(actions,'선택한 버튼 또는 스와이프의 리맵만 지웁니다. 임시 적용 또는 Pico에 저장을 눌러야 장치에 반영됩니다.')
        self.advanced=None
        self.table=ttk.Treeview(main,columns=('on','input','output'),show='headings',height=8,selectmode='browse')
        for key,title,width in [('on','켜짐',55),('input','입력',220),('output','출력',160)]:
            self.table.heading(key,text=title);self.table.column(key,width=width)
        self.preview_hint=ttk.Label(message_area(main,2),text='',style='Muted.TLabel',anchor='center',wraplength=700,width=1)
        self.preview_hint.pack(fill='x')
        ttk.Separator(main).pack(fill='x',pady=3)
        ps_row=ttk.Frame(main);ps_row.pack(fill='x',pady=3,padx=5)
        self.ps_check=ttk.Checkbutton(ps_row,text='Studio PS 단축키 사용',variable=self.ps_enabled,command=self.ps_changed);self.ps_check.pack(side='left')
        self.ps_help=help_icon(ps_row,'켜면 Studio의 PS 버튼 조합 단축키를 사용하며, PS 버튼 리맵은 비활성화됩니다.\n기존 리맵은 보존됩니다. 체크를 해제해도 자동으로 다시 활성화하지 않습니다.\n변경은 적용 버튼을 눌러 장치에 반영하세요.')
        self.common_check=ttk.Checkbutton(ps_row,text='모든 장치 프로필에 같은 버튼 설정 저장',variable=self.common_apply,command=self.common_changed)
        self.common_check.pack(side='left',padx=(10,0))
        help_icon(ps_row,'현재 프로필을 장치에 먼저 저장하세요. 모든 프로필 저장을 켜면 임시 적용은 사용할 수 없습니다.')
        self.turbo_button=ttk.Button(ps_row,text='터보·토글 열기',command=self.show_turbo)
        self.turbo_button.pack(side='right')
        self.turbo_box=ttk.Frame(main)
        self.turbo_panel=SourceTurboPanel(app,self.turbo_box,self)
        self.apply_bar=apply_bar=ttk.Frame(main);apply_bar.pack(fill='x',pady=4,padx=5)
        self.restore_temporary_button=None;self.retry_save_button=None
        self.troubleshoot_button=ttk.Button(apply_bar,text='리맵 문제 해결',command=self.remap_troubleshoot)
        self.troubleshoot_button.pack(side='left')
        bottom=ttk.Frame(apply_bar);self.bottom=bottom;bottom.pack(side='left',padx=5)
        ttk.Button(bottom,text='모든 버튼 기본값으로',command=self.reset_all).pack(side='left')
        self.revert_button=ttk.Button(bottom,text='편집 취소',command=self.revert);self.revert_button.pack(side='left',padx=(5,0))
        self.apply_button=ttk.Button(apply_bar,text='Pico에 저장',command=self.apply,style='Accent.TButton');self.apply_button.pack(side='right')
        self.temporary_button=ttk.Button(apply_bar,text='임시 적용',command=lambda:self.apply(temporary=True))
        self.temporary_button.pack(side='right',padx=5)
        help_icon(apply_bar,'편집 취소는 마지막으로 읽은 설정을 불러옵니다. 임시 적용은 정상 종료 때 복원되며, Pico에 저장은 장치에 기록해 다음 연결에도 유지합니다.')
        self.status_label=ttk.Label(message_area(main,3),textvariable=self.status,wraplength=700,width=1,style='Muted.TLabel');self.status_label.pack(fill='x')
        main.bind('<Configure>',self.wrap_messages,add='+')
        self._configure_colours()
        self.refresh();self.refresh_presets();self.choose_button(5)
        self.frame.bind('<Map>',lambda e:self.update_availability() if e.widget is self.frame else None)
        self.update_availability()

    def _configure_colours(self):
        c=self.colours=palette(self.frame)
        self.muted='#546783' if c is LIGHT else c.muted
        self.tile_border='#DDE5F0' if c is LIGHT else c.border
        self.pad.configure(bg=c.card,highlightbackground=c.card,highlightcolor=c.accent)
        self.monitor.configure(bg=c.card)
        self.turbo_panel.state_label.configure(foreground='#915511' if c is LIGHT else c.warning)
        self._preview_colours(self.in_test,disabled=self.preview_button.cget('state')=='disabled')

    def _preview_colours(self,active,*,disabled=False):
        c=self.colours
        background='#b83b3b' if active else c.primary
        if disabled:background='#788BA8' if c is LIGHT else c.inactive
        hover='#154CC3' if c is LIGHT else c.primary_hover
        self.preview_button.configure(background=background,foreground=c.on_primary,
                                      disabledforeground='#ECF3FF' if c is LIGHT else c.disabled,
                                      activebackground='#d14a4a' if active else hover,
                                      activeforeground=c.on_primary)

    def apply_theme(self):
        """Repaint without resetting an in-progress gesture or expiring preview input."""
        self._configure_colours()
        self._paint_pad()
        if self.in_test:self._paint_history()

    def show_turbo(self):
        if self.turbo_box.winfo_manager():
            self.turbo_box.pack_forget()
            self.turbo_button.configure(text='터보·토글 열기')
        else:
            self.turbo_box.pack(fill='x',before=self.apply_bar)
            self.turbo_button.configure(text='터보·토글 닫기')
    def remap_troubleshoot(self):
        win=self.dialog('remap_troubleshoot','리맵 문제 해결')
        if win is None:return
        box=ttk.Frame(win,padding=14);box.pack(fill='both',expand=True)
        ttk.Label(box,text='평소에는 임시 적용 / Pico에 저장만 사용하세요.',font=('맑은 고딕',11,'bold')).pack(anchor='w',pady=(0,12))
        sections=[('임시 적용 전으로 되돌리기',
            '임시 설정을 취소하고 싶거나, 종료·연결 끊김 후 원래 설정으로 돌아오지 않았을 때 사용합니다. 정상 종료 시에는 자동으로 복원합니다.',
            self.restore_temporary,'restore_temporary_button'),
            ('실패한 Pico 저장 다시 시도',
            'Pico 저장 도중 오류가 나거나 완료 여부를 확인하지 못했을 때 사용합니다. 현재 화면 편집값이 아닌, 실패 당시 저장하려던 설정을 다시 저장합니다.',
            self.retry_saved_remap,'retry_save_button')]
        for title,description,command,attr in sections:
            frame=ttk.LabelFrame(box,text=title,padding=10);frame.pack(fill='x',pady=5)
            ttk.Label(frame,text=description,wraplength=430).pack(anchor='w')
            button=ttk.Button(frame,text=title,command=command);button.pack(anchor='w',pady=(7,0));setattr(self,attr,button)
        ttk.Label(box,text='Pico를 연결한 뒤 사용하세요. 다른 설정으로 바뀌었다면 덮어쓰지 않고 중단합니다.',wraplength=450).pack(anchor='w',pady=8)
        ttk.Label(box,textvariable=self.status,wraplength=450).pack(fill='x',pady=8)
        def open_logs():
            try:
                import os
                from remap_diagnostics import folder
                path=folder();path.mkdir(parents=True,exist_ok=True);os.startfile(str(path))
            except Exception as exc:self.status.set('로그 폴더 열기 실패: '+str(exc))
        ttk.Button(box,text='로그 폴더 열기',command=open_logs).pack(anchor='w')
        ttk.Label(box,text='리맵 기록: remap.log · 단계별 소요 시간과 오류 기록',style='Muted.TLabel').pack(anchor='w',pady=(4,0))
        self.update_availability(force=True)

    def wrap_messages(self,event):
        width=max(120,event.width-8)
        for label in (self.preview_hint,self.status_label):
            if int(label.cget('wraplength'))!=width:label.configure(wraplength=width)
    def show_pad(self,mode):
        if self.in_test:return
        self.pad_mode=mode
        self.pad.focus_set()
        self.draw_pad()

    def draw_pad(self,event=None):
        self.touch_start=None
        matrix=self.pad_mode=='스와이프' and not self.in_test
        self.pad_tab.configure(style='TButton' if matrix else 'Selected.TButton')
        self.swipe_tab.configure(style='Selected.TButton' if matrix else 'TButton')
        self.mapping_hint.configure(text='현재 눌린 버튼은 주황색으로 표시됩니다.' if self.in_test else
            '장치 설정 미확인 · 다시 읽으세요.' if not self.snapshot else
            '한 손가락으로 클릭 없이 밀고 떼면 한 번 실행됩니다.' if matrix else
            '주황 점은 변경 대기 · 터치패드에서 드래그할 수 있습니다.')
        self._paint_pad()

    def _paint_pad(self):
        p=self.pad
        c=self.colours
        p.delete('all')
        self.hit_regions=[]
        self.swipe_regions=[]
        if self.pad_mode=='스와이프' and not self.in_test:
            self.draw_swipes(matrix=True)
            return
        width=max(428,p.winfo_width())
        cx=width/2
        p.create_image(cx,157,image=self.controller_image)
        positions={'↑':(113,78,12,12),'↓':(113,138,12,12),'←':(83,109,12,12),'→':(144,109,12,12),
            '□':(412,109,12,12),'×':(448,145,12,12),'○':(483,109,12,12),'△':(448,73,12,12),
            'Create':(157,55,11,13),'Options':(402,55,11,13),'Touchpad':(280,132,28,10),'터치패드 좌측 클릭':(231,76,29,12),'터치패드 우측 클릭':(329,76,29,12),
            'L3':(196,184,24,22),'R3':(365,184,24,22),'PS':(280,175,12,11),'Mute':(280,212,16,10),
            'L2':(33,-17,21,13),'L1':(99,-17,21,13),'R2':(525,-17,21,13),'R1':(458,-17,21,13)}
        caption='Xbox 출력' if self.in_test and self.preview_mode=='xbox' else 'PC 수신' if self.in_test else '터치패드에서 드래그'
        p.create_text(cx,18,text=caption,fill=self.muted,font=('맑은 고딕',9,'bold'))
        self.touch_bounds=(cx-77,47,cx+77,123)
        ready=self.edit_available()
        for i,name in enumerate(BUTTONS):
            if not name:
                self.hit_regions.append((0,0,-1,-1));continue
            x,y,rx,ry=positions[name]
            x=cx+(x-278)*.75;y=157+(y-169)*.75
            self.hit_regions.append((x,y,rx,ry))
            original,value,dirty=self.button_caption(i)
            selected=self.inputs[i].get() and not self.in_test
            blocked=i==16 and self.ps_enabled.get()
            # Event positions always identify the original button, even if a
            # different output is staged in the editor.
            shown=original
            if not self.in_test and (value or dirty) and i not in (8,9,10,11):
                label=self.button_display(i)
                if len(label)>8 and ' → ' in label:
                    before,after=label.split(' → ',1)
                    shown=before[:5]+' →\n'+(after if len(after)<=6 else after[:5]+'…')
                else:shown=label if len(label)<=8 else label[:7]+'…'
            bw=rx if i in (8,9,10,11,17,23,24) else 13 if i in (14,15,16) else 10
            bh=13 if i in (8,9,10,11) else 10
            if len(shown)>2:bw=max(bw,min(35,max(len(s) for s in shown.splitlines())*4+4))
            if '\n' in shown:bh=15
            fill,ink=self.tile_colours(i,selected,blocked,ready)
            shape=p.create_rectangle if bw>14 or bh>13 else p.create_oval
            shape(x-bw,y-bh,x+bw,y+bh,fill=fill,outline=c.on_primary if selected else self.tile_border,width=1,tags=(f'button-{i}',))
            p.create_text(x,y,text=shown,fill=ink,font=('Segoe UI Symbol' if len(shown)==1 else '맑은 고딕',10 if len(shown)==1 else 8,'bold'),tags=('mapping-label',f'mapping-{i}'))
            if i in (23,24):
                # Both themes use the same light touchpad in the controller image.
                p.create_text(x,y-bh-9,text='좌 버튼' if i==23 else '우 버튼',fill=LIGHT.fg,font=('맑은 고딕',8,'bold'),tags=('touch-half-title',))
            if dirty and not self.in_test:
                p.create_oval(x+bw-4,y-bh-4,x+bw+4,y-bh+4,fill='#EF8C23',outline=c.card)
        if not self.in_test:self.draw_swipes()

    def tile_colours(self,i,selected,blocked,ready):
        c=self.colours
        if blocked:return '#151b25','#A8B6CD'
        if self.preview_mask&(1<<i):return '#B85100','#FFFFFF'
        if selected:return c.primary,c.on_primary
        return c.soft,c.fg if self.in_test or ready else self.muted

    def monitor_view(self,active):
        self.in_test=active
        if not self.pad.winfo_exists():return
        if active:
            self.editor.grid_remove()
            self.monitor.grid(row=0,column=0,sticky='nsew')
        else:
            self.monitor.grid_remove()
            self.editor.grid()
        for widget in (self.pad_tab,self.swipe_tab,self.list_button):
            widget.configure(state='disabled' if active else 'normal')
        self.input_title.configure(text='입력 테스트' if active else '입력 선택')
        self.draw_pad()
        self.draw_history(force=True)

    def draw_history(self,force=False):
        now=time.monotonic()
        while self.recent_inputs and now-self.recent_inputs[0][0]>=2.5:self.recent_inputs.popleft()
        values=(self.preview_mask,tuple(self.recent_inputs))
        if not force and values==self.history_drawn:return
        self.history_drawn=values
        if self.in_test:self._paint_history()

    def _paint_history(self):
        p=self.monitor
        c=self.colours
        p.delete('history')
        width=max(288,p.winfo_width())
        def line(x,y,text,ink=c.fg,size=10,anchor='w'):
            p.create_text(x,y,text=text,anchor=anchor,fill=ink,font=('맑은 고딕',size,'bold'),tags='history')
        held=[name.replace('×','✕') for i,name in enumerate(BUTTONS) if name and self.preview_mask&(1<<i)]
        line(12,21,'현재 눌린 버튼',size=12)
        line(width-12,21,f'{len(held)}개',self.muted,anchor='e')
        p.create_rectangle(12,51,width-12,128,fill=c.warning_bg if held else c.soft,outline='',tags='history')
        active=history_lines(held,self.history_font.measure,width-45,3) or ['없음']
        held_ink='#964200' if c is LIGHT else c.warning
        for i,value in enumerate(active):
            line(width/2,89+(i-(len(active)-1)/2)*22,value,held_ink if held else self.muted,anchor='center')
        line(12,163,'최근 입력',size=12)
        line(width-12,163,'최근 2.5초',self.muted,anchor='e')
        names=[('Pico '+name if isinstance(name,PicoKey) else name) for _,name in self.recent_inputs]
        lines=history_lines(names,self.history_font.measure,width-36)
        for i,value in enumerate(lines or ['입력을 기다리고 있습니다.']):
            line(16,208+i*31,value,c.accent if lines else self.muted)

    def step_button(self,direction):
        if self.in_test or not self.edit_available():return
        if self.pad_mode=='스와이프':
            base=(self.gesture&7) if self.gesture else (-1 if direction>0 else 0)
            self.select_swipe(0x80|((base+direction)%8))
            return
        index=(self.selected_button+direction)%len(BUTTONS)
        while not BUTTONS[index] or index==16 and self.ps_enabled.get():index=(index+direction)%len(BUTTONS)
        self.choose_button(index)

    def pad_press(self,event):
        self.touch_start=None
        if self.in_test or not self.edit_available():return
        self.pad.focus_set()
        if self.pad_mode=='패드':
            l,t,r,b=self.touch_bounds
            if l<=event.x<=r and t<=event.y<=b:
                self.touch_start=(event.x,event.y,self.snapshot,self.path)
                return
        self.pad_click(event)

    def pad_release(self,event):
        start,self.touch_start=self.touch_start,None
        if not start or self.in_test or not self.edit_available():return
        x,y,snapshot,path=start
        if self.snapshot is not snapshot or self.path!=path:return
        dx,dy=event.x-x,event.y-y
        if max(abs(dx),abs(dy))<18:
            bit=self.pad_hit(event)
            if bit in (17,23,24) and self.pad_hit_xy(x,y)==bit:self.choose_button(bit)
            return
        l,_,r,_=self.touch_bounds
        direction=(3 if dx>0 else 2) if abs(dx)>abs(dy) else (1 if dy>0 else 0)
        self.select_swipe(0x80|direction|(4 if x>=(l+r)/2 else 0))

    def pad_hit_xy(self,x,y):
        hits=[(abs(x-a)+abs(y-b),i) for i,(a,b,rx,ry) in enumerate(self.hit_regions)
              if abs(x-a)<=rx and abs(y-b)<=ry]
        return min(hits)[1] if hits else None

    def pad_hit(self,event):
        return self.pad_hit_xy(event.x,event.y)
    def pad_click(self,event):
        if self.in_test:return
        gesture=self.swipe_hit(event)
        if gesture is not None and self.edit_available():self.select_swipe(gesture);return
        i=self.pad_hit(event)
        if i==16 and self.ps_enabled.get():return
        if i is not None and self.edit_available():self.pad.focus_set();self.choose_button(i)
    def pad_hover(self,event):
        if self.in_test:return
        button=self.pad_hit(event);gesture=self.swipe_hit(event)
        if gesture is not None and hasattr(self,'mapping_hint'):
            self.mapping_hint.configure(text=('오른쪽' if gesture&4 else '왼쪽')+' '+SWIPE_DIRECTIONS[gesture&3]+' 스와이프 → '+self.swipe_value(gesture))
        elif button is not None and hasattr(self,'mapping_hint'):
            original,value,dirty=self.button_caption(button)
            self.mapping_hint.configure(text=original+'   ·   '+self.button_display(button)+(' · 아직 적용하지 않음' if dirty else ' · 읽은/적용한 설정' if self.snapshot else ' · 장치 설정 미확인'))
        self.pad.configure(cursor='hand2' if self.edit_available() and not (button==16 and self.ps_enabled.get()) and (button is not None or gesture is not None) else '')
    def mode_changed(self):
        self.hold.set(True)
        gyro=self.output.get() in GYRO_OUTPUTS
        if gyro:self.hold.set(False);self.replace.set(False)
        pulse=gyro or bool(self.gesture) or self.action_mode.get()=='키를 순서대로 한 번 입력'
        self.keep_original.configure(state='disabled' if pulse else 'normal')
        if self.gesture:
            self.action_mode.set('키를 순서대로 한 번 입력')
            self.mode_choice.configure(state='disabled')
        else:
            self.mode_choice.configure(state='readonly')
    def button_label(self,button):
        original={'×':'✕','Mute':'음소거','Touchpad':'전체 클릭','터치패드 좌측 클릭':'좌측 클릭','터치패드 우측 클릭':'우측 클릭','Create':'공유','Options':'옵션'}.get(BUTTONS[button],BUTTONS[button])
        rows=[r for i,r in enumerate(self.rows) if not self.disabled&(1<<i) and int.from_bytes(r[:4],'little')==(1<<button)]
        if len(rows)==1 and editable(rows[0]):
            value=describe(rows[0])[1]
            return OUTPUT_LABELS.get(value,value)
        return original
    def button_value(self,rows,mask,button):
        original={'×':'✕','Mute':'음소거','Touchpad':'전체 클릭','터치패드 좌측 클릭':'좌측 클릭','터치패드 우측 클릭':'우측 클릭','Create':'공유','Options':'옵션'}.get(BUTTONS[button],BUTTONS[button])
        active=tuple(r for i,r in enumerate(rows) if not mask&(1<<i) and int.from_bytes(r[:4],'little')&(1<<button))
        if not active:return original,None,active
        if len(active)>1:
            from pad_combo import valid_group
            if valid_group(active):return original,('' if active[0][5]&4 else original+' + ')+' + '.join(describe(r)[1] for r in active),active
            return original,'여러 동작',active
        row=active[0]
        if not editable(row):return original,'고급 매크로',active
        value=OUTPUT_LABELS.get(describe(row)[1],describe(row)[1])
        if int.from_bytes(row[:4],'little')!=(1<<button):value=describe(row)[0]+' → '+value
        elif not row[5]&4:value=original+' + '+value
        return original,value,active
    def button_caption(self,button):
        original,value,active=self.button_value(self.rows,self.disabled,button)
        baseline=self.snapshot or self.edit_baseline
        previous=self.button_value(baseline.rows,baseline.disabled,button)[2] if baseline else ()
        return original,value,active!=previous
    def button_display(self,button):
        original,value,dirty=self.button_caption(button);current=value or original
        if not dirty:return current
        baseline=self.snapshot or self.edit_baseline
        if baseline:
            old_original,old_value,_=self.button_value(baseline.rows,baseline.disabled,button)
            previous=old_value or old_original
        else:previous='미확인'
        return previous+' → '+current+'*'

    def output_selected(self):
        if self.action_mode.get()=='패드 키 조합':self.action_mode.set('기본 키 지정')
        self.pending_keyboard=self.output.get()=='Keyboard' and not self.keys.get()
        self.output_changed()
        if self.output.get()!='Keyboard' or self.keys.get():self.edit()
        else:
            self.status.set('입력칸을 클릭하고 지정할 키를 누르세요. 장치에는 아직 적용되지 않습니다.')
            self.key_entry.focus_set()
        self.update_availability(force=True)
    def capture_pad_combo(self):
        try:
            self.local_ready()
            if self.gesture:raise ValueError('패드 키 조합은 한 개의 패드 버튼에 지정하세요.')
            if self.app.engine and self.xbox_test_worker() is None:raise ValueError('입력 등록 전 오디오햅틱을 정지하세요. 조합 편집 후 다시 시작할 수 있습니다.')
            from pad_combo import PAD,stage
            chord=sum(1<<j for j,v in enumerate(self.inputs) if v.get())
            if chord.bit_count()!=1:raise ValueError('조합을 실행할 버튼 한 개를 선택하세요.')
            existing=self.dialogs.get('pad_combo')
            if existing and existing.winfo_exists():existing.lift();return
            win=tk.Toplevel(self.app.root);self.dialogs['pad_combo']=win;win.title('패드 키 조합 입력');win.transient(self.app.root);win.grab_set()
            area=ttk.Frame(win,padding=16);area.pack(fill='both',expand=True)
            ttk.Label(area,text='원하는 패드 버튼들을 눌러 등록하세요. 3~4개 이상도 가능합니다.\n현재 PC에 전달되는 버튼을 모읍니다. 기존 리맵 결과가 반영될 수 있습니다.').pack(anchor='w')
            value=tk.StringVar(value='입력 받기를 누르세요.');ttk.Label(area,textvariable=value,wraplength=480).pack(fill='x',pady=12)
            collected=[];state={'timer':None,'listening':False,'armed':False,'binding':None,'armed_at':None,'preview':None,'thread':None,'deadline':None}
            capture_path=self.target()
            def valid_capture(require_input=True):
                from xbox_settings_job import validate
                if not state['listening'] or self.target()!=capture_path or self.preview_timer is None:raise RuntimeError('입력 등록이 중단됐습니다. 장치 연결을 확인하고 다시 입력 받기를 누르세요.')
                validate(self.app,state['binding'])
                if self.preview is not state['preview'] or self.preview.thread is not state['thread']:raise RuntimeError('입력 연결이 다시 시작됐습니다. 다시 입력 받기를 누르세요.')
                if self.preview.thread is not None and not self.preview.thread.is_alive():raise RuntimeError('패드 입력 연결이 끊겼습니다. 다시 입력 받기를 누르세요.')
                if not state['armed'] and time.monotonic()>state['deadline']:raise RuntimeError('입력 대기 시간이 지났습니다. 버튼을 모두 떼고 다시 입력 받기를 누르세요.')
                if require_input and self.preview_mode!='xbox' and (self.preview.last_received is None or time.monotonic()-self.preview.last_received>1.5):raise RuntimeError('새 패드 입력이 없습니다. 연결을 확인하고 다시 입력 받기를 누르세요.')
            def collect_event(name,stamp):
                name='×' if name=='✕' else name
                if state['listening'] and state['armed'] and stamp>=state['armed_at'] and name in PAD and name not in collected:collected.append(name)
            def stop():
                if state['timer'] is not None:win.after_cancel(state['timer']);state['timer']=None
                if state['listening']:self.stop_preview()
                state['listening']=False
                if getattr(self,'pad_combo_capture_event',None) is collect_event:self.pad_combo_capture_event=None
            def close():stop();win.destroy();self.choose_button(self.selected_button)
            def poll():
                state['timer']=None
                if self.app.closing or not win.winfo_exists():stop();return
                try:valid_capture(require_input=state['armed'])
                except Exception as exc:stop();value.set(str(exc));return
                mask=self.preview.state[0]
                if not state['armed']:
                    if mask==0 and self.preview.last_received is not None:state['armed']=True;state['armed_at']=time.monotonic()
                else:
                    for j,name in enumerate(BUTTONS):
                        if mask&(1<<j) and name in PAD and name not in collected:collected.append(name)
                value.set(' + '.join(collected) if collected else '버튼을 모두 뗀 뒤 원하는 버튼을 누르세요.')
                state['timer']=win.after(30,poll)
            def start():
                stop();collected.clear();state['armed']=False
                self.stop_preview();self.toggle_preview()
                if self.preview_timer is None:value.set(self.status.get());return
                from xbox_settings_job import bind
                state['binding']=bind(self.app);state['preview']=self.preview;state['thread']=self.preview.thread;state['deadline']=time.monotonic()+15;state['listening']=True;self.pad_combo_capture_event=collect_event;poll()
            def save():
                try:
                    self.local_ready();valid_capture();rows,mask=stage(self.rows,self.disabled,chord,collected,not self.replace.get())
                    stop();self.rows,self.disabled=rows,mask;self.refresh();win.destroy();self.choose_button(self.selected_button)
                    self.status.set('패드 키 조합을 준비했습니다. 임시 적용 또는 Pico에 저장을 누르세요.')
                except Exception as exc:value.set(str(exc))
            buttons=ttk.Frame(area);buttons.pack(fill='x')
            ttk.Button(buttons,text='입력 받기 / 다시 받기',command=start).pack(side='left')
            ttk.Button(buttons,text='조합 선택 완료',command=save).pack(side='right')
            ttk.Button(buttons,text='취소',command=close).pack(side='right',padx=6)
            win.protocol('WM_DELETE_WINDOW',close);place_popup(win,self.app.root)
        except Exception as exc:self.status.set(str(exc));self.choose_button(self.selected_button)

    def action_changed(self):
        if self.action_mode.get()=='패드 키 조합':
            self.capture_pad_combo();return
        if self.action_mode.get()=='키보드 조합':
            self.output.set('Keyboard');self.output_changed()
            self.pending_keyboard=not bool(self.keys.get())
            if self.keys.get():
                if self.edit() and not self.gesture:self.action_mode.set('키보드 조합')
            else:self.status.set('예: CTRL과 Q를 함께 누른 뒤 떼세요. 최대 4키를 지정할 수 있습니다.')
            self.mode_changed();self.update_availability(force=True);self.key_entry.focus_set()
            return
        if self.output.get()!='Keyboard' or self.keys.get():self.edit()
        self.mode_changed()
        if self.action_mode.get()=='키를 순서대로 한 번 입력':
            self.status.set('지정한 키를 순서대로 누르고 해제하는 1회 동작입니다(최대 4키). 시간 간격·반복 편집은 지원하지 않습니다. 원래 패드 버튼도 전달됩니다.')
    def chord_picker(self):
        win=self.dialog('chord','여러 패드 버튼 함께 누르기')
        if win is None:return
        box=ttk.Frame(win,padding=16);box.pack()
        ttk.Label(box,text='예: L1과 ✕를 함께 눌렀을 때만 실행할 동작을 추가합니다.\n키보드 CTRL+Q 같은 출력 조합은 아래의 [키보드 조합]에서 지정하세요.').grid(row=0,column=0,columnspan=5,pady=10)
        selected=[tk.BooleanVar(value=i==self.selected_button) for i in range(len(BUTTONS))]
        for i,name in enumerate(BUTTONS):
            if not name:continue
            ttk.Checkbutton(box,text=OUTPUT_LABELS.get(name,{'Mute':'음소거'}.get(name,name)),variable=selected[i]).grid(row=1+i//5,column=i%5,sticky='w',padx=8,pady=5)
        def choose():
            chord=sum(1<<i for i,v in enumerate(selected) if v.get())
            if chord.bit_count()<2:self.status.set('함께 누를 패드 버튼을 2개 이상 선택하세요.');return
            if not self.choose_trigger(chord,0):return
            self.selection_title.set('+'.join(n for i,n in enumerate(BUTTONS) if chord&(1<<i)))
            win.destroy();self.status.set('이 버튼들을 함께 눌렀을 때의 동작을 오른쪽에서 지정하세요.')
        ttk.Button(box,text='이 버튼 조합 선택',command=choose).grid(row=6,column=0,columnspan=5,pady=12)
    def choose_trigger(self,chord,gesture):
        if self.busy:return False
        self.swipe_group=None
        matches=[i for i,r in enumerate(self.rows) if r!=EMPTY and editable(r) and int.from_bytes(r[:4],'little')==chord and r[4]==gesture]
        if len(matches)>1:self.toggle_advanced();return False
        index=matches[0] if matches else next((i for i,r in enumerate(self.rows) if r==EMPTY),None)
        if index is None:self.status.set('설정 32개가 모두 사용 중입니다. 설정 목록을 확인하세요.');return False
        self.table.selection_set(str(index));self.select();self.gesture=gesture
        for i,var in enumerate(self.inputs):var.set(bool(chord&(1<<i)))
        if not matches:
            self.output.set('Keyboard');self.keys.set('');self.pending_keyboard=True
            self.action_mode.set('키를 순서대로 한 번 입력' if gesture else '기본 키 지정')
        self.mode_changed();self.output_changed();self.draw_pad();self.update_availability(force=True)
        return True
    def dialog(self,key,title):
        current=self.dialogs.get(key)
        if current is not None and current.winfo_exists():
            current.deiconify();current.lift();current.focus_set();return None
        win=tk.Toplevel(self.frame);win.withdraw();win.title(title);win.transient(self.app.root)
        self.dialogs[key]=win
        def place():
            if not win.winfo_exists():return
            place_popup(win,self.app.root);win.deiconify();win.lift();win.focus_set()
        win.after_idle(place)
        return win
    def swipe_value(self,gesture):
        rows=[r for i,r in enumerate(self.rows) if not self.disabled&(1<<i) and r[4]==gesture and is_swipe(r)]
        if not rows:return '—'
        if len(rows)!=1:return '여러개'
        return OUTPUT_LABELS.get(describe(rows[0])[1],describe(rows[0])[1])
    def draw_swipes(self,matrix=False):
        p=self.pad
        c=self.colours
        w=max(428,p.winfo_width())
        half=w//2
        if matrix:
            p.create_text(half,23,text='처음 손가락을 댄 쪽과 밀 방향을 고르세요.',fill=self.muted,font=('맑은 고딕',10))
        baseline=self.snapshot or self.edit_baseline
        for side,title in enumerate(('왼쪽','오른쪽')):
            ox=side*half
            if matrix:
                colour=c.tint if self.gesture and bool(self.gesture&4)==bool(side) else c.bg
                p.create_rectangle(ox+5,49,ox+half-5,87,fill=colour,outline='')
                p.create_text(ox+half/2,68,text=title+' 시작',fill=c.fg,font=('맑은 고딕',11,'bold'))
            else:
                p.create_text(ox+7,303,text=title,anchor='w',fill=self.muted,font=('맑은 고딕',9,'bold'))
            for direction,arrow in enumerate(('↑','↓','←','→')):
                gesture=0x80|direction|(4 if side else 0)
                selected=self.gesture==gesture
                value=self.swipe_value(gesture)
                if matrix:
                    x1=ox+5;y1=96+direction*57;x2=ox+half-5;y2=y1+47
                else:
                    step=(half-59)/4
                    x1=ox+51+step*direction;y1=288;x2=x1+step-5;y2=319
                p.create_rectangle(x1,y1,x2,y2,outline=c.accent if selected else self.tile_border,fill=c.tint if selected or value!='—' else c.soft)
                p.create_text(x1+24 if matrix else (x1+x2)/2,(y1+y2)/2,text=arrow,fill=c.accent if selected or value!='—' else c.fg,font=('Segoe UI Symbol',14,'bold'))
                if matrix:
                    label='미지정' if value=='—' else value
                    p.create_text(x1+47,(y1+y2)/2,text=label if len(label)<17 else label[:15]+'…',anchor='w',fill=c.accent if selected else self.muted,font=('맑은 고딕',9,'bold'))
                def records(rows,disabled):
                    return [r for i,r in enumerate(rows) if not disabled&(1<<i) and is_swipe(r) and r[4]==gesture]
                if records(self.rows,self.disabled)!=(records(baseline.rows,baseline.disabled) if baseline else []):
                    p.create_oval(x2-7,y1-2,x2+1,y1+6,fill='#EF8C23',outline=c.card)
                self.swipe_regions.append((gesture,x1,y1,x2,y2))
    def swipe_hit(self,event):
        return next((g for g,x1,y1,x2,y2 in getattr(self,'swipe_regions',[]) if x1<=event.x<=x2 and y1<=event.y<=y2),None)
    def select_swipe(self,gesture):
        if self.choose_trigger(0,gesture):
            self.selection_title.set(self.swipe_title(gesture))
            if self.pad_mode!='스와이프':self.show_pad('스와이프')
            self.status.set('오른쪽에서 실행할 키를 지정하세요. 한 손가락으로 밀고 떼면 한 번 실행됩니다.')
    @staticmethod
    def swipe_title(gesture):
        return ('오른쪽' if gesture&4 else '왼쪽')+' '+('↑','↓','←','→')[gesture&3]+' 스와이프'+(' · 두 손가락' if gesture&8 else '')
    def xbox_test_worker(self):
        output_gate=getattr(self.app,'output_management_reason',None)
        if callable(output_gate) and output_gate():return None
        w=getattr(getattr(self.app,'xbox',None),'worker',None)
        if not self.app.engine and w and w.alive and getattr(w,'phase',None)=='running' and not w.stop_event.is_set() and not w.paused.is_set() and not self.busy and not self.app.closing and not self.app.studio_window.busy:return w
        return None
    def start_keyboard_preview(self):
        self.keyboard_notice=''
        try:self.keyboard_preview.start(int(self.app.root.wm_frame(),0),self.target(),lambda name:self.recent_inputs.append((time.monotonic(),PicoKey(name))))
        except Exception as exc:self.keyboard_notice='Pico 키보드 표시 불가: '+str(exc)
    def toggle_preview(self):
        if self.preview_timer is not None:self.stop_preview();return
        w=self.xbox_test_worker()
        if w is not None:
            self.recent_inputs.clear();self.start_keyboard_preview()
            try:
                self.preview=w.preview;self.preview_mode='xbox';self.preview.start();self.begin_monitor()
            except Exception as exc:self.stop_preview();self.status.set('입력 테스트 시작 실패: '+str(exc))
            return
        from task_exclusion import source_settings_blocked
        if source_settings_blocked(self.app):
            self.status.set('Xbox를 끈 뒤 장치 설정을 변경하세요. 복구 기록이 남았다면 Xbox 문제 해결에서 먼저 복원하세요.');return
        from task_exclusion import management_busy
        if management_busy(self.app):
            self.status.set('드라이버 관리 작업이 끝난 뒤 입력 테스트를 시작하세요.');return
        try:
            if self.busy or self.app.closing or self.app.studio_window.busy:raise ValueError('현재 작업이 끝난 뒤 테스트하세요.')
            if self.app.engine:raise ValueError('입력 테스트는 오디오햅틱을 정지한 뒤 시작하세요.')
            if getattr(getattr(getattr(self.app,'xbox',None),'worker',None),'alive',False):
                raise ValueError('Xbox 모드를 끈 뒤 입력 테스트를 시작하세요.')
            if getattr(getattr(self.app,'shortcut',None),'thread',None) and self.app.shortcut.thread.is_alive():
                raise ValueError('연결 설정의 PC 음소거 단축키를 끈 뒤 입력 테스트를 시작하세요.')
            self.app.root.focus_set()
            self.recent_inputs.clear();self.keyboard_notice=''
            self.start_keyboard_preview()
            self.preview.start(self.target());self.begin_monitor()
        except Exception as e:
            self.stop_preview();self.status.set(str(e))
    def begin_monitor(self):
        self.preview_button.configure(text='■ 입력 테스트 종료')
        self._preview_colours(True)
        self.monitor_view(True)
        self.update_preview()
    def update_preview(self):
        self.preview_timer=None
        if self.app.closing or not self.frame.winfo_viewable():self.stop_preview();return
        xbox_test=self.preview_mode=='xbox'
        worker=self.xbox_test_worker() if xbox_test else None
        if xbox_test and (worker is None or self.preview is not worker.preview or not self.preview.enabled):
            if self.stop_preview() is not False:self.status.set('Xbox 입력 테스트 종료')
            return
        while True:
            # Xbox shutdown can clear this deque between UI reads.
            try:item=self.preview.events.popleft()
            except IndexError:break
            self.recent_inputs.append(item)
            capture=getattr(self,'pad_combo_capture_event',None)
            if capture is not None:capture(item[1],item[0])
        # Packet and keyboard events have separate producers; keep expiry chronological.
        self.recent_inputs=deque(sorted(self.recent_inputs,key=lambda item:item[0]),maxlen=32)
        mask,status=self.preview.state
        if mask!=self.preview_mask:
            changed=mask^self.preview_mask
            self.preview_mask=mask
            for i in range(len(self.inputs)):
                if changed&(1<<i):
                    fill,ink=self.tile_colours(i,False,i==16 and self.ps_enabled.get(),True)
                    self.pad.itemconfigure(f'button-{i}',fill=fill)
                    self.pad.itemconfigure(f'mapping-{i}',fill=ink)
        self.draw_history()
        received=getattr(self.preview,'last_received',None)
        age='아직 수신 없음' if received is None else f"마지막 {'출력 변경' if xbox_test else '수신'} {max(0.,time.monotonic()-received):.1f}초 전"
        hint=status+' · '+age+' · 최근 입력은 2.5초 후 사라집니다.'+(' · '+(self.keyboard_notice or self.keyboard_preview.error) if self.keyboard_notice or self.keyboard_preview.error else ' · Pico 키보드 입력 포함')
        if self.preview_hint.cget('text')!=hint:self.preview_hint.configure(text=hint)
        if self.preview.thread and not self.preview.thread.is_alive():
            input_lost=getattr(self.preview,'input_lost',False);path=getattr(self.preview,'path',None)
            self.stop_preview()
            if input_lost:
                from device_read_state import disconnected
                disconnected(self.app,path)
                self.update_availability(force=True)
            self.status.set(status);return
        self.preview_timer=self.app.root.after(50,self.update_preview)
    def stop_preview(self):
        if self.preview_timer is not None:
            self.app.root.after_cancel(self.preview_timer);self.preview_timer=None
        errors=[]
        try:
            if self.keyboard_preview.stop() is False:errors.append(self.keyboard_preview.error)
        except Exception as exc:errors.append(str(exc))
        self.recent_inputs.clear()
        try:
            if self.preview.stop() is False:errors.append(getattr(self.preview,'error',None) or '입력 테스트 종료 대기 중')
            if self.device_preview.thread and self.device_preview.thread.is_alive():errors.append('이전 입력 테스트 종료 대기 중 · 잠시 후 다시 시도하세요.')
        except Exception as exc:errors.append(str(exc))
        if self.preview_mode=='xbox':self.preview=self.device_preview
        self.preview_mode='device';self.preview_mask=0
        if hasattr(self,'preview_button') and self.preview_button.winfo_exists():
            self.preview_button.configure(text='입력 테스트 시작')
            self._preview_colours(False,disabled=self.colours is not LIGHT and self.preview_button.cget('state')=='disabled')
        if hasattr(self,'preview_hint') and self.preview_hint.winfo_exists():self.preview_hint.configure(text='패드의 버튼을 클릭하여 오른쪽에서 설정하세요.')
        if getattr(self,'in_test',False):self.monitor_view(False)
        if errors:
            from remap_diagnostics import log
            text='입력 테스트 정리 미완료: '+' · '.join(errors);self.status.set(text);log(text)
        return not errors
    def capture_press(self,event):
        if self.output.get()!='Keyboard' or not self.edit_available() or self.ps_edit_blocked():return 'break'
        self.capture.press(event_key(event))
        if self.capture.invalid:self.status.set('지원하는 키를 최대 4개까지 함께 누르세요.')
        else:self.keys.set('+'.join(self.capture.combo))
        return 'break'
    def capture_release(self,event):
        value=self.capture.release(event_key(event))
        if value:
            self.keys.set(value);self.edit()
        elif not self.capture.down:self.keys.set(keys_text(self.rows[self.index()][7:11]))
        return 'break'
    def capture_blur(self,event=None):
        if self.capture.down:self.keys.set(keys_text(self.rows[self.index()][7:11]))
        self.capture.reset()
    def key_picker(self):
        win=self.dialog('keys','특수키 · 숫자패드')
        if win is None:return
        box=ttk.Frame(win,padding=16);box.pack()
        ttk.Label(box,text='키 이름을 클릭하면 현재 버튼에 지정됩니다.').grid(row=0,column=0,columnspan=4,pady=(0,6))
        modifiers={k:tk.BooleanVar() for k in ('CTRL','SHIFT','ALT','WIN')}
        modrow=ttk.Frame(box);modrow.grid(row=1,column=0,columnspan=4,pady=(0,8))
        for k,var in modifiers.items():ttk.Checkbutton(modrow,text=k,variable=var).pack(side='left')
        names=['BACKSPACE','DELETE','TAB','ENTER','ESC','SPACE','NUMLOCK','NUMENTER','HOME','END','PAGEUP','PAGEDOWN']+[f'F{i}' for i in range(1,13)]+[f'NUM{i}' for i in range(10)]+['NUMDECIMAL','NUMADD','NUMSUBTRACT','NUMMULTIPLY','NUMDIVIDE']
        def choose(name):
            self.capture.reset();self.output.set('Keyboard');self.keys.set('+'.join([k for k,v in modifiers.items() if v.get()]+[name]))
            if self.edit():win.destroy()
        for i,name in enumerate(names):ttk.Button(box,text=name,command=lambda n=name:choose(n)).grid(row=2+i//4,column=i%4,padx=3,pady=3,sticky='ew')
    def chord_changed(self):
        self.draw_pad()
        if self.output.get()!='Keyboard' or self.keys.get():self.edit()
    def reset_all(self):
        try:
            self.local_ready(editing=False)
            if not messagebox.askyesno('모든 버튼 기본값으로','모든 버튼 변경을 끌까요?\n저장한 PC 프리셋 4개는 그대로 남습니다.\nPico 2 W에 적용을 눌러야 실제로 바뀝니다.',parent=self.app.root):return
            # Restore the read table, disable every mapping, and leave shared definitions intact.
            self.rows=list(self.snapshot.rows)
            self.disabled=0xffffffff;self.ps_enabled.set(False)
            self.refresh();self.choose_button(self.selected_button)
            self.status.set('모든 버튼 변경을 껐습니다. Pico 2 W에 적용을 눌러 마무리하세요.')
        except Exception as e:self.status.set(str(e))
    def choose_button(self,button):
        if self.busy:return
        self.gesture=0;self.swipe_group=None;self.action_mode.set('기본 키 지정')
        chord=1<<button
        matches=[i for i,r in enumerate(self.rows) if int.from_bytes(r[:4],'little')==chord and editable(r) and r!=EMPTY]
        from pad_combo import valid_group
        if len(matches)>1 and not valid_group([self.rows[i] for i in matches]):
            self.select()
            self.status.set('같은 버튼에 여러 동작이 있습니다. 전체 목록에서 선택하세요.');self.toggle_advanced();return
        index=matches[0] if matches else next((i for i,r in enumerate(self.rows) if r==EMPTY),None)
        if index is None:
            self.select()
            self.status.set('매크로 32개가 모두 사용 중입니다. 전체 목록에서 정리하세요.');return
        self.selected_button=button;self.table.selection_set(str(index));self.select(render=False)
        if not matches:
            for i,v in enumerate(self.inputs):v.set(i==button)
            self.enabled.set(True);self.hold.set(True);self.replace.set(True)
            self.output.set(BUTTONS[button] if BUTTONS[button] in OUTPUTS else 'Keyboard')
            self.keys.set('');self.label.set('');self.mapping_summary.set('기본 동작')
        self.selection_title.set({'×':'✕','Mute':'음소거','Touchpad':'전체 클릭','터치패드 좌측 클릭':'좌측 클릭','터치패드 우측 클릭':'우측 클릭'}.get(BUTTONS[button],BUTTONS[button])+' 버튼')
        self.update_availability(force=True)
    def output_changed(self):
        keyboard=self.output.get()=='Keyboard'
        self.key_entry.configure(state='readonly' if keyboard else 'disabled')
        self.key_hint.configure(text='입력칸을 클릭하고 원하는 키를 누르세요 · 조합은 함께 누르기 · 최대 4키' if keyboard else 'Pico에서 자이로 제어 · 원래 버튼 입력은 유지' if self.output.get() in GYRO_OUTPUTS else '선택한 게임패드·마우스 동작으로 변경합니다.')
    def help(self):
        messagebox.showinfo('버튼 설정 안내',
            '1. Studio 장치를 확인하고 리맵 다시 읽기를 누르세요.\n'
            '2. 패드나 스와이프에서 입력을 고른 뒤 오른쪽에 실행할 동작을 정하세요.\n'
            '3. 임시 적용 또는 Pico에 저장을 누르세요. PC 프리셋에만 저장하면 장치에 반영되지 않습니다.\n\n'
            '기본 키는 누르는 동안 유지됩니다. 키보드 조합은 CTRL+Q처럼 최대 네 키를 함께 누릅니다.\n'
            '패드 키 조합은 한 버튼으로 여러 버튼을 입력합니다. 반대로 여러 패드 버튼 함께 누르기는 '
            'L1과 ✕를 함께 눌렀을 때의 동작을 지정합니다.\n'
            '터보·토글은 Xbox 호환 모드에서만 작동하며 앱 종료 시 초기화됩니다.\n\n'
            '터치패드 좌우 클릭은 처음 닿은 위치를 사용하며 중앙은 좌우 판정에서 제외됩니다. 전체 클릭은 공통 설정입니다.\n'
            '스와이프는 왼쪽 또는 오른쪽에서 한 손가락을 클릭 없이 밀고 떼면 한 번 실행됩니다. '
            '그림의 터치패드를 드래그하거나 해당 화살표를 눌러 설정하세요.\n\n'
            '입력 테스트는 PC가 받은 버튼이나 Xbox로 전달한 버튼을 주황색으로 표시합니다. '
            'Pico의 키보드 입력도 식별할 수 있으면 최근 입력에 포함합니다. 테스트 종료나 탭 이동 시 감시를 멈춥니다.\n'
            '회색 항목은 현재 편집할 수 없습니다. 장치 연결과 오디오 실행 상태를 확인하세요.',parent=self.app.root)

    def toggle_advanced(self):
        win=self.dialog('settings','저장할 버튼 설정 목록')
        if win is None:return
        self.advanced=win;win.geometry('690x540')
        box=ttk.Frame(win,padding=16);box.pack(fill='both',expand=True)
        ttk.Label(box,text='설정을 선택하고 이 창을 닫으면 동작 편집에서 바꿀 수 있습니다.').pack(anchor='w')
        listing=ttk.Treeview(box,style='Remap.Treeview',columns=('on','input','output'),show='headings',height=12,selectmode='browse');self.advanced_list=listing
        for key,title,width in [('on','켜짐',55),('input','입력',375),('output','출력',190)]:listing.heading(key,text=title);listing.column(key,width=width,minwidth=45)
        for i,r in enumerate(self.rows):listing.insert('','end',iid=str(i),values=('✓' if not self.disabled&(1<<i) else '—',*describe(r)))
        listing.pack(fill='both',expand=True,pady=12)
        def selected(event):
            if listing.selection():self.table.selection_set(listing.selection()[0]);self.select()
        listing.bind('<<TreeviewSelect>>',selected)
        ttk.Label(box,text='패드 버튼을 누르는 조건과 그때 실행할 동작을 보여 줍니다. 장치 반영은 [Pico 2 W에 적용]을 누르세요.',wraplength=620).pack(anchor='w')
        ttk.Button(box,text='선택 완료',command=win.destroy).pack(anchor='e',pady=10)
    def refresh_presets(self):
        for i,b in enumerate(self.preset_buttons):
            b.configure(text=f'{i+1:02}',style='Selected.TButton' if i==self.preset_index else 'TButton')
    def choose_preset(self,index):
        previous=(self.preset_index,self.preset_name.get())
        self.preset_index=index;slot=self.preset_store.slots[index]
        self.preset_name.set(slot['name'] if slot else f'프리셋 {index+1}');self.refresh_presets()
        if slot:
            if not self.load_preset():
                self.preset_index=previous[0];self.preset_name.set(previous[1]);self.refresh_presets()
        else:self.status.set('빈 저장칸입니다. 현재 편집 내용을 이 프리셋에 저장할 수 있습니다.')
    def save_preset(self):
        try:
            if not self.draft_available():raise ValueError('현재 작업이 끝난 뒤 PC에 저장하세요.')
            if self.pending_keyboard:raise ValueError('미완성 키 입력을 완료하거나 편집을 취소하세요.')
            self.preset_store.save(self.preset_index,self.preset_name.get(),self.rows,self.disabled)
            self.refresh_presets();self.status.set('PC 프리셋 저장 완료 · Pico 2 W 설정은 바뀌지 않았습니다.')
        except Exception as e:self.status.set(str(e))
    def load_preset(self):
        try:
            from task_exclusion import recovery_busy
            if not self.draft_available() or recovery_busy(self.app):raise ValueError('현재 작업이 끝난 뒤 선택하세요.')
            index=self.preset_index
            snapshot=self.snapshot
            rows,disabled=self.preset_store.load(index)
            for i,r in enumerate(rows):
                if snapshot and (not editable(r) or not editable(snapshot.rows[i])) and r!=snapshot.rows[i]:
                    raise ValueError('현재 Pico 2 W의 고급 매크로와 다른 프리셋입니다. 덮어쓰기를 차단했습니다.')
            if has_pending_edits(self) and not messagebox.askyesno('프리셋 불러오기','현재 편집 내용을 선택한 프리셋으로 바꿀까요? Pico 2 W에는 아직 적용하지 않습니다.',parent=self.app.root):return
            if not self.draft_available() or recovery_busy(self.app) or self.snapshot is not snapshot or self.preset_index!=index:
                raise ValueError('확인하는 동안 장치 또는 편집 상태가 바뀌었습니다. 프리셋을 다시 선택하세요.')
            self.capture.reset()
            self.pending_keyboard=False
            self.rows=rows;self.disabled=disabled | (ps_rows(rows) if self.ps_enabled.get() else 0);self.refresh();self.choose_button(self.selected_button)
            self.status.set('프리셋을 그림에 표시했습니다. Pico 2 W에 적용 전에는 장치 설정이 바뀌지 않습니다.' if self.snapshot else '프리셋 미리보기 · 편집과 적용은 Pico 2 W에서 읽은 뒤 가능합니다.')
            return True
        except Exception as e:self.status.set(str(e))
    def target(self):
        panel=self.app.studio_window;i=panel.device.current()
        if not 0<=i<len(panel.paths):raise ValueError('오디오 탭에서 Studio Pico 2 W을 먼저 조회·선택하세요.')
        return panel.paths[i]
    def draft_available(self):
        return not (self.busy or self.app.closing or self.app.studio_window.busy)
    def edit_available(self):
        try:
            from task_exclusion import management_busy
            if management_busy(self.app):return False
            panel=self.app.studio_window
            if getattr(panel,'connected',True) is False:return False
            return self.snapshot is not None and not (self.busy or self.app.closing or panel.busy) and self.path==self.target()
        except (ValueError,AttributeError):return False
    def ps_changed(self):
        if self.ps_enabled.get():self.disabled|=ps_rows(self.rows)
        self.refresh();self.update_availability(force=True)
        self.status.set('PS 단축키 설정 변경 · 적용 버튼을 눌러 반영하세요.')
    def ps_edit_blocked(self):
        return self.ps_enabled.get() and (any(v.get() for i,v in enumerate(self.inputs) if i==16) or bool(int.from_bytes(self.rows[self.index()][:4],'little')&(1<<16)))
    def common_changed(self):
        self.update_availability(force=True)
        if self.common_apply.get() and self.snapshot and self.snapshot.profile.get('edited',True):self.status.set('현재 Studio 프로필에 미저장 설정이 있습니다. 먼저 Studio에서 저장하거나, 저장된 프로필을 불러온 뒤 PC 리매핑 프리셋을 선택하세요.')
    def update_availability(self,force=False):
        if not hasattr(self,'apply_button'):return
        observed=getattr(self.app.studio_window,'profile',None)
        previous=getattr(self,'studio_profile_at_read',observed)
        if self.snapshot is not None and not self.busy and observed is not None and previous is not None and (observed.get('index'),observed.get('name'))!=(previous.get('index'),previous.get('name')):
            self.invalidate_snapshot();self.status.set('Studio 프로필이 바뀌었습니다. Pico 2 W에서 다시 읽으세요. 이전 편집은 아직 화면에 보존되어 있습니다.')
        ready=self.edit_available()
        try:target=self.target()
        except ValueError:target=None
        from task_exclusion import management_busy,recovery_busy
        busy=bool(self.busy or self.app.closing or self.app.studio_window.busy or management_busy(self.app))
        preview_ready=self.xbox_test_worker() is not None or ready and not self.app.engine and not getattr(getattr(getattr(self.app,'xbox',None),'worker',None),'alive',False)
        from firmware_compat import gyro_supported
        firmware=getattr(self.snapshot,'firmware',None)
        gyro_ready=gyro_supported(firmware)
        if gyro_ready!=getattr(self,'output_gyro_ready',None):
            self.output.configure(values=[OUTPUT_LABELS.get(v,v) for v in OUTPUTS if v not in GYRO_OUTPUTS or gyro_ready])
            self.output_gyro_ready=gyro_ready
        draft_ready=self.draft_available()
        preset_ready=draft_ready and not recovery_busy(self.app)
        common_ready=not self.common_apply.get() or bool(self.snapshot and not self.snapshot.profile.get('edited',True) and self.snapshot.profile.get('index') is not None)
        index=self.index()
        row_editable=editable(self.rows[index])
        state=(firmware,ready,preview_ready,busy,target,draft_ready,preset_ready,common_ready,self.ps_enabled.get(),self.common_apply.get(),self.pending_keyboard,index,self.output.get(),self.gesture,self.action_mode.get(),row_editable)
        self.turbo_panel.render()
        if not force and state==getattr(self,'availability_state',None):return
        self.availability_state=state
        self.draw_pad()
        def enable_tree(parent,enabled):
            for widget in parent.winfo_children():
                if isinstance(widget,(ttk.Button,ttk.Checkbutton,ttk.Entry,ttk.Combobox)):
                    widget.configure(state=('readonly' if isinstance(widget,(ttk.Entry,ttk.Combobox)) else 'normal') if enabled else 'disabled')
                enable_tree(widget,enabled)
        editor_ready=ready and not self.ps_edit_blocked() and row_editable
        enable_tree(self.editor,editor_ready)
        self.help_button.configure(state='normal')
        enable_tree(self.bottom,ready)
        self.revert_button.configure(state='normal' if draft_ready else 'disabled')
        self.ps_check.configure(state='normal' if ready and not self.pending_keyboard else 'disabled')
        self.common_check.configure(state='normal' if ready else 'disabled')
        self.read_button.configure(state='normal' if target is not None and not busy else 'disabled')
        self.apply_button.configure(state='normal' if ready and not self.pending_keyboard and common_ready else 'disabled')
        self.temporary_button.configure(state='normal' if ready and not self.pending_keyboard and not self.common_apply.get() else 'disabled')
        for button in (self.restore_temporary_button,self.retry_save_button):
            if button is not None and button.winfo_exists():button.configure(state='normal' if target is not None and not busy else 'disabled')
        self.save_preset_button.configure(state='normal' if draft_ready and not self.pending_keyboard else 'disabled')
        for button in self.preset_buttons:button.configure(state='normal' if preset_ready else 'disabled')
        self.preview_button.configure(state='normal' if preview_ready else 'disabled')
        self._preview_colours(self.in_test,disabled=not preview_ready)
        if editor_ready:self.output_changed();self.mode_changed()
        if not preview_ready and self.preview_timer is not None:self.stop_preview()
        if self.preview_timer is None:
            self.preview_hint.configure(text='Xbox 출력 버튼과 Pico 키보드 입력을 확인할 수 있습니다.' if self.xbox_test_worker() is not None else '입력 테스트: 오디오햅틱을 정지하면 시작할 수 있습니다.' if self.app.engine else 'Studio 작업이 끝난 뒤 입력 테스트를 시작하세요.' if busy else 'Pico 2 W에서 읽으면 버튼을 선택하고 설정할 수 있습니다.' if not ready else '패드의 버튼이나 스와이프를 선택하고 오른쪽에서 동작을 설정하세요.')
    def refresh(self):
        selected=self.table.selection()
        self.table.delete(*self.table.get_children())
        for i,r in enumerate(self.rows):self.table.insert('', 'end',iid=str(i),values=('✓' if not self.disabled&(1<<i) else '—',*describe(r)))
        self.table.selection_set(selected[0] if selected else '0')
        listing=getattr(self,'advanced_list',None)
        if listing is not None and listing.winfo_exists():
            listing.delete(*listing.get_children())
            for i,r in enumerate(self.rows):listing.insert('','end',iid=str(i),values=('✓' if not self.disabled&(1<<i) else '—',*describe(r)))
    def index(self):
        selected=self.table.selection()
        if not selected:raise ValueError('행을 선택하세요.')
        return int(selected[0])
    def select(self,event=None,*,render=True):
        self.swipe_group=None
        self.pending_keyboard=False
        i=self.index();r=self.rows[i];chord=int.from_bytes(r[:4],'little')
        self.gesture=r[4] if is_swipe(r) else 0
        self.action_mode.set('기본 키 지정' if r!=EMPTY and not r[5]&2 else '키보드 조합' if len([k for k in r[7:11] if k])>1 else '기본 키 지정')
        for j,var in enumerate(self.inputs):var.set(bool(chord&(1<<j)))
        self.enabled.set(not self.disabled&(1<<i));self.hold.set(bool(r[5]&2) if r!=EMPTY else True)
        self.replace.set(bool(r[5]&4) if r!=EMPTY else True)
        self.keys.set(keys_text(r[7:11]));self.label.set(r[19:35].split(b'\0')[0].decode('ascii',errors='replace'))
        self.output.set(OUTPUTS[r[17]] if r[17]<len(OUTPUTS) else 'Keyboard')
        self.selection_title.set(describe(r)[0].replace('×','✕').replace('Mute','음소거')+('' if self.gesture else ' 버튼') if r!=EMPTY else BUTTONS[self.selected_button]+' 버튼')
        if self.gesture:self.selection_title.set(self.swipe_title(self.gesture))
        output=describe(r)[1]
        self.mapping_summary.set(OUTPUT_LABELS.get(output,output) if r!=EMPTY and not self.disabled&(1<<i) else '기본 동작')
        from pad_combo import tagged,group_indices,valid_group
        group=group_indices(self.rows,chord) if tagged(r) else []
        if group and valid_group([self.rows[j] for j in group]):
            self.action_mode.set('패드 키 조합');self.mapping_summary.set(' + '.join(describe(self.rows[j])[1] for j in group))
        if render:self.update_availability(force=True)
    def local_ready(self,editing=True):
        if editing and self.ps_edit_blocked():raise ValueError('PS 리맵을 편집하려면 Studio PS 단축키 사용을 해제하세요.')
        if not editing and self.pending_keyboard:raise ValueError('키보드 입력칸에서 지정할 키를 먼저 누르세요.')
        if self.busy or self.app.closing or self.app.studio_window.busy:raise ValueError('오디오와 Studio 작업을 정지한 뒤 편집하세요.')
        if getattr(self.app.studio_window,'connected',True) is False:raise ValueError('장치 연결을 확인하고 설정을 다시 읽어 주세요. 편집 내용은 보존됩니다.')
        if self.snapshot is None:raise ValueError('먼저 Pico 2 W에서 읽어 주세요.')
        if self.path!=self.target():raise ValueError('선택 Pico 2 W이 바뀌었습니다. 다시 읽으세요.')
        if editing and not editable(self.rows[self.index()]):raise ValueError('기존 고급 매크로는 Studio에서 편집하세요.')
    def edit(self):
        try:
            self.local_ready();i=self.index()
            if self.output.get() in GYRO_OUTPUTS:
                from firmware_compat import require_gyro
                require_gyro(self.snapshot.firmware)
            from pad_combo import tagged,group_indices
            previous=self.rows[i];chord=int.from_bytes(previous[:4],'little')
            if self.action_mode.get()=='패드 키 조합':
                from pad_combo import stage
                targets=[OUTPUTS[self.rows[j][17]] for j in group_indices(self.rows,chord)]
                self.rows,self.disabled=stage(self.rows,self.disabled,chord,targets,not self.replace.get())
                self.refresh();self.select();return True
            if tagged(previous):self.label.set('')
            pulse=self.action_mode.get()=='키를 순서대로 한 번 입력'
            record=(make_swipe(self.gesture&3,bool(self.gesture&4),bool(self.gesture&8),self.output.get(),self.keys.get()) if self.gesture else make_record(sum(1<<j for j,v in enumerate(self.inputs) if v.get()),self.output.get(),self.keys.get(),not pulse,False if pulse else self.replace.get(),self.label.get()))
            group=self.swipe_group
            if tagged(previous):
                for j in group_indices(self.rows,chord):
                    if j!=i:self.rows[j]=EMPTY;self.disabled|=1<<j
            if group is not None:
                self.rows,self.disabled=easy_swipe(self.rows,self.disabled,group,self.output.get(),self.keys.get())
            else:
                self.rows[i]=record
                self.disabled &= ~(1<<i)
            self.enabled.set(True);self.hold.set(True)
            self.refresh();self.select();self.swipe_group=group
            if group is not None:self.selection_title.set('쉬운 스와이프 · '+SWIPE_DIRECTIONS[group])
            self.status.set('설정을 준비했습니다. 임시 적용 또는 Pico에 저장을 누르면 사용할 수 있습니다.')
            return True
        except Exception as e:
            self.pending_keyboard=self.output.get()=='Keyboard'
            self.update_availability(force=True);self.status.set(str(e))
            return False
    def clear(self):
        try:
            self.local_ready();i=self.index()
            from pad_combo import tagged,group_indices
            indices=group_indices(self.rows,int.from_bytes(self.rows[i][:4],'little')) if tagged(self.rows[i]) else [i]
            indices=[j for j,r in enumerate(self.rows) if is_swipe(r) and r[4]&3==self.swipe_group] if self.swipe_group is not None else indices
            if any(not editable(self.rows[j]) for j in indices):raise ValueError('기존 고급 설정은 보존해야 합니다.')
            for j in indices:self.rows[j]=EMPTY;self.disabled|=1<<j
            self.refresh();self.choose_button(self.selected_button)
            self.status.set('선택한 리맵을 지웠습니다. 임시 적용 또는 Pico에 저장을 누르면 반영됩니다.')
        except Exception as e:self.status.set(str(e))
    def revert(self):
        if not self.draft_available():return
        baseline=self.snapshot or self.edit_baseline
        self.rows=list(baseline.rows) if baseline else [EMPTY]*32
        self.disabled=baseline.disabled if baseline else 0xffffffff
        self.ps_enabled.set(bool(baseline.ps_shortcut) if baseline else False);self.pending_keyboard=False;self.refresh();self.choose_button(self.selected_button)
    def invalidate_snapshot(self):
        if self.snapshot is not None:self.edit_baseline=self.snapshot
        self.snapshot=None
    def task(self,fn,pause_audio=False,inspect_only=False):
        from task_exclusion import source_settings_blocked
        if source_settings_blocked(self.app) and not inspect_only:
            self.status.set('Xbox를 끈 뒤 장치 설정을 변경하세요. 복구 기록이 남았다면 Xbox 문제 해결에서 먼저 복원하세요.');return
        from task_exclusion import management_reason
        reason=management_reason(self.app,readonly=inspect_only)
        if reason:
            self.status.set(reason);return
        if self.busy or self.app.closing:return
        if (self.app.engine and not pause_audio) or self.app.studio_window.busy:
            self.status.set('오디오와 Studio 작업을 정지한 뒤 진행하세요.');return
        if self.stop_preview() is False:return
        if not inspect_only:
            mark_match=getattr(self.app.studio_window,'mark_previous_slot_match',None)
            if callable(mark_match):mark_match()
        self.app.studio_window.cancel_pending()
        if hasattr(self.app,'xbox'):self.app.xbox.pause()
        from remap_diagnostics import log
        log("리맵 작업 시작 · 오디오 일시정지 요청="+str(bool(self.app.engine and pause_audio)))
        self.operation_started=time.monotonic()
        self.busy=True;self.update_availability();self.status.set('읽기/검증 중… 다른 Studio 포털은 닫아 주세요.')
        from xbox_settings_job import bind
        binding=bind(self.app)
        from device_read_state import selected_path
        target_path=selected_path(self.app)
        def work():
            try:
                from xbox_settings_job import run
                # Live reads release the lease to observe the original masks.
                if inspect_only and binding[0] is None:
                    result=run(self.app,fn,binding,readonly=True,path=target_path)
                elif inspect_only:result=run(self.app,fn,binding,path=target_path,restore_read=True)
                else:result=run(self.app,fn,binding,path=target_path)
                self.results.put((result,None))
            except Exception as e:self.results.put((None,str(e)))
        def launch():
            try:threading.Thread(target=work,daemon=True).start()
            except Exception as exc:self.results.put((None,'작업 시작 실패: '+str(exc)))
        self.audio_pause=None
        if self.app.engine and pause_audio:
            try:
                from remap_audio_pause import AudioPause
                self.audio_pause=AudioPause(self)
                self.audio_pause.wait(launch,lambda error:self.results.put((None,error)))
            except Exception as exc:self.results.put((None,'오디오 일시정지 실패: '+str(exc)))
        else:launch()
        self.app.root.after(100,self.poll)
    def poll(self):
        while not self.progress.empty():self.status.set(self.progress.get_nowait())
        try:result,error=self.results.get_nowait()
        except queue.Empty:self.app.root.after(100,self.poll);return
        from remap_diagnostics import log
        elapsed=time.monotonic()-getattr(self,"operation_started",time.monotonic())
        log(f"리맵 작업 전체 · {max(0,elapsed):.3f}초 · "+(error or "완료"))
        self.busy=False
        audio_pause=getattr(self,'audio_pause',None);self.audio_pause=None
        if getattr(self.app,'recovery_active',False):
            self.invalidate_snapshot();self.update_availability(force=True)
            self.status.set('연결 복구 요청으로 이전 작업의 화면 적용·자동 재개를 취소했습니다.');return
        if error:
            from firmware_compat import terminal
            if terminal(error):
                from device_read_state import unsupported
                unsupported(self.app,error)
                self.invalidate_snapshot();self.update_availability(force=True)
                self.status.set(str(error))
                # The firmware gate runs before any write. Keep Studio's
                # independently confirmed settings and end this retry chain.
                return
            from device_read_state import retry
            retry(self.app)
            self.app.studio_window.invalidate()
            self.invalidate_snapshot();self.update_availability(force=True)
            note='리맵 다시 읽기로 장치 상태를 확인하세요. 편집을 보관하려면 먼저 PC 프리셋에 저장하세요.'
            self.status.set('작업 중단 · '+error+' · '+note)
            from remap_diagnostics import log
            log('리맵 UI 작업 잠금 해제 · 다시 읽기 가능')
            update=getattr(self.app,'update_common_controls',None)
            if callable(update):update()
            return
        applied=result if isinstance(result,Applied) else None
        if applied:result=applied.snapshot
        self.app.studio_window.sync_remap_profile(result.profile)
        self.studio_profile_at_read=dict(result.profile)
        self.snapshot=result;self.edit_baseline=result;self.ps_enabled.set(bool(result.ps_shortcut));self.pending_keyboard=False
        from device_read_state import complete
        complete(self.app)
        self.rows=list(result.rows);self.disabled=result.disabled;self.refresh();self.choose_button(self.selected_button)
        profile=result.profile
        profile_caption=getattr(self.app.studio_window,'profile_caption',None)
        profile_label=profile_caption(profile) if callable(profile_caption) else None
        if not isinstance(profile_label,str):
            profile_label='슬롯 번호 미확인' if profile.get('index') is None else '프로필: '+(profile.get('name') or '이름 없음')
        self.status.set(applied.message if applied else '조회·검증 완료 · '+profile_label+' · 버튼을 골라 원하는 동작으로 바꾸세요.')
        self.status.set(self.status.get()+f" · {max(0,elapsed):.1f}초")
        if audio_pause and (applied is None or applied.ready):
            resumed=audio_pause.resume()
            self.status.set(self.status.get()+(' · 오디오햅틱 자동 재개 요청' if resumed else ' · 오디오햅틱은 정지 상태입니다. 연결 상태를 확인하세요.'))
            if getattr(audio_pause,'resume_error',None):self.status.set(self.status.get()+' · '+str(audio_pause.resume_error))
    def read(self,*,recovery_path=None):
        try:
            if self.busy or self.app.engine or self.app.studio_window.busy:
                self.status.set('오디오와 Studio 작업을 정지한 뒤 진행하세요.');return
            path=self.target()
            if recovery_path is not None and path!=recovery_path:
                self.status.set('복구 대상이 변경되었습니다. 연결을 다시 확인하세요.');return
            if recovery_path is not None:
                from xbox_remap_session import pending
                if pending(path):
                    self.status.set('Xbox 리맵 복구 기록이 남아 있습니다. 복원이 끝난 뒤 다시 읽으세요.');return
            from temporary_remap import previous_pending
            if previous_pending(path):
                if recovery_path is not None:
                    self.status.set('임시 리맵 복구 기록이 남아 있습니다. 연결 복구를 다시 누르세요.');return
                if messagebox.askyesno('임시 리맵 복구 기록','이전 실행의 임시 리맵 복구 기록이 있습니다. 원래 리맵으로 복원할까요?',parent=self.app.root):
                    if self.target()!=path:raise ValueError('확인하는 동안 선택 장치가 바뀌었습니다. 다시 조회하세요.')
                    self.restore_temporary();return
            if has_pending_edits(self):
                if recovery_path is not None:
                    self.status.set('적용하지 않은 편집이 남아 있습니다. 확인 후 다시 읽으세요.');return
                if not messagebox.askyesno('다시 읽기','적용하지 않은 편집을 버리고 다시 읽을까요?',parent=self.app.root):return
            if self.busy:return
            if self.target()!=path:raise ValueError('확인하는 동안 선택 장치가 바뀌었습니다. 다시 조회하세요.')
            self.path=path
            self.task(lambda:device_operation(path,lambda c:c.read(),lambda:not self.app.closing),inspect_only=True)
        except Exception as e:self.status.set(str(e))
    def retry_saved_remap(self):
        try:
            path=self.target()
            from temporary_remap import path_for,load,retry_saved
            if not path_for(path).exists() or load(path).get('phase') not in ('saving','committed'):
                self.status.set('재시도할 Pico 저장 기록이 없습니다.');return
            if not messagebox.askyesno('실패한 저장 재시도','현재 화면 편집값 대신, 실패 당시 기록된 리맵을 Pico에 저장할까요?\n다른 설정으로 바뀌었다면 덮어쓰지 않고 중단합니다.',parent=self.app.root):return
            if self.target()!=path:raise ValueError('확인하는 동안 선택 장치가 바뀌었습니다. 다시 조회하세요.')
            backup=self.app.store.path.parent/'remap_backups'
            live=bool(getattr(getattr(getattr(self.app,'xbox',None),'worker',None),'alive',False))
            def work():
                from remap_connection import ensure_connected
                result=device_operation(path,lambda c:retry_saved(c,path,backup),lambda:not self.app.closing)
                connection=ensure_connected(path,result,lambda:not self.app.closing,allow_reconnect=not live)
                from dataclasses import replace
                return replace(connection,message='저장 재시도 완료 · '+connection.message)
            self.task(work,pause_audio=True)
        except Exception as exc:self.status.set(str(exc))
    def restore_temporary(self):
        try:
            path=self.target()
            from temporary_remap import path_for,restore_connected
            if not path_for(path).exists():self.status.set('복원할 임시 리맵이 없습니다.');return
            self.task(lambda:restore_connected(path),pause_audio=True)
        except Exception as exc:self.status.set(str(exc))
    def apply(self,temporary=False):
        try:
            self.local_ready(editing=False)
            snapshot=self.snapshot
            rows,mask,path,ps=tuple(self.rows),self.disabled,self.path,self.ps_enabled.get()
            common=self.common_apply.get()
            if common:
                if temporary:raise ValueError('공통 저장은 임시 적용할 수 없습니다.')
                if snapshot.profile.get('edited',True) or snapshot.profile.get('index') is None:raise ValueError('공통 저장 전 현재 Studio 프로필의 미저장 변경을 먼저 저장하고 다시 조회하세요.')
                title='모든 프로필 공통 저장'
                prompt='저장된 Studio 프로필 전체에 현재 리매핑을 저장할까요?\n다른 설정과 프로필 이름은 보존하고, 작업 후 현재 프로필로 돌아옵니다.\n프로필당 약 1분, 많으면 수십 분 걸릴 수 있습니다. 다른 Studio 포털은 닫아 주세요.\n빈 슬롯·앞으로 추가할 프로필은 포함하지 않습니다.\n실패 시 일부만 저장되거나 현재 프로필이 바뀐 채 남을 수 있습니다.'
            elif temporary:
                title='임시 적용'
                prompt='저장하지 않고 임시 적용할까요?\n프로그램 종료 시 원래 리맵으로 복원합니다. 연결이 끊기면 다시 연결하여 복원할 때까지 기록을 보존합니다.'
            else:
                title='Pico에 저장'
                prompt='리맵 정의를 Pico에 저장할까요?\n다른 Studio 프로필에서 사용하는 리맵 정의에도 영향을 줍니다. 활성 상태를 유지하려면 현재 프로필도 저장하세요.'
            if not messagebox.askyesno(title,prompt,parent=self.app.root):return
            self.local_ready(editing=False)
            if (self.snapshot is not snapshot or self.path!=path or tuple(self.rows)!=rows
                or self.disabled!=mask or self.ps_enabled.get()!=ps or self.common_apply.get()!=common):
                raise ValueError('확인하는 동안 장치 또는 편집 상태가 바뀌었습니다. 다시 적용하세요.')
            if self.app.features.value['shortcut']['enabled'] and any(not mask&(1<<i) and int.from_bytes(r[:4],'little')&(1<<18) for i,r in enumerate(rows)):
                raise ValueError('연결 설정에서 DS5Light 음소거 단축키를 먼저 꺼 주세요.')
            folder=self.app.store.path.parent/'remap_backups'
            live=bool(getattr(getattr(getattr(self.app,'xbox',None),'worker',None),'alive',False))
            valid=lambda:not self.app.closing
            if common:
                self.task(lambda:apply_common_connected(path,snapshot,rows,mask,False,folder,valid,self.progress.put,ps_enabled=ps,live=live),pause_audio=True)
            else:
                self.task(lambda:apply_connected(path,snapshot,rows,mask,False,folder,valid,ps_enabled=ps,live=live,temporary=temporary),pause_audio=True)
        except Exception as e:self.status.set(str(e))
