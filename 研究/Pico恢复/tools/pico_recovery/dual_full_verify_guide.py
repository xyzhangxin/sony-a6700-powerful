"""Shared local operator window for full backup, bounded restore and comparison.

Only the selected fixed runner owns device protocols. This window forwards
physical-preparation acknowledgments and displays the runner's real output.
"""
import argparse,json,queue,re,subprocess,sys,threading
from datetime import datetime,timezone
from pathlib import Path
import tkinter as tk
from prepare import file_sha,save_json
from full_backup_session import validate_reader
from full_three_read import validate_cycle_host as validate_host

def main(preparation,candidate,stage,snapshot=None,plan=None):
    preparation,candidate=Path(preparation).resolve(),Path(candidate).resolve()
    validate_reader(preparation,candidate);validate_host(preparation)
    if stage=='restore' and plan is None:raise ValueError('A frozen full restore plan is required')
    if stage=='verify' and snapshot is None:raise ValueError('A complete reference snapshot is required')
    base=[sys.executable,'-X','utf8','-u','-B']
    if stage=='restore':
        runner=Path(__file__).with_name('full_restore_session.py')
        if not runner.is_file():raise ValueError('Full restore runner is not prepared')
        command=base+[str(runner),'--preparation',str(preparation),'--plan',str(Path(plan).resolve()),
            '--execute-full-restore','--prepared-cold-camera']
    else:
        command=base+[str(Path(__file__).with_name('full_three_read.py')),'--preparation',str(preparation),
            '--candidate',str(candidate),'--arm-full-read','--prepared-cold-camera']
        if stage=='verify':command+=['--verify-from',str(Path(snapshot).resolve())]
    label={'backup':'完整原始备份','restore':'完整备份恢复','verify':'完整断电后比对'}[stage]
    root=tk.Tk();root.title('A6700 Pico · '+label+' · 实时提示')
    root.geometry('850x550+80+80');root.configure(bg='#101c2a');root.attributes('-topmost',True)
    heading=tk.Label(root,text='准备完成后开始'+label,font=('Microsoft YaHei',21,'bold'),fg='#f3f7fc',bg='#101c2a',wraplength=790,justify='left')
    heading.pack(fill='x',padx=28,pady=(24,12))
    body=tk.Label(root,text='相机 OFF，电池未装，测试板与相机分离。\nPico USB 保持接电脑；第二根数据线的相机端先拔出，原接线保持插稳。\n'+('本轮会按已冻结计划写入，请保持供电稳定。' if stage=='restore' else '本轮只读用户区和两个引导区，不写相机存储。'),
        font=('Microsoft YaHei',14),fg='#d4e0f0',bg='#101c2a',wraplength=790,justify='left');body.pack(fill='x',padx=28,pady=8)
    progress=tk.Label(root,text='',font=('Microsoft YaHei',12),fg='#8de6bd',bg='#101c2a',anchor='w');progress.pack(fill='x',padx=28,pady=8)
    log=tk.Text(root,height=5,bg='#16283a',fg='#a9c4df',font=('Consolas',10),wrap='word',state='disabled');log.pack(fill='both',expand=True,padx=28,pady=(4,12))
    child=None;needs_ack=False;messages=queue.Queue()
    known={p.name for p in preparation.glob('full-*-session-*') if p.is_dir()}
    audit=dict(stage=stage,source_sha256=file_sha(Path(__file__)),started_utc=datetime.now(timezone.utc).isoformat(),events=[],automatic_restarts=0)
    receipt=preparation/('full-guide-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    def show(title,detail,color='#f3f7fc'):
        heading.config(text=title,fg=color);body.config(text=detail)
        audit['events'].append(dict(utc=datetime.now(timezone.utc).isoformat(),heading=title))
    def start():
        nonlocal child,needs_ack
        audit['events'].append(dict(utc=datetime.now(timezone.utc).isoformat(),event='owner_confirmed_cold_preparation'))
        if needs_ack and child is not None and child.poll() is None:
            child.stdin.write('PREPARED_NO_NORMAL_BOOT\n');child.stdin.flush();needs_ack=False;button.config(state='disabled');return
        if child is not None:return
        validate_reader(preparation,candidate);validate_host(preparation)
        child=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
            text=True,encoding='utf-8',bufsize=1,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        button.config(state='disabled');show('正在核对 Pico，请先不要插相机','看到绿色插板提示后，再插测试板、装电池、开机。')
        def read():
            for line in child.stdout:print(line.rstrip(),flush=True);messages.put(line.rstrip())
            messages.put(('exit',child.wait()))
        threading.Thread(target=read,daemon=True).start()
    button=tk.Button(root,text='已完成冷启动准备，开始'+label,font=('Microsoft YaHei',13,'bold'),command=start,
        bg='#8de6bd',fg='#101c2a',padx=18,pady=8);button.pack(pady=(0,16))
    def close():
        if child is None or child.poll() is not None:root.destroy();return
        for d in preparation.glob('full-*-session-*'):
            if d.is_dir() and d.name not in known:(d/'STOP').write_text('Owner requested stop.\n',encoding='utf-8')
        if needs_ack:
            child.stdin.write('CANCEL\n');child.stdin.flush()
        progress.config(text='已请求停止新操作，等待当前操作完成状态检查。请回到聊天。');root.attributes('-topmost',False)
    root.protocol('WM_DELETE_WINDOW',close)
    def poll():
        nonlocal needs_ack
        try:
            while True:
                item=messages.get_nowait()
                if isinstance(item,str):item=item.replace('再把Pico数据线移到相机','把第二根数据线接到相机，Pico USB 保持连接')
                if isinstance(item,tuple):
                    audit.update(status='CHILD_FINISHED' if item[1]==0 else 'CHILD_STOPPED_NO_RETRY',child_exit_code=item[1],finished_utc=datetime.now(timezone.utc).isoformat())
                    save_json(receipt,audit);button.config(state='disabled')
                    if item[1]!=0:show('本轮停止，请回到聊天','保持当前状态，不自行重复写入或普通开机。请回到聊天核对报告。','#ffb4a2')
                    continue
                log.config(state='normal');log.insert('end',item+'\n');log.see('end');log.config(state='disabled')
                if item.startswith('ARMED'):
                    show('现在插测试板 → 装电池 → ON','①测试板插入无电池相机；②装入电池；③相机拨 ON。\n暂不换线，发送完成后窗口会提示。','#8de6bd');root.bell()
                elif item.startswith('检测到相机'):show('正在发送引导，请保持连接','先不拔测试板、不换线，等待绿色换线提示。')
                elif item.startswith('WAITING_RAM_USB_ENUMERATION'):
                    show('现在换线，不用等待聊天','保持相机电池在位、开关 ON。\n①先拔下相机上的整个测试板；\n②把第二根数据线插入相机，Pico USB 保持连接。\n接好后保持原状。','#8de6bd');root.bell()
                elif item.startswith('PREPARE_NEXT_PICO_BOOT'):
                    needs_ack=True;show('本批已结束，准备下一次 Pico 冷启动',
                        '相机 OFF，拔普通 USB 和外接供电，等灯灭、镜头停。\n取出电池至少 5 秒，先不装回。\n测试板与相机分离，Pico USB 保持接电脑；第二根数据线的相机端先拔出。\n若出现日常界面，勿继续，请回聊天。\n确认未普通启动并已断电后，再点击下面按钮。','#ffd27d')
                    button.config(text='已断电且未普通启动，继续下一批',state='normal');root.bell()
                elif item.startswith('FULL_COMMITTING'):
                    show('正在按冻结计划恢复原始数据','保持电池、开关 ON 和 USB 连接。\n不要关机、拔线或取电池，等待本批完成提示。','#ffd27d')
                elif item.startswith('FULL_PROGRESS') or item.startswith('FULL_BATCH'):progress.config(text=item)
                elif any(f'"status": "{status}"' in item for status in ('FULL_PHYSICAL_BACKUP_COMPLETE','FULL_COLD_COMPARE_COMPLETE','FULL_RESTORE_BATCHES_COMPLETE')):
                    show(label+'已完成，请回到聊天','电脑任务已释放 USB。\n请立即 OFF，拔相机端数据线，等灯灭、镜头停后取出电池，再回聊天。','#8de6bd');root.bell()
                match=re.match(r'RECORD (\d+)/(\d+) ACK',item)
                if match:progress.config(text='引导记录：'+match.group(1)+' / '+match.group(2))
        except queue.Empty:pass
        root.after(100,poll)
    root.after(100,poll);print('FULL_LOCAL_GUIDE_OPENED; waiting for owner start',flush=True);root.mainloop()
    if child is not None and child.poll() is None:child.wait(timeout=45)
    if not receipt.exists():
        audit.update(status='GUIDE_CLOSED',finished_utc=datetime.now(timezone.utc).isoformat());save_json(receipt,audit)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--stage',choices=['verify'],required=True);p.add_argument('--snapshot',type=Path);p.add_argument('--plan',type=Path)
    a=p.parse_args();main(a.preparation,a.candidate,a.stage,a.snapshot,a.plan)
