"""Automatic ARM, board confirmation, stable LOW, then automatic battery-edge send."""
import queue,subprocess,threading,re
from pathlib import Path
import tkinter as tk

def run(preparation,title,command,readonly):
    p=Path(preparation).resolve();root=tk.Tk();root.title('A6700 Pico · '+title);root.geometry('900x590+70+50');root.configure(bg='#101c2a');root.attributes('-topmost',True)
    heading=tk.Label(root,text='正在准备 Pico，请先保持相机断电',font=('Microsoft YaHei',20,'bold'),bg='#101c2a',fg='#f3f7fc',wraplength=840,justify='left');heading.pack(fill='x',padx=25,pady=(22,12))
    body=tk.Label(root,text='测试板先不插相机，电池先不装。\nPico USB 保持接电脑，第二根线的相机端先空着。',font=('Microsoft YaHei',14),bg='#101c2a',fg='#d4e0f0',wraplength=840,justify='left');body.pack(fill='x',padx=25,pady=8)
    progress=tk.Label(root,text='本轮只读' if readonly else '本轮按冻结备份续传',font=('Microsoft YaHei',12),bg='#101c2a',fg='#8de6bd',anchor='w');progress.pack(fill='x',padx=25,pady=8)
    log=tk.Text(root,height=6,bg='#16283a',fg='#a9c4df',font=('Consolas',10),state='disabled');log.pack(fill='both',expand=True,padx=25,pady=8)
    child=None;q=queue.Queue();phase='starting';known={d.name for d in p.glob('full-*-session-*')}
    def show(h,b,color='#f3f7fc'):
        heading.config(text=h,fg=color);body.config(text=b)
        if color in ('#8de6bd','#ffd27d'):root.deiconify();root.lift();root.focus_force();root.bell()
    def confirm():
        nonlocal phase
        if child is None or child.poll() is not None:return
        if phase=='power':
            child.stdin.write('BOARD_CONNECTED\n');child.stdin.flush();phase='sending';button.config(state='disabled')
            show('已确认测试板连接，正在检查断电基线','电池仍保持未装；等提示后再装电池。')
        elif phase=='prepare':
            child.stdin.write('PREPARED_NO_NORMAL_BOOT\n');child.stdin.flush();phase='starting';button.config(state='disabled')
            show('正在准备下一次 Pico 引导','测试板与相机分离，电池先不装；等绿色提示。')
    button=tk.Button(root,text='等待 Pico 就绪',command=confirm,state='disabled',font=('Microsoft YaHei',13,'bold'),bg='#8de6bd',fg='#101c2a',padx=16,pady=8);button.pack(pady=14)
    def start():
        nonlocal child
        child=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',bufsize=1,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        def read():
            for line in child.stdout:print(line.rstrip(),flush=True);q.put(line.rstrip())
            q.put(('exit',child.wait()))
        threading.Thread(target=read,daemon=True).start()
    def close():
        if child is None or child.poll() is not None:root.destroy();return
        for d in p.glob('full-*-session-*'):
            if d.name not in known and d.is_dir():(d/'STOP').write_text('Owner requested stop.\n',encoding='utf-8')
        if phase in ('power','battery','prepare','starting','between'):
            try:child.stdin.write('CANCEL\n');child.stdin.flush()
            except (OSError,BrokenPipeError):pass
        progress.config(text='正在停止新增操作，等待状态核对。');root.attributes('-topmost',False)
    root.protocol('WM_DELETE_WINDOW',close)
    def poll():
        nonlocal phase
        try:
            while True:
                line=q.get_nowait()
                if isinstance(line,tuple):
                    button.config(state='disabled');phase='finished'
                    if line[1]:show('本轮已停止，请回到聊天','保持现状，不自行重试。','#ffb4a2')
                    else:show('本轮完成，USB 已释放','请立即相机 OFF，拔相机端数据线，等灯灭、镜头停后取出电池。\n测试板分离，Pico USB 保持连接，再回聊天。','#8de6bd')
                    continue
                line=line.replace('再把Pico数据线移到相机','把第二根数据线接到相机，Pico USB 保持连接')
                log.config(state='normal');log.insert('end',line+'\n');log.see('end');log.config(state='disabled')
                if line.startswith('ARMED'):
                    phase='power';show('先只插入测试板，电池不要装','把测试板插到无电池相机，电池暂时保持在外。\n然后点击底部按钮；等下一条提示再装电池。','#8de6bd')
                    button.config(text='测试板已插好，电池仍未装',state='normal')
                elif line.startswith('READY_FOR_BATTERY'):
                    phase='battery';show('现在装入电池 → ON，自动发送','无须再点击按钮。装电池并拨 ON 后，等待发送完成的换线提示。','#8de6bd');button.config(state='disabled')
                elif line.startswith('WAITING_RAM_USB_ENUMERATION'):
                    phase='running';show('现在接相机数据线','保持电池和 ON。先拔相机上的整个测试板，再插第二根相机数据线。\nPico USB 保持连接。','#8de6bd')
                elif line.startswith('DARWIN_RUNTIME'):
                    phase='observing';show('正在只读计时观察，请保持连接','本次最长约 17 分钟，无需重复插拔。\n保持电池、ON 和数据线，等待窗口完成提示。');progress.config(text=line)
                elif line.startswith('COLD_READ_USB_RELEASED'):
                    phase='between';show('本批只读已结束，USB 已释放','请立即相机 OFF，拔相机端数据线，等灯灭、镜头停后取电池。\n电脑继续保存核验结果，请等待下一条提示。','#8de6bd');button.config(state='disabled')
                elif line.startswith('PREPARE_NEXT_PICO_BOOT'):
                    phase='prepare';show('本批完成，请准备下一次冷启动','相机 OFF，拔相机端 USB，等灯灭、镜头停后取电池至少 5 秒。\n测试板分离，Pico USB 保持连接。\n确认未出现日常界面后点击下方按钮。','#ffd27d')
                    button.config(text='已断电且未普通启动，准备下一批',state='normal')
                elif line.startswith('FULL_COMMITTING'):show('正在恢复，请保持连接','保持电池、ON 和数据线，等待本批完成。','#ffd27d')
                elif line.startswith(('FULL_PROGRESS','POWER_GATE_SMOKE')):progress.config(text=line[:135])
                m=re.match(r'RECORD (\d+)/(\d+) ACK',line)
                if m:progress.config(text=f'引导记录 {m[1]} / {m[2]}')
        except queue.Empty:pass
        root.after(100,poll)
    root.after(100,start);root.after(100,poll);print('PREBATTERY_GUIDE_OPENED; auto ARM, confirm attached board with battery OUT',flush=True);root.mainloop()
    if child is not None and child.poll() is None:child.wait(timeout=45)
