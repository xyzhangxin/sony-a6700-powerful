"""Local physical-step guide. All device operations belong to fixed runners."""
import argparse,queue,subprocess,sys,threading,re
from pathlib import Path
import tkinter as tk

def main(preparation,mode,candidate=None,plan=None):
    p=Path(preparation).resolve();here=Path(__file__).resolve().parent
    if mode=='hash-check':
        from hash_benchmark_session import validate
        validate(p,candidate);label='只读计时及冷读核对';runner='hash_benchmark_session.py';args=['--candidate',str(Path(candidate).resolve())]
    elif mode=='fast-restore':
        from full_fast_session import validate_package
        validate_package(p,plan);label='完整恢复续传';runner='full_fast_session.py';args=['--plan',str(Path(plan).resolve()),'--execute']
    else:raise ValueError('Unknown fixed guide mode')
    command=[sys.executable,'-X','utf8','-u','-B',str(here/runner),'--preparation',str(p),'--prepared-cold-camera',*args]
    root=tk.Tk();root.title('A6700 Pico · '+label);root.geometry('870x570+80+60');root.configure(bg='#101c2a');root.attributes('-topmost',True)
    heading=tk.Label(root,text='准备好后开始'+label,font=('Microsoft YaHei',21,'bold'),bg='#101c2a',fg='#f3f7fc',wraplength=810,justify='left');heading.pack(fill='x',padx=25,pady=(22,12))
    body=tk.Label(root,text='相机 OFF，电池未装，测试板与相机分离。\n仅 Pico 自身 USB 接电脑，接线插稳。\n'+('本轮不写相机存储。' if mode=='hash-check' else '跳过已完成的 99 块；按固定计划恢复其余用户区和引导区。'),font=('Microsoft YaHei',14),bg='#101c2a',fg='#d4e0f0',wraplength=810,justify='left');body.pack(fill='x',padx=25,pady=8)
    progress=tk.Label(root,text='',font=('Microsoft YaHei',12),bg='#101c2a',fg='#8de6bd',anchor='w');progress.pack(fill='x',padx=25,pady=8)
    log=tk.Text(root,height=6,bg='#16283a',fg='#a9c4df',font=('Consolas',10),state='disabled');log.pack(fill='both',expand=True,padx=25,pady=8)
    child=None;needs_ack=False;messages=queue.Queue();known={v.name for v in p.glob('full-*-session-*')}
    def show(title,detail,color='#f3f7fc'):heading.config(text=title,fg=color);body.config(text=detail)
    def start():
        nonlocal child,needs_ack
        if child is not None:
            if needs_ack and child.poll() is None:child.stdin.write('PREPARED_NO_NORMAL_BOOT\n');child.stdin.flush();needs_ack=False;button.config(state='disabled')
            return
        child=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',bufsize=1,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        button.config(state='disabled');show('正在核对 Pico，先不要插相机','看到绿色提示后，再插测试板、装电池、开机。')
        def read():
            for line in child.stdout:print(line.rstrip(),flush=True);messages.put(line.rstrip())
            messages.put(('exit',child.wait()))
        threading.Thread(target=read,daemon=True).start()
    button=tk.Button(root,text='准备完成，开始'+label,command=start,font=('Microsoft YaHei',13,'bold'),bg='#8de6bd',fg='#101c2a',padx=16,pady=8);button.pack(pady=14)
    def close():
        if child is None or child.poll() is not None:root.destroy();return
        for d in p.glob('full-*-session-*'):
            if d.name not in known and d.is_dir():(d/'STOP').write_text('Owner requested stop.\n',encoding='utf-8')
        if needs_ack:child.stdin.write('CANCEL\n');child.stdin.flush()
        progress.config(text='正在停止新操作，等待本次操作完成核验。请回聊天。');root.attributes('-topmost',False)
    root.protocol('WM_DELETE_WINDOW',close)
    def poll():
        nonlocal needs_ack
        try:
            while True:
                line=messages.get_nowait()
                if isinstance(line,tuple):
                    if line[1]:show('任务已停止，请回聊天','保持现状，不自行重新执行写入。','#ffb4a2')
                    continue
                log.config(state='normal');log.insert('end',line+'\n');log.see('end');log.config(state='disabled')
                if line.startswith('ARMED'):show('现在插测试板 → 装电池 → ON','①插测试板到无电池相机；②装电池；③拨 ON。\n先不要换线，等窗口下一条提示。','#8de6bd');root.bell()
                elif line.startswith('WAITING_RAM_USB_ENUMERATION'):show('现在换线，不用等待聊天','保持电池和 ON。\n①先拔相机上的整个测试板；②把 Pico 数据线移接相机。\n电脑端不动，接好后保持原状。','#8de6bd');root.bell()
                elif line.startswith('PREPARE_NEXT_PICO_BOOT'):
                    needs_ack=True;show('本批完成，准备下一次冷启动','相机 OFF，拔 USB 和外接供电，等灯灭、镜头停。\n取出电池至少 5 秒，先不装回。\n测试板与相机分离，仅 Pico USB 接电脑。\n确认未出现日常界面后点击继续。','#ffd27d');button.config(text='已断电且未普通启动，继续下一批',state='normal');root.bell()
                elif line.startswith('FULL_COMMITTING'):show('正在恢复，请保持连接','保持电池、ON 和数据线，等待本批完成。','#ffd27d')
                elif line.startswith(('FULL_PROGRESS','FULL_BATCH','HASH_TIMING')):progress.config(text=line[:125])
                elif any(s in line for s in ('"status": "HASH_BENCHMARK_AND_PREFIX_COLD_CHECK_PASSED"','"status": "FULL_FAST_RESTORE_BATCHES_COMPLETE"')):
                    show(label+'已完成，请回聊天','USB 已释放。请回聊天核对结果和下一步。','#8de6bd');root.bell()
                match=re.match(r'RECORD (\d+)/(\d+) ACK',line)
                if match:progress.config(text=f'引导记录 {match[1]} / {match[2]}')
        except queue.Empty:pass
        root.after(100,poll)
    root.after(100,poll);print('RECOVERY_RUNTIME_GUIDE_OPENED; waiting for owner start',flush=True);root.mainloop()
    if child is not None and child.poll() is None:child.wait(timeout=45)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--mode',choices=['hash-check','fast-restore'],required=True)
    p.add_argument('--candidate',type=Path);p.add_argument('--plan',type=Path);a=p.parse_args();main(a.preparation,a.mode,a.candidate,a.plan)
