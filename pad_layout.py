"""Pad5Light presentation. Keep the existing route, transport and device owners."""
from functools import partial
import tkinter as tk
from tkinter import ttk
from ui_help import help_icon
from unified_routes import HID_MODES, ROUTES

from localization import LANGUAGE
from pad_theme import FONT, palette, themed


LANGUAGE_LABEL = 'Language / 언어'


def show(widget, **options):
    """Do not invalidate a visible widget just to set its current options."""
    if any(str(widget.cget(k))!=str(v) for k,v in options.items()):
        widget.configure(**options)


class Switch(tk.Canvas):
    """Static native Tk switch: no animation, web engine or polling."""
    def __init__(self,parent,variable,command):
        super().__init__(parent,width=44,height=26,highlightthickness=1,takefocus=1,cursor='hand2')
        themed(self,bg='card',highlightbackground='card',highlightcolor='accent')
        self.variable=variable; self.command=command; self.enabled=True
        self.bind('<Button-1>',lambda e:self.invoke())
        self.bind('<space>',lambda e:self.invoke())
        self.bind('<Return>',lambda e:self.invoke())
        variable.trace_add('write',lambda *args:self.draw())
        self.draw()
    def invoke(self):
        if self.enabled:
            self.variable.set(not self.variable.get()); self.command()
        return 'break'
    def set_enabled(self,enabled):
        if self.enabled==enabled: return
        self.enabled=enabled; self.configure(takefocus=int(enabled),cursor='hand2' if enabled else 'arrow'); self.draw()
    def draw(self):
        self.delete('all')
        p=palette(self)
        on=self.variable.get()
        color=(p.primary if on else p.switch_off) if self.enabled else p.border
        self.create_oval(2,3,22,23,fill=color,outline=color)
        self.create_oval(22,3,42,23,fill=color,outline=color)
        self.create_rectangle(12,3,32,23,fill=color,outline=color)
        x=25 if on else 5
        knob=p.on_primary if self.enabled else p.disabled
        self.create_oval(x,6,x+14,20,fill=knob,outline=knob)


class CurvePlot(tk.Canvas):
    """Only coordinates change during a curve drag; no new widgets or timers."""
    def __init__(self, parent):
        super().__init__(parent,highlightthickness=0,width=260,height=188)
        themed(self,bg='soft')
        self.exponent = None
        self.bind('<Configure>',self.draw)

    def update_curve(self, value):
        if self.exponent != value:
            self.exponent = value
            self.draw()

    def draw(self,event=None):
        self.delete('all')
        w,h = self.winfo_width(),self.winfo_height()
        if w<80 or h<80 or self.exponent is None:return
        p = palette(self)
        c = self.exponent
        x0,x1,y0,y1 = 18,w-18,h-39,36
        self.create_text(x0,17,text='강도 곡선',font=(FONT,-13,'bold'),anchor='w',fill=p.fg)
        self.create_text(x1,17,text=f'{c:.2f}',font=('Segoe UI',-14,'bold'),anchor='e',fill=p.accent)
        for i in range(5):
            y=y0+(y1-y0)*i/4
            self.create_line(x0,y,x1,y,fill=p.border)
        self.create_line(x0,y0,x1,y1,fill=p.disabled,dash=(4,4))
        self.create_line(*[(x0+(x1-x0)*i/80,y0+(y1-y0)*(i/80)**c) for i in range(81)],fill=p.accent,width=3)
        x,y=(x0+x1)/2,y0+(y1-y0)*.5**c
        self.create_oval(x-5,y-5,x+5,y+5,fill=p.accent,outline=p.card,width=2)
        self.create_text(w/2,h-18,text=f'입력 50%   →   {100*.5**c:.1f}%',font=(FONT,-13),fill=p.muted)


