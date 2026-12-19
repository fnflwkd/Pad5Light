"""Hover help with no polling; destroy cancels delayed popups."""
import tkinter as tk
from tkinter import ttk
from ui_viewport import work_area

def help_icon(parent,text,*,pack=True):
    label=ttk.Label(parent,text='?',cursor='question_arrow',padding=(5,0),
                    takefocus=True,style='Hint.TLabel',anchor='center')
    if pack:label.pack(side='left',padx=(4,0))
    attach_help(label,text)
    return label

def attach_help(label,text):
    # A single set of Tcl bindings and a single delayed popup per interpreter.
    # Output pages can contain many hints and can be destroyed independently.
    root=label._root()
    tag='Pad5Hint'
    label._hint_text=text
    label.bindtags((tag,*label.bindtags()))
    if getattr(root,'_hints_bound',False):return label
    root._hints_bound=True
    owner=timer=popup=None

    def hide(event=None):
        nonlocal owner,timer,popup
        if event is not None and event.widget is not owner:return
        owner=None
        if timer is not None:
            root.after_cancel(timer)
            timer=None
        if popup is not None:
            window,popup=popup,None
            if window.winfo_exists():window.destroy()

    def show():
        nonlocal timer,popup
        timer=None
        target=owner
        if target is None or not target.winfo_viewable():return
        text=target._hint_text
        tip=popup=tk.Toplevel(target)
        tip.overrideredirect(True)
        ttk.Label(tip,text=text() if callable(text) else text,wraplength=345,padding=12,
                  background='#162A49',foreground='white',justify='left').pack()
        tip.update_idletasks()
        if owner is not target or popup is not tip:return
        left,top,width,height=work_area(target.winfo_toplevel())
        x=max(left,min(target.winfo_rootx(),left+width-tip.winfo_reqwidth()-8))
        y=target.winfo_rooty()+target.winfo_height()+5
        if y+tip.winfo_reqheight()>top+height-8:
            y=max(top,target.winfo_rooty()-tip.winfo_reqheight()-5)
        tip.geometry(f'+{x}+{y}')
        tip.lift()

    def enter(event):
        nonlocal owner,timer
        hide()
        owner=event.widget
        timer=root.after(350,show)
    for key in ('<Enter>','<FocusIn>','<F1>'):
        root.bind_class(tag,key,enter)
    for key in ('<Leave>','<FocusOut>','<ButtonPress>','<Unmap>','<Destroy>'):
        root.bind_class(tag,key,hide)
    return label


# Shared by the XInput, Bridge, Switch and APEX settings panels.
FIELD_HELP={
    'mode':'Mix는 처리된 게임 소리와 합성 파형을 합칩니다. Replace는 합성 파형만, Native only는 처리된 게임 소리만 사용합니다. 게임의 기본 진동과 별개입니다.',
    'cutoff':'저역통과 필터의 기준 주파수입니다. 낮추면 높은 소리에 반응하는 진동이 줄어듭니다.',
    'smooth':'짧은 변화가 얼마나 부드럽게 이어질지 정합니다. 높은 값은 빠른 타격감에도 영향을 줄 수 있습니다.',
    'xover':'저역과 고역을 나누는 주파수입니다. 0이면 대역을 분리하지 않습니다.',
    'low_gain':'저역이 분석한 강도에 기여하는 비율입니다. 모터 자체의 배율과 구분하세요.',
    'high_gain':'고역이 분석한 강도에 기여하는 비율입니다. 오디오 좌우 밸런스와 별개입니다.',
    'gate':'작은 소리가 진동을 만들지 않도록 문턱을 정합니다. 값이 높으면 약한 효과도 사라질 수 있습니다.',
    'intensity':'오디오에서 합성하는 햅틱의 감도입니다. PC 억제 강도와 독립적으로 조절합니다.',
    'haptics_gain':'오디오 햅틱에 적용하는 배율입니다. 1.0은 100%, 2.0은 200%입니다.',
    'native_level':'Mix에서 처리된 오디오를 합치는 양입니다. 0이어도 Mix의 출력 제한은 유지됩니다.',
    'slope':'저역통과 필터의 기울기입니다. 높은 값일수록 기준 주파수 위의 소리를 더 가파르게 줄입니다.',
    'aa_mode':'파형 처리의 앨리어싱 완화 단계입니다. 1은 끔, 2는 약하게, 3은 강하게 적용합니다.',
    'slot':'Windows의 XInput 순번입니다. 다시 연결하면 순서가 바뀔 수 있으므로 시작 전에 확인하세요.',
    'master':'두 모터에 공통으로 곱하는 값입니다. 0이면 두 모터 출력이 모두 사라집니다.',
    'motor_low_gain':'저주파 모터의 최종 배율입니다. 왼쪽 오디오 채널과 일치하지 않습니다.',
    'motor_high_gain':'고주파 모터의 최종 배율입니다. 오른쪽 오디오 채널과 일치하지 않습니다.',
    'curve':'1은 선형입니다. 낮추면 약한 입력이 강조되고 높이면 줄어듭니다. 실행 중에도 변경할 수 있습니다.',
    'energy_ms':'진동 강도 계산에 사용할 에너지의 평활 시간입니다. 길면 변동이 완만해집니다.',
    'update_ms':'모터 값을 갱신하는 간격입니다. 짧게 설정할수록 전송 횟수가 늘어납니다.',
    'stale_ms':'새 오디오가 이 시간 안에 도착하지 않으면 기존 진동을 중단합니다.',
    'input_timeout_ms':'Bridge에 보낼 새 오디오가 이 시간 동안 없으면 출력을 중지합니다.',
    'max_packet_frames':'캡처 패킷 하나에 허용할 최대 프레임 수입니다. 초과하면 출력을 중단합니다.',
    'step_interval_ms':'입력 및 정지 여부를 확인하는 간격입니다. 입력 만료 시간보다 짧게 설정하세요.',
    'grip_boost':'APEX 6 Pro 전용입니다. 100%는 보정 없음, 기본값은 150%입니다. '
                 '200%에서도 약하면 정지 후 250%부터 시험하세요. 그립마다 남은 출력 범위에서 진동을 키웁니다. '
                 '필터에서 걸러진 소리는 복원하지 않습니다. 남아 있는 배경 진동도 커질 수 있습니다.',
}

def field_label(parent,row,text,key):
    note=FIELD_HELP.get(key)
    if note:
        group=ttk.Frame(parent)
        group.grid(row=row,column=0,sticky='w',pady=3)
        ttk.Label(group,text=text).pack(side='left')
        help_icon(group,note)
    else:
        ttk.Label(parent,text=text).grid(row=row,column=0,sticky='w',pady=3)
