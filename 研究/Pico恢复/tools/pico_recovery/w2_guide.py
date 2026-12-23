"""Local W2 operator prompts; every boot requires an explicit prepared button.

No device protocol lives in this module. It launches the sealed W2 child once
per approved direction and displays live stdout without a chat handoff delay.
"""
import argparse,json,queue,re,subprocess,sys,threading
from datetime import datetime,timezone
from pathlib import Path
import tkinter as tk
from prepare import file_sha,save_json
from w2_session import validate_w2,validate_execution_freeze

def line_state(line):
    if line.startswith('ARMED'):return 'armed'
    if line.startswith('检测到相机'):return 'sending'
    if line.startswith('WAITING_RAM_USB_ENUMERATION'):return 'swap'
    if line.startswith('W2_COLD_MARKER_VERIFIED'):return 'cold_marker'
    if line.startswith('W2_COMMITTING_'):return 'writing'
    if '"status": "W2_MARKER_WRITTEN_AND_VERIFIED"' in line:return 'marker_done'
    if '"status": "W2_ORIGINAL_RESTORED_AND_VERIFIED"' in line:return 'restore_done'
    return None

def main(preparation,pair):
    preparation,pair=Path(preparation).resolve(),Path(pair).resolve();validate_w2(preparation,pair)
    validate_execution_freeze(preparation,pair)
    authorization=json.loads((preparation/'w2-owner-authorization.json').read_text(encoding='utf-8'))
    if authorization.get('pair_sha256')!=file_sha(pair/'pair.json'):raise ValueError('Exact W2 pair not authorized')
    root=tk.Tk();root.title('A6700 Pico W2 · 固定标记与断电恢复')
    root.geometry('850x550+80+80');root.configure(bg='#101c2a');root.attributes('-topmost',True)
    title=tk.Label(root,text='准备完成后，开始固定标记测试',font=('Microsoft YaHei',21,'bold'),
        fg='#f3f7fc',bg='#101c2a',wraplength=790,justify='left');title.pack(fill='x',padx=28,pady=(24,12))
    body=tk.Label(root,text='相机 OFF，电池未装，测试板不接相机，仅 Pico 自身 USB 接电脑。\n本次会改变一个固定填充扇区的内容。\n标记完成后，按本窗口重新断电，随后点击恢复按钮。\n原数据恢复前，不要用电池普通启动相机。',
        font=('Microsoft YaHei',14),fg='#d4e0f0',bg='#101c2a',wraplength=790,justify='left');body.pack(fill='x',padx=28,pady=8)
    progress=tk.Label(root,text='',font=('Microsoft YaHei',12),fg='#8de6bd',bg='#101c2a',anchor='w');progress.pack(fill='x',padx=28,pady=8)
    log=tk.Text(root,height=5,bg='#16283a',fg='#a9c4df',font=('Consolas',10),wrap='word',state='disabled');log.pack(fill='both',expand=True,padx=28,pady=(4,12))
    messages=queue.Queue();child=None;phase='marker';state='waiting';attempts=set();success={}
    known_dirs={p.name for p in preparation.glob('w2-*-session-*') if p.is_dir()}
    audit=dict(started_utc=datetime.now(timezone.utc).isoformat(),source_sha256=file_sha(Path(__file__)),events=[],automatic_restarts=0)
    path=preparation/('w2-guide-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    def show(head,detail,color='#f3f7fc'):
        title.config(text=head,fg=color);body.config(text=detail)
        audit['events'].append(dict(utc=datetime.now(timezone.utc).isoformat(),phase=phase,state=state,heading=head))
    def launch():
        nonlocal child,state
        if phase in attempts or child is not None and child.poll() is None:return
        validate_w2(preparation,pair)
        attempts.add(phase);state='starting';button.config(state='disabled')
        audit['events'].append(dict(utc=datetime.now(timezone.utc).isoformat(),phase=phase,event='operator_confirmed_cold_preparation_and_clicked_start'))
        child=subprocess.Popen([sys.executable,'-X','utf8','-u','-B',str(Path(__file__).with_name('w2_session.py')),
            '--preparation',str(preparation),'--pair',str(pair),'--phase',phase,
            '--execute-approved-w2','--prepared-cold-camera'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
            text=True,encoding='utf-8',bufsize=1,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        process,role=child,phase
        show('正在核对 Pico，请先不要插相机','看到绿色的插板提示后，再插测试板、装电池、开机。')
        def read():
            for line in process.stdout:print(line.rstrip(),flush=True);messages.put((role,line.rstrip()))
            messages.put((role,('exit',process.wait())))
        threading.Thread(target=read,daemon=True).start()
    button=tk.Button(root,text='已完成冷启动准备，开始固定标记写入',font=('Microsoft YaHei',13,'bold'),
        command=launch,bg='#8de6bd',fg='#101c2a',padx=18,pady=8);button.pack(pady=(0,16))
    def stop():
        if child is not None and child.poll() is None:
            for d in preparation.glob(f'w2-{phase}-session-*'):
                if d.is_dir() and d.name not in known_dirs:(d/'STOP').write_text('Operator requested stop.\n',encoding='utf-8')
            progress.config(text='已请求停止新提交；若已写入，会先完成当前状态检查。请回到聊天。')
            root.attributes('-topmost',False)
        elif success.get('marker') and not success.get('restore'):
            show('标记尚未恢复，请先按步骤准备恢复',
                '相机 OFF，拔普通 USB 和外接供电，等灯灭、镜头停后取出电池至少 5 秒，先不装回。\n测试板不接相机，仅 Pico 自身 USB 接电脑。\n准备好后点恢复按钮；需要帮助时请回到聊天，不要普通开机。','#ffd27d')
            root.attributes('-topmost',False)
        else:root.destroy()
    root.protocol('WM_DELETE_WINDOW',stop)
    def poll():
        nonlocal phase,state
        try:
            while True:
                role,item=messages.get_nowait()
                if isinstance(item,tuple):
                    audit['events'].append(dict(utc=datetime.now(timezone.utc).isoformat(),phase=role,exit_code=item[1]))
                    if item[1]!=0:
                        state='stopped';show('本轮已停止，请回到聊天',
                            '保持现状，不自行重试或普通开机。恢复程序和原数据已提前准备；请回到聊天核对当前结果。','#ffb4a2')
                        button.config(state='disabled')
                    elif role=='marker' and success.get('marker'):
                        phase='restore';state='waiting_cold_restore'
                        show('标记已写入。现在准备独立断电恢复',
                            '相机拨 OFF，拔普通 USB 和外接供电。\n等灯灭、镜头停后取出电池至少 5 秒，先不装回。\n测试板公头与相机分离，只把 Pico 自身 USB 接电脑。\n准备完成后，点击下面的恢复按钮。不要普通开机。','#ffd27d')
                        button.config(text='已重新断电并准备好，开始原数据恢复',state='normal');root.bell()
                    elif role=='restore' and success.get('restore'):
                        state='finished';button.config(text='本轮恢复已结束',state='disabled')
                        audit.update(status='W2_BOTH_CHILDREN_FINISHED',finished_utc=datetime.now(timezone.utc).isoformat())
                        save_json(path,audit)
                    continue
                log.config(state='normal');log.insert('end',item+'\n');log.see('end');log.config(state='disabled')
                kind=line_state(item)
                if kind=='armed':
                    state=kind;show('现在插测试板 → 装电池 → ON',
                        '①测试板插入无电池相机；②装入电池；③开关 ON。\n保持连接，发送完成后窗口会提示换线，不用等聊天。','#8de6bd');root.bell()
                elif kind=='sending':state=kind;show('正在发送，请保持连接','暂不拔板、不换线，等待绿色换线提示。')
                elif kind=='swap':
                    state=kind;show('现在换线，不用等待聊天',
                        '保持相机电池在位、开关 ON。\n①先拔下相机上的整个 USB-C 测试板；\n②把数据线从 Pico 自身 USB 移接相机，电脑端不动。\n接好后保持原状，任务会立即开始。','#8de6bd');root.bell()
                elif kind=='cold_marker':state=kind;show('断电后的固定标记已读到','正在通过独立恢复程序核对原数据，随后恢复。保持全部供电和连接。','#8de6bd')
                elif kind=='writing':state=kind;show('正在写入固定标记' if role=='marker' else '正在恢复原数据',
                    '保持电池、开关 ON 和数据线原状。\n不要拔线或取电池，等待状态检查和独立回读完成。','#ffd27d')
                elif kind=='marker_done':success['marker']=True
                elif kind=='restore_done':
                    success['restore']=True;show('原数据恢复及双读通过，请回到聊天',
                        'USB 已释放。先保持现状，回到聊天安排第三轮独立只读核验。\n还需确认再次断电后仍为原数据，以及普通机身功能正常。','#8de6bd');root.bell()
                match=re.match(r'RECORD (\d+)/(\d+) ACK',item)
                if match:progress.config(text='本轮引导记录：'+match.group(1)+' / '+match.group(2))
        except queue.Empty:pass
        root.after(100,poll)
    root.after(100,poll);print('W2_LOCAL_GUIDE_OPENED; waiting for explicit operator start',flush=True);root.mainloop()
    if child is not None and child.poll() is None:child.wait(timeout=45)
    if not path.exists():
        audit.update(status='W2_GUIDE_CLOSED',finished_utc=datetime.now(timezone.utc).isoformat());save_json(path,audit)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--pair',type=Path,required=True)
    a=p.parse_args();main(a.preparation,a.pair)