def _guard_start_button(app):
    """Keep a press tied to the action the user saw, including across Stop."""
    button = app.start_button
    pressed = None
    held = set()

    def context():
        state = app.coordinator.snapshot()
        scan = app.bridge_panel.scan_epoch if state.selected == 'ds5bridgelight' else None
        return (app.intent_generation, state.generation, state.selected, state.active,
                state.phase, app._close_requested, scan)

    def press(_event):
        nonlocal pressed
        pressed = None if button.instate(['disabled']) else (context(), app._bridge_prompt)

    def release(_event):
        nonlocal pressed
        previous, pressed = pressed, None
        # ttk can re-arm its pressed flag on B1-Enter after a stop/rescan.
        if (previous is None or previous[0] != context()
                or previous[1] is not app._bridge_prompt):
            button.state(['!pressed'])
            return 'break'

    def key(event):
        nonlocal pressed
        if event.keysym not in held:
            held.add(event.keysym)
            pressed = None
            button.invoke()
        return 'break'

    button.bind('<ButtonPress-1>', press)
    button.bind('<ButtonRelease-1>', release)
    button.bind('<Double-ButtonPress-1>', lambda _: 'break')
    for name in ('Return', 'space'):
        button.bind(f'<KeyPress-{name}>', key)
        # Keyboard focus may have moved elsewhere in the window during Stop.
        app.root.bind(f'<KeyRelease-{name}>', lambda e: held.discard(e.keysym), add='+')


