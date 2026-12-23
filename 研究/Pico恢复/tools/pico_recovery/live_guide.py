"""Local operator guide: display the qualified child's live handoff prompts.

No device transport or payload logic is implemented here. The only device
process is the existing, validated read-only probe_session.py under its lock.
"""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from prepare import save_json,file_sha
from probe_session import validate


def state_from_line(line):
    if line.startswith('ARMED'):
        return 'armed'
    if line.startswith('检测到相机'):
        return 'sending'
    if line.startswith('WAITING_RAM_USB_ENUMERATION'):
        return 'swap'
    if '"status": "LIVE_READ_ONLY_QUALIFICATION_PASSED"' in line:
        return 'passed'
    if line.startswith('W1_COMMITTING_ONE_IDENTICAL_SECTOR'):
        return 'writing'
    if '"status": "W1_WRITTEN_AND_DOUBLE_READ_VERIFIED"' in line:
        return 'passed'
    return None


def main(preparation,candidate=None):
    preparation=Path(preparation).resolve()
    validate(preparation)
    writing=candidate is not None
    if writing:
        from w1_session import validate_w1
        candidate=Path(candidate).resolve();validate_w1(preparation,candidate)
    existing=set(p.name for p in preparation.glob('probe-session-*') if p.is_dir())
    result_path=preparation/('guide-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    audit=dict(status='WAITING_OPERATOR_START',started_utc=datetime.now(timezone.utc).isoformat(),
        wrapper_source_sha256=file_sha(Path(__file__)),automatic_child_restarts=0,events=[])
    root=tk.Tk()
    root.title('A6700 Pico '+('W1 单扇区同内容回写' if writing else '只读测试')+' · 实时操作提示')
    root.geometry('800x470+100+100')
    root.configure(bg='#101c2a')
    root.attributes('-topmost',True)
    heading=tk.Label(root,text='准备好后，点击开始',font=('Microsoft YaHei',23,'bold'),
        fg='#f3f7fc',bg='#101c2a',wraplength=740,justify='left')
    heading.pack(fill='x',padx=28,pady=(24,12))
    detail=tk.Label(root,text='相机 OFF，电池未装，测试板未插相机。\n仅 Pico 自身 USB 接电脑，原接线保持插稳。\n本轮只读取身份和数据，不写相机存储。',
        font=('Microsoft YaHei',14),fg='#d4e0f0',bg='#101c2a',wraplength=740,justify='left')
    detail.pack(fill='x',padx=28,pady=8)
    if writing:
        detail.config(text='本轮 W1 会真实写入一个固定的 512 字节扇区。\n写回内容与原数据相同，不安装新功能。\n相机 OFF，电池未装，测试板未插相机，仅 Pico 接电脑。')
    progress=tk.Label(root,text='',font=('Microsoft YaHei',12),fg='#8de6bd',bg='#101c2a',anchor='w')
    progress.pack(fill='x',padx=28,pady=8)
    output=tk.Text(root,height=4,bg='#16283a',fg='#a9c4df',font=('Consolas',10),wrap='word',state='disabled')
    output.pack(fill='both',expand=True,padx=28,pady=(4,12))
    messages=queue.Queue();child=None;phase='waiting';last_swap=None
    def update(title,body,color='#f3f7fc'):
        heading.config(text=title,fg=color);detail.config(text=body)
        audit['events'].append(dict(utc=datetime.now(timezone.utc).isoformat(),phase=phase,title=title))
    def find_stop():
        for path in preparation.glob('probe-session-*'):
            if path.is_dir() and path.name not in existing:
                (path/'STOP').write_text('Operator requested stop from the local read-only guide.\n',encoding='utf-8')
    def start():
        nonlocal child,phase
        if child is not None:return
        # Freshly enumerate the fixed Pico; the child rechecks after locking.
        from serial.tools import list_ports
        ports=[p.device for p in list_ports.comports() if (p.vid,p.pid)==(0x2e8a,0x000a)]
        if len(ports)!=1:
            phase='stopped';update('未识别到唯一 Pico','请保持相机分离，回到聊天报告。没有启动相机操作。','#ffb4a2');return
        validate(preparation)
        if writing:
            validate_w1(preparation,candidate)
            command=[sys.executable,'-X','utf8','-u','-B',str(Path(__file__).with_name('w1_session.py')),
                '--preparation',str(preparation),'--candidate',str(candidate),
                '--execute-approved-w1','--prepared-cold-camera']
        else:
            command=[sys.executable,'-X','utf8','-u','-B',str(Path(__file__).with_name('probe_session.py')),
                '--preparation',str(preparation),'--port',ports[0],
                '--arm-read-only-probe','--prepared-cold-camera']
        child=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
            text=True,encoding='utf-8',bufsize=1,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        audit['child_started_utc']=datetime.now(timezone.utc).isoformat()
        phase='starting';button.config(text='本轮已启动',state='disabled')
        update('正在核对 Pico，请先不要插相机','看到这里变为“现在插测试板”后再操作。')
        def read():
            for line in child.stdout:
                print(line.rstrip(),flush=True);messages.put(line.rstrip())
            messages.put(('exit',child.wait()))
        threading.Thread(target=read,daemon=True).start()
    button=tk.Button(root,text='准备完成，开始本轮只读测试',font=('Microsoft YaHei',14,'bold'),
        command=start,bg='#8de6bd',fg='#101c2a',padx=20,pady=7)
    if writing:button.config(text='开始已批准的 W1 单扇区同内容回写')
    button.pack(pady=(0,16))
    def close():
        if child is not None and child.poll() is None:
            find_stop();progress.config(text='已请求停止；等待当前只读操作和 GPIO 清理完成。')
        else:root.destroy()
    root.protocol('WM_DELETE_WINDOW',close)
    def poll():
        nonlocal phase,last_swap
        try:
            while True:
                item=messages.get_nowait()
                if isinstance(item,tuple):
                    audit['child_exit_code']=item[1]
                    audit['status']='CHILD_FINISHED' if item[1]==0 else 'CHILD_STOPPED_NO_RETRY'
                    audit['finished_utc']=datetime.now(timezone.utc).isoformat()
                    save_json(result_path,audit)
                    if item[1]!=0:
                        phase='stopped';update('本轮已停止，请回到聊天','保持现状，不自行重试或拔电池。把本窗口的结果告诉我。','#ffb4a2')
                    progress.config(text='电脑任务已结束；请回到聊天完成收尾。')
                    continue
                output.config(state='normal');output.insert('end',item+'\n');output.see('end');output.config(state='disabled')
                state=state_from_line(item)
                if state=='armed':
                    phase=state;update('现在插测试板 → 装电池 → ON',
                        '①测试板公头插入无电池相机；②装入电池；③相机拨 ON。\n完成后保持连接，不用回聊天确认。\n发送完成后，本窗口会立刻提示换线。','#8de6bd')
                    root.bell()
                elif state=='sending':
                    phase=state;update('正在发送，请保持连接','暂时不要拔测试板或换线，等待下一条绿色提示。')
                elif state=='swap':
                    phase=state;last_swap=time.monotonic()
                    update('现在换线，不用等待聊天回复',
                        '保持相机电池在位、开关 ON：\n①先从相机拔下整个 USB-C 测试板；\n②把数据线从 Pico 自身 USB 口拔下，直接移接相机。\n电脑端不动，接好后保持原状。','#8de6bd')
                    root.bell()
                elif state=='writing':
                    phase=state;update('正在写回一个原数据扇区',
                        '保持电池、开关 ON 和数据线原状。\n不要关机、拔线或取电池；程序会完成状态检查和独立回读。','#ffd27d')
                elif state=='passed':
                    phase=state;update('W1 写回及双读通过' if writing else '只读核验通过，请回到聊天',
                        ('电脑已释放 USB。先保持现状，回聊天完成独立冷启动复核。\n本轮还不能单独证明恢复能力。' if writing else
                         '电脑已完成身份和扇区读取，并释放 USB。\n先保持现状，回到聊天查看结果和退出步骤。'),'#8de6bd')
                match=re.match(r'RECORD (\d+)/(\d+) ACK',item)
                if match:progress.config(text='引导记录：'+match.group(1)+' / '+match.group(2))
        except queue.Empty:pass
        if phase=='swap' and last_swap is not None:
            progress.config(text=f'等待 RAM USB；换线提示已显示 {int(time.monotonic()-last_swap)} 秒')
        root.after(100,poll)
    root.after(100,poll)
    print('LOCAL_GUIDE_OPENED; waiting for operator click; no device access yet',flush=True)
    root.mainloop()
    if child is not None and child.poll() is None:
        find_stop();child.wait(timeout=45)
    if not result_path.exists():
        audit.update(status='GUIDE_CLOSED_WITHOUT_NEW_DEVICE_RUN' if child is None else 'GUIDE_CLOSED',
            finished_utc=datetime.now(timezone.utc).isoformat());save_json(result_path,audit)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preparation',type=Path,required=True)
    parser.add_argument('--w1-candidate',type=Path)
    args=parser.parse_args();main(args.preparation,args.w1_candidate)
