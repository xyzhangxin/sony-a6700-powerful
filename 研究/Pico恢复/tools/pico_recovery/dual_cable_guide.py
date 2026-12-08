"""Dual-cable physical display; fixed callers retain all device operations."""
import queue,subprocess,threading,re
from pathlib import Path
import tkinter as tk
def run(preparation,title,command,readonly=True):
    p=Path(preparation).resolve();root=tk.Tk();root.title('A6700 Pico · '+title);root.geometry('870x550+70+50');root.configure(bg='#101c2a');root.attributes('-topmost',True)
    heading=tk.Label(root,text='先点击底部按钮开始'+title,font=('Microsoft YaHei',20,'bold'),bg='#101c2a',fg='#f3f7fc',wraplength=810,justify='left');heading.pack(fill='x',padx=25,pady=(22,12))
    body=tk.Label(root,text='相机 OFF，电池未装，测试板分离。\nPico USB 一直接电脑；第二根线的电脑端接好，相机端先空着。\n'+('本轮只读。' if readonly else '本轮按冻结计划写回原始备份。'),font=('Microsoft YaHei',14),bg='#101c2a',fg='#d4e0f0',wraplength=810,justify='left');body.pack(fill='x',padx=25,pady=8)
    progress=tk.Label(root,text='',font=('Microsoft YaHei',12),bg='#101c2a',fg='#8de6bd',anchor='w');progress.pack(fill='x',padx=25,pady=8)
    log=tk.Text(root,height=6,bg='#16283a',fg='#a9c4df',font=('Consolas',10),state='disabled');log.pack(fill='both',expand=True,padx=25,pady=8)
    child=None;q=queue.Queue();known={d.name for d in p.glob('full-*-session-*')}
    def show(h,b,color='#f3f7fc'):
        heading.config(text=h,fg=color);body.config(text=b)
        if color=='#8de6bd':root.deiconify();root.lift();root.focus_force();root.bell()
    def start():
        nonlocal child
        if child is not None:return
        child=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',bufsize=1,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        button.config(state='disabled');show('正在核对 Pico，先不要插相机','看到绿色插板提示后，再插板、装电池、ON。')
        def read():
            for line in child.stdout:print(line.rstrip(),flush=True);q.put(line.rstrip())
            q.put(('exit',child.wait()))
        threading.Thread(target=read,daemon=True).start()
    button=tk.Button(root,text='准备完成，开始'+title,command=start,font=('Microsoft YaHei',13,'bold'),bg='#8de6bd',fg='#101c2a',padx=16,pady=8);button.pack(pady=14)
    def close():
        if child is None or child.poll() is not None:root.destroy();return
        for d in p.glob('full-*-session-*'):
            if d.name not in known and d.is_dir():(d/'STOP').write_text('Owner requested stop.\n',encoding='utf-8')
        progress.config(text='已请求停止新操作；等待当前核验完成。');root.attributes('-topmost',False)
    root.protocol('WM_DELETE_WINDOW',close)
    def poll():
        try:
            while True:
                line=q.get_nowait()
                if isinstance(line,str):line=line.replace('再把Pico数据线移到相机','把第二根数据线接到相机，Pico USB 保持连接')
                if isinstance(line,tuple):
                    if line[1]:show('本轮停止，请回到聊天','保持当前状态，不自行重试。','#ffb4a2')
                    else:show('本轮完成，USB 已释放','请相机 OFF，拔 USB 和外接供电，等灯灭、镜头停后取出电池。\n拔相机数据线的相机端，测试板分离；Pico USB 保持连接，再回聊天。','#8de6bd')
                    continue
                log.config(state='normal');log.insert('end',line+'\n');log.see('end');log.config(state='disabled')
                if line.startswith('ARMED'):show('现在插测试板 → 装电池 → ON','①插测试板到无电池相机；②装电池；③拨 ON。\n等待发送完成后立即换线。','#8de6bd')
                elif line.startswith('WAITING_RAM_USB_ENUMERATION'):show('现在立即换线','保持电池和 ON。先拔相机上的整个测试板，再把第二根数据线插入相机；Pico USB 不拔。\n电脑端不动，接好后保持原状。','#8de6bd')
                elif line.startswith('FULL_COMMITTING'):show('正在恢复，请保持连接','保持电池、ON 和 USB。等待完成提示。','#ffd27d')
                elif line.startswith(('FULL_PROGRESS','SPEED_TIMING')):progress.config(text=line[:125])
                m=re.match(r'RECORD (\d+)/(\d+) ACK',line)
                if m:progress.config(text=f'引导记录 {m[1]} / {m[2]}')
        except queue.Empty:pass
        root.after(100,poll)
    root.after(100,poll);print('FIXED_RUNNER_GUIDE_OPENED; click start',flush=True);root.mainloop()
    if child is not None and child.poll() is None:child.wait(timeout=45)