class Dashboard:
    """Fixed route, transport and tab controls around scrollable native panels."""
    def __init__(self, app):
        from pad_battery import BatteryDisplay
        self.app = a = app
        root = a.root
        self.page_key = self.route_key = self.size_key = self.xbox_key = None
        side = self.side = themed(tk.Frame(root,width=209,highlightthickness=1),
                                 bg='card',highlightbackground='border')
        side.pack(side='left',fill='y',before=a.viewport.frame)
        side.pack_propagate(False)
        brand = self.brand = themed(tk.Frame(side),bg='card')
        brand.pack(fill='x',padx=14,pady=(16,13))
        mark = themed(tk.Canvas(brand,width=32,height=32,bd=0,highlightthickness=0),bg='primary')
        mark.pack(side='left')
        mark.create_line(4,16,9,16,13,7,18,25,22,12,24,16,28,16,fill='white',width=2)
        themed(tk.Label(brand,text='Pad5Light',font=('Segoe UI',-22,'bold')),bg='card',fg='fg').pack(side='left',padx=8)
        power = self.power = ttk.Frame(side)
        power.pack(fill='x',padx=10)
        a.pad_battery = BatteryDisplay(a,power)
        root.bind('<Destroy>',self.destroy,add='+')
        self.tools = tools = ttk.Frame(side)
        tools.pack(side='bottom',fill='x',padx=9,pady=(0,8))
        ttk.Separator(tools).pack(fill='x',pady=6)
        ttk.Button(tools,text='연결 설정',command=a.open_connection,style='Nav.TButton').pack(fill='x')
        ttk.Button(tools,text='출력 선택 도움말',command=a.show_output_guide,style='Nav.TButton').pack(fill='x')
        theme_label = '다크 모드' if LANGUAGE=='ko' else 'Dark mode'
        appearance = ttk.Frame(tools)
        appearance.pack(fill='x',padx=7,pady=(4,1))
        self.theme_switch = Switch(appearance,a.dark_mode,a.change_theme)
        self.theme_switch.pack(side='right')
        label = ttk.Label(appearance,text=theme_label,font=(FONT,-14,'bold'),cursor='hand2')
        label.pack(side='left',fill='x',expand=True)
        label.bind('<Button-1>',lambda _:self.theme_switch.invoke())
        # A Korean screen must still expose an English entry point and vice versa.
        ttk.Style(root).configure('Language.TMenubutton', font=(FONT,-13,'bold'), padding=(3,4))
        self.language_button=ttk.Menubutton(tools,text=LANGUAGE_LABEL,style='Language.TMenubutton')
        self.language_menu=tk.Menu(self.language_button,tearoff=0)
        self.language_button.configure(menu=self.language_menu)
        self.language_button.pack(side='left',padx=2,pady=4)
        ttk.Label(tools,text='1.4.7',style='Muted.TLabel',font=(FONT,-12)).pack(side='right',padx=2)
        help_label='연결 · 도움말' if LANGUAGE=='ko' else 'Help'
        self.small_tools=ttk.Menubutton(side,text=help_label+'   '+LANGUAGE_LABEL,style='Language.TMenubutton')
        self.menu=menu=tk.Menu(self.small_tools,tearoff=0)
        menu.add_checkbutton(label=theme_label,variable=a.dark_mode,command=a.change_theme)
        menu.add_separator()
        menu.add_command(label='연결 설정',command=a.open_connection)
        menu.add_command(label='출력 선택 도움말',command=a.show_output_guide)
        menu.add_separator()
        for target in (self.language_menu,menu):
            for name in a.language_choice.cget('values'):
                target.add_radiobutton(label=name,value=name,variable=a.language_name,command=a.change_language)
        self.small_tools.configure(menu=menu)
        self.routes = routes = ttk.Frame(side)
        routes.pack(fill='x',padx=9,pady=(12,0))
        title=ttk.Frame(routes)
        title.pack(fill='x',padx=8,pady=(0,5))
        ttk.Label(title,text='출력 모드',style='Sub.TLabel').pack(side='left')
        help_icon(title,'방식을 선택하면 설정만 바뀝니다. 시작 또는 전환을 눌러야 실제 출력이 바뀝니다. 전체 정지는 선택과 관계없이 활성 출력을 정지합니다.')
        self.buttons={}
        for mode,route in ROUTES.items():
            name,hint = route.label.split(' · ',1)
            btn = tk.Button(routes,text=name+'\n'+hint.replace(' 모터 (Bluetooth)',' · Bluetooth'),
                            justify='left',anchor='w',borderwidth=0,padx=10,pady=8,relief='flat',
                            font=(FONT,-14,'bold'),cursor='hand2',highlightthickness=1,
                            command=partial(self.choose,mode))
            btn.pack(fill='x',pady=2)
            btn.bind('<Return>',lambda _,b=btn:b.invoke())
            self.buttons[mode]=btn

        bar=a.transport=ttk.Frame(root,padding=(14,9,14,0))
        bar.pack(side='top',fill='x',before=a.viewport.frame)
        bar.columnconfigure(0,weight=1)
        row=ttk.Frame(bar)
        row.grid(row=0,column=0,sticky='ew')
        row.columnconfigure(1,weight=1)
        a.output_choice=ttk.Combobox(row,values=[r.label for r in ROUTES.values()],state='readonly',
                                     width=30,font=(FONT,-15,'bold'))
        a.output_choice.set(ROUTES[a.coordinator.snapshot().selected].label)
        a.output_choice.grid(row=0,column=0,sticky='w',padx=(0,10))
        a.output_choice.bind('<<ComboboxSelected>>',a.select_output)
        a.actual=tk.StringVar(master=root)
        a.actual_label=ttk.Label(row,textvariable=a.actual,font=(FONT,-13,'bold'),wraplength=260)
        a.actual_label.grid(row=0,column=1,sticky='ew')
        self.actions=actions=ttk.Frame(bar)
        actions.grid(row=0,column=1,sticky='e',padx=(6,0))
        # Keep the two hit areas stable across confirmation, switch and retry.
        a.stop_button=ttk.Button(actions,text='전체 정지',command=a.stop,style='Stop.TButton',width=10)
        a.start_button=ttk.Button(actions,text='시작',command=a._start_or_cancel,style='Run.Accent.TButton',width=16)
        _guard_start_button(a)
        a.stop_button.pack(side='left',padx=(0,7))
        a.start_button.pack(side='right')
        a.transport_message=tk.StringVar(master=root)
        a.status.trace_add('write',a._transport_message)
        a.transport_status=ttk.Label(bar,textvariable=a.transport_message,style='Muted.TLabel',
                                     font=(FONT,-12),wraplength=800)
        a.transport_status.grid(row=1,column=0,columnspan=2,sticky='ew',pady=(4,5))
        self.navigation=nav=ttk.Frame(bar)
        nav.grid(row=2,column=0,columnspan=2,sticky='ew',pady=(0,6))
        self.group=ttk.Frame(nav)
        self.group.pack(side='left')
        self.nav_buttons={}
        for key,text in [('audio','오디오햅틱'),('output','출력 설정'),('remap','리매핑'),('logs','진단 및 로그')]:
            b=ttk.Button(self.group,text=text,style='Nav.TButton',command=partial(self.go,key))
            b.pack(side='left',padx=(0,3))
            self.nav_buttons[key]=b
        self.xbox=ttk.Frame(nav)
        self.xbox.pack(side='right')
        self.manage=ttk.Button(self.xbox,text='Xbox 360 호환  ▾',command=a.xbox.open,style='Nav.TButton')
        self.manage.pack(side='left')
        help_icon(self.xbox,'선택한 Studio 패드를 가상 Xbox 360 패드로 연결합니다. 오디오햅틱은 따로 시작하세요. 다른 변환 프로그램과 함께 쓰면 입력이 중복될 수 있습니다. 왼쪽 이름을 누르면 드라이버 관리와 문제 해결이 열립니다.')
        self.toggle=themed(tk.Canvas(self.xbox,width=112,height=30,highlightthickness=1,
                                     takefocus=1,cursor='hand2'),
                           bg='card',highlightbackground='card',highlightcolor='accent')
        self.toggle.pack(side='left',padx=(3,0))
        for event in ('<Button-1>','<space>','<Return>'):
            self.toggle.bind(event,self.toggle_xbox)
        a.bridge_notice = ttk.Label(bar, style='Hint.TLabel', justify='left', width=1,
                                    wraplength=550, padding=(6, 3))
        ttk.Separator(bar).grid(row=5,column=0,columnspan=2,sticky='ew')
        a.xbox.button.pack_forget()
        a.tabs.configure(style='Pages.TNotebook')
        a.viewport.pages=a.tabs
        a.tabs.bind('<<NotebookTabChanged>>',self.tab_change,add='+')
        bar.bind('<Configure>',self.resize)
        side.bind('<Configure>',self.resize)
        self.diagnostics()

    def destroy(self,event):
        if event.widget is self.app.root:self.app.pad_battery.close()

    def choose(self,mode):
        a=self.app
        if a.output_choice.instate(['disabled']):return
        a.output_choice.set(ROUTES[mode].label)
        a.select_output()
        self.go('audio')

    def go(self,key):
        a=self.app
        mode=a.coordinator.snapshot().selected
        target={'audio':a.audio_tab,'output':a.output_panels.get(mode,a.studio_page),
                'remap':a.remap_tab,'logs':a.diagnostics_page}[key]
        if str(a.tabs.tab(target,'state'))=='normal':
            a.tabs.select(target)
            self.tab_change()

    def tab_change(self,event=None):
        a=self.app
        page=a.tabs.select()
        key={str(a.audio_tab):'audio',str(a.remap_tab):'remap',str(a.diagnostics_page):'logs'}.get(page,'output')
        if key!=self.page_key:
            self.page_key=key
            for name,button in self.nav_buttons.items():
                button.configure(style='Active.Nav.TButton' if name==key else 'Nav.TButton')
            a.viewport.canvas.xview_moveto(0)
            a.viewport.canvas.yview_moveto(0)
        if key!='remap' and getattr(a.remap_panel,'preview_timer',None) is not None:
            a.remap_panel.stop_preview()
        a.viewport.schedule()

    def resize(self,event):
        a=self.app
        w,h=a.root.winfo_width(),a.root.winfo_height()
        if w<=1 or (w,h)==self.size_key:return
        was_compact=self.size_key and self.size_key[0]<962
        self.size_key=(w,h)
        compact=w<962
        width=0 if compact else 209
        if compact!=was_compact:
            for widget in (self.brand,self.power,self.tools,self.small_tools,self.routes):
                widget.pack_forget()
            self.side.configure(height=80,width=width)
            if compact:
                self.side.pack_configure(side='top',fill='x')
                self.brand.pack(side='left',padx=12)
                self.power.pack(side='left',padx=8,fill='x',expand=True)
                self.small_tools.pack(side='right',padx=12)
            else:
                self.side.pack_configure(side='left',fill='y')
                self.brand.pack(fill='x',padx=14,pady=(16,13))
                self.power.pack(fill='x',padx=10)
                self.tools.pack(side='bottom',fill='x',padx=9,pady=(0,8))
        # The theme switch shares the fixed footer with language and help.
        # Allow for larger system fonts before fitting the six route buttons.
        room = h - self.tools.winfo_reqheight() - self.power.winfo_reqheight()
        if h<647 or compact or room<416:
            self.routes.pack_forget()
        else:
            if not self.routes.winfo_manager():self.routes.pack(fill='x',padx=9,pady=(12,0))
            padding = min(8, (room-416)//(2*len(self.buttons)))
            for btn in self.buttons.values():btn.configure(pady=padding)
        if compact:
            self.actions.grid(row=1,column=0,columnspan=2,sticky='e',pady=3)
            self.group.pack_configure(side='top',anchor='w')
            if self.xbox.winfo_manager():self.xbox.pack_configure(side='top',anchor='e')
        else:
            self.actions.grid(row=0,column=1,columnspan=1,sticky='e',pady=0)
            self.group.pack_configure(side='left')
            if self.xbox.winfo_manager():self.xbox.pack_configure(side='right')
        a.output_choice.configure(width=22 if compact else 30)
        a._transport_message()
        room=w-width-36
        # A large font can make the whole scrollable page wider than the
        # window. Keep each slider and its value reachable in a single view.
        # Reserve space for the plot, including its gap, on wider screens.
        for key,scale in a.quick_scales.items():
            value=a.quick_labels[key]
            length=max(425,room-330-value.winfo_reqwidth())
            show(scale,length=length)
        a.actual_label.configure(wraplength=max(110,room-(217 if compact else 590)),width=1)
        a.transport_status.configure(wraplength=max(100,room),width=1)
        a.bridge_notice.configure(wraplength=max(100, room-16))
        a.transport_status.grid(row=2 if compact else 1)
        self.navigation.grid(row=3 if compact else 2)
        if not compact:self.tools.pack_configure(pady=(0,3))

    def toggle_xbox(self,event=None):
        a=self.app
        x=a.xbox
        if x.worker.alive or x.start_requested:
            x.disable()
        elif x.worker.cleanup_error:
            x.open()
        elif not a.output_management_reason() and not x.busy:
            x.enable()
        if not a.output_management_reason():a.status.set(x.worker.status)
        self.sync_xbox()
        return 'break'

    def sync_xbox(self):
        a=self.app
        x=a.xbox
        allowed=not a.output_management_reason()
        running=x.worker.alive and x.worker.phase=='running' and not x.worker.stop_event.is_set()
        enabled=allowed and not x.busy or x.worker.alive or x.start_requested
        visible=a.coordinator.snapshot().selected=='ds5light' or x.worker.alive or x.start_requested or bool(x.worker.cleanup_error)
        if x.worker.status!=getattr(self,'worker_status',None):
            previous=getattr(self,'worker_status',None)
            self.worker_status=x.worker.status
            if previous is not None and a.status.get()==previous and visible and not a._close_requested:
                a.status.set(x.worker.status)
        state=(visible,enabled,running,x.worker.mode_label,allowed,self.size_key and self.size_key[0]<962)
        if state==self.xbox_key:return
        self.xbox_key=state
        if visible:
            self.xbox.pack(side='top' if state[-1] else 'right',anchor='e')
        else:self.xbox.pack_forget()
        self.manage.configure(state='normal' if allowed else 'disabled')
        self.toggle.configure(takefocus=int(enabled),cursor='hand2' if enabled else 'arrow')
        self.draw_xbox()

    def draw_xbox(self):
        if self.xbox_key is None:return
        _,enabled,running,mode_label,_,_ = self.xbox_key
        x=self.app.xbox
        c=self.toggle
        colours=palette(c)
        c.delete('all')
        color=colours.bad if x.worker.cleanup_error else colours.primary if running else colours.switch_off if enabled else colours.border
        label='준비 중' if x.start_requested and not x.worker.alive else mode_label
        ink=colours.bad if x.worker.cleanup_error else colours.accent if running else colours.muted
        c.create_text(62,15,text=label,anchor='e',font=(FONT,-12,'bold'),fill=ink)
        c.create_line(79,15,99,15,width=21,fill=color,capstyle='round')
        p=99 if running else 79
        c.create_oval(p-7,8,p+7,22,fill=colours.on_primary,outline=colours.on_primary)

    def diagnostics(self):
        a=self.app
        box=a.diagnostics_page
        ttk.Separator(box).pack(fill='x',pady=14)
        ttk.Label(box,text='진단 및 로그',style='Heading.TLabel').pack(anchor='w')
        self.diagnostic_hint=ttk.Label(box,wraplength=710,style='Muted.TLabel',justify='left')
        self.diagnostic_hint.pack(anchor='w',pady=12)
        self.action_row=ttk.Frame(box)
        self.action_row.pack(fill='x')
        self.log_action=ttk.Button(self.action_row,command=self.open_diagnostic)
        self.log_action.pack(side='left')
        self.last_fault=ttk.Button(self.action_row,text='마지막 오류 내보내기…',
                                   command=lambda:a.xinput_panel.incident_export.start(last=True))
        self.log_result=ttk.Label(box,textvariable=a.xinput_panel.log_status,wraplength=730)
        ttk.Button(box,text='연결 설정 · 도움말',command=a.open_connection).pack(anchor='w',pady=12)

    def open_diagnostic(self):
        a=self.app
        mode=a.coordinator.snapshot().selected
        if mode in HID_MODES:a.show_rumble_diagnostics(mode)
        elif mode=='xinputlight':a.xinput_panel.incident_export.start()
        else:self.go('output')

    def route(self,mode):
        a=self.app
        studio=mode=='ds5light'
        if not studio and a.tabs.select()==str(a.studio_page):
            a.tabs.select(a.audio_tab)
        a.tabs.tab(a.studio_page,state='normal' if studio else 'hidden')
        if studio:
            a.common_bar.pack(fill='x',before=a.tabs)
            a.common_profile.pack(fill='x',before=a.tabs)
            self.nav_buttons['remap'].pack(side='left',before=self.nav_buttons['logs'],padx=(0,3))
        else:
            a.common_bar.pack_forget()
            a.common_profile.pack_forget()
            self.nav_buttons['remap'].pack_forget()
        self.diagnostic_hint.configure(text=ROUTES[mode].note or '출력 설정에서 Studio 연결 상태 확인과 로그 보기·복사를 사용하세요. Xbox 드라이버와 숨김 복구는 오른쪽 위 Xbox 360 호환 메뉴에서 관리합니다.')
        self.log_action.configure(text='진동 진단 열기' if mode in HID_MODES else
                                  '최근 60초 로그 저장…' if mode=='xinputlight' else '출력 설정 열기')
        if mode=='xinputlight':
            self.last_fault.pack(side='left',padx=10)
            self.log_result.pack(anchor='w',pady=6)
        else:
            self.last_fault.pack_forget()
            self.log_result.pack_forget()
        self.tab_change()

    def sync(self,state,blocked):
        a=self.app
        a.pad_battery.refresh(state)
        self.sync_xbox()
        locked=a.output_choice.instate(['disabled'])
        phase=(state.selected,state.active,state.phase,locked,blocked,a.resources.error,
               a.resources.pending,a.xbox.worker.alive,a.stop_button.cget('text'))
        if phase==self.route_key:return
        self.route_key=phase
        critical=state.phase in ('cleanup_failed','error') or bool(a.resources.error)
        themed(a.actual_label,foreground='bad' if critical else 'good' if state.active else 'muted')
        themed(a.transport_status,foreground='bad' if critical else 'muted')
        a.stop_button.configure(style='Stop.Danger.TButton' if state.active or a.xbox.worker.alive or
                                state.cleanup_pending or a.resources.error else 'Stop.TButton')
        for mode,b in self.buttons.items():
            pick=mode==state.selected
            b.configure(state='disabled' if locked else 'normal')
            themed(b,bg='tint' if pick else 'card',fg='accent' if pick else 'good' if state.active==mode else 'fg',
                   activebackground='tint',activeforeground='accent',disabledforeground='disabled',
                   highlightbackground='tint' if pick else 'card',highlightcolor='accent')
        self.nav_buttons['remap'].configure(state='disabled' if blocked else 'normal')
