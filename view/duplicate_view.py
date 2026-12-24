import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from PIL import Image, ImageOps, ImageTk
from conf import settings
from core.duplicate_scan import MODES, Scan, process

# Serialize scans and file operations, even when switching pages.
WORKER = ThreadPoolExecutor(max_workers=1)
HINTS = [
    '全部文件  ·  大小预筛选 + SHA-256  ·  处理前逐字节复核',
    'TXT / MD / LOG / DOCX / PDF  ·  中文分词 + TF-IDF  ·  高亮前 3000 字中的相同片段',
    'JPG / PNG / BMP / WEBP  ·  pHash + 颜色  ·  优先将像素较多的一张列为 A，建议人工复核'
]


class DuplicateFrame(ttk.Frame):
    def __init__(self, master, mode):
        super().__init__(master)
        self.mode = mode
        self.kind = list(MODES).index(mode)
        self.busy = False
        self.scan = None
        self.checked = set()
        ttk.Label(self, text=mode, font=('Microsoft YaHei', 16, 'bold')).pack(anchor='w')
        ttk.Label(self, text=HINTS[self.kind]).pack(anchor='w', pady=6)
        top = ttk.Frame(self)
        top.pack(fill='x')
        self.folder = tk.StringVar()
        ttk.Entry(top, textvariable=self.folder).pack(side='left', fill='x', expand=True)
        ttk.Button(top, text='选择目录', command=self.choose).pack(side='left', padx=4)
        self.level = tk.StringVar(value=['100', '85', '90'][self.kind])
        if self.kind:
            ttk.Label(top, text='阈值 %').pack(side='left')
            ttk.Entry(top, textvariable=self.level, width=6).pack(side='left')
        self.start_btn = ttk.Button(top, text='开始扫描', command=self.start)
        self.start_btn.pack(side='left', padx=4)
        self.stop_btn = ttk.Button(top, text='停止', command=lambda: self.scan.stop.set(), state='disabled')
        self.stop_btn.pack(side='left')
        self.bar = ttk.Progressbar(self)
        self.bar.pack(fill='x', pady=8)
        self.note = tk.StringVar(value='递归扫描子目录。单击首列勾选，选中行查看详情。')
        ttk.Label(self, textvariable=self.note).pack(anchor='w')
        actions = ttk.Frame(self)
        actions.pack(side='bottom', fill='x', pady=6)
        for label, command in [('导出 Excel', self.export), ('查看跳过项', self.errors),
                               ('取消勾选', self.clear_checks), ('移动勾选的 B', lambda: self.apply(True)),
                               ('将勾选的 B 送入回收站', lambda: self.apply(False))]:
            ttk.Button(actions, text=label, command=command).pack(side='left', padx=3)
        self.counter = tk.StringVar(value='已勾选 0')
        ttk.Label(actions, textvariable=self.counter).pack(side='right')
        previews = ttk.Frame(self)
        previews.pack(side='bottom', fill='x', pady=6)
        self.boxes = []
        for title in ['A  ·  保留', 'B  ·  仅处理勾选项']:
            frame = ttk.LabelFrame(previews, text=title)
            frame.pack(side='left', fill='both', expand=True, padx=2)
            box = ScrolledText(frame, height=13, width=32, wrap='char', state='disabled')
            box.pack(fill='both', expand=True)
            box.tag_configure('same', background='#ffec9e')
            self.boxes.append(box)
        table = ttk.Frame(self)
        table.pack(fill='both', expand=True, pady=5)
        self.tree = ttk.Treeview(table, columns=('pick','group','score','a','b','size'),
                                 show='headings', selectmode='browse', height=7)
        for key, label, width in zip(self.tree['columns'],
                ['勾选 B', '组号', '相似度', '文件 A', '文件 B', 'B 大小'],
                [60, 55, 85, 230, 230, 105]):
            self.tree.heading(key, text=label)
            self.tree.column(key, width=width, stretch=key in ('a','b'))
        scroll = ttk.Scrollbar(table, command=self.tree.yview)
        scroll.pack(side='right', fill='y')
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(fill='both', expand=True)
        self.tree.bind('<Button-1>', self.toggle)
        self.tree.bind('<<TreeviewSelect>>', self.preview)

    def choose(self):
        path = filedialog.askdirectory(parent=self)
        if path:
            self.folder.set(path)

    def reset(self):
        self.tree.delete(*self.tree.get_children())
        self.checked.clear()
        self.counter.set('已勾选 0')
        for box in self.boxes:
            box.configure(state='normal')
            box.delete('1.0', 'end')
            box.configure(state='disabled')
            box.photo = None
        self.scan = None

    def start(self):
        folder = self.folder.get().strip()
        try:
            level = float(self.level.get()) / 100
            if not folder or not Path(folder).is_dir() or not 0 < level <= 1:
                raise ValueError
        except ValueError:
            return messagebox.showerror('输入有误', '请选择目录，阈值须大于 0 且不超过 100')
        self.reset()
        self.scan = Scan(self.mode, folder, level, Path(settings.DB_DIR)/'smart.sqlite3')
        self.stop_btn.configure(state='normal')
        self.submit(self.scan.run, self.show)

    def submit(self, task, callback):
        self.busy = True
        self.start_btn.configure(state='disabled')
        future = WORKER.submit(task)

        def poll():
            if not future.done():
                if callback == self.show:
                    label, self.bar['value'] = self.scan.status
                    self.note.set(label)
                self.after(120, poll)
                return
            self.busy = False
            self.start_btn.configure(state='normal')
            self.stop_btn.configure(state='disabled')
            try:
                callback(future.result())
            except InterruptedError:
                self.reset()
                self.note.set('已停止')
            except Exception as exc:
                self.reset()
                self.note.set('任务失败')
                messagebox.showerror(self.mode, str(exc))
        poll()

    def show(self, scan):
        self.bar['value'] = 100
        note = f'扫描 {scan.count} 个文件   匹配 {len(scan.rows)} 对   跳过 {len(scan.errors)} 项'
        if not self.kind:
            total = sum(b.size for _, b, *_ in scan.rows if b.stamp[-1] == 1)
            note += f'   可节省约 {total:,} 字节   缓存命中 {scan.hits}'
        if scan.partial:
            note += '   已截断，仅显示前 5000 对'
        self.note.set(note)
        for i, (a, b, score, group) in enumerate(scan.rows):
            self.tree.insert('', 'end', iid=str(i), values=(
                '□', group or '—', f'{score:.2%}', a.path.name, b.path.name, f'{b.size:,} B'))
        if scan.rows:
            self.tree.selection_set('0')

    def toggle(self, event):
        key = self.tree.identify_row(event.y)
        if self.busy or not key or self.tree.identify_column(event.x) != '#1':
            return
        self.checked.symmetric_difference_update({key})
        self.tree.set(key, 'pick', '☑' if key in self.checked else '□')
        self.counter.set(f'已勾选 {len(self.checked)}')

    def clear_checks(self):
        for key in self.checked:
            self.tree.set(key, 'pick', '□')
        self.checked.clear()
        self.counter.set('已勾选 0')

    def preview(self, event=None):
        selection = self.tree.selection()
        if not selection or not self.scan:
            return
        a, b, *_ = self.scan.rows[int(selection[0])]
        matches = SequenceMatcher(None, a.preview, b.preview).get_matching_blocks()
        for side, (box, f) in enumerate(zip(self.boxes, (a, b))):
            box.configure(state='normal')
            box.delete('1.0', 'end')
            box.insert('end', f'{f.path}\n{f.size:,} 字节  {f.detail}\n')
            if self.kind == 1:
                box.insert('end', f.preview)
                for match in matches:
                    if match.size >= 4:
                        start = match[side]
                        box.tag_add('same', f'3.0+{start}c', f'3.0+{start+match.size}c')
            if self.kind == 2:
                try:
                    f.verify()
                    with Image.open(f.path) as source:
                        source.thumbnail((345, 145))
                        box.photo = ImageTk.PhotoImage(ImageOps.exif_transpose(source))
                    box.image_create('end', image=box.photo)
                except Exception as exc:
                    box.insert('end', str(exc))
            box.configure(state='disabled')

    def errors(self):
        if self.scan and not self.busy:
            lines = [f'{p}  {e}' for p, e in self.scan.errors[:12]]
            messagebox.showinfo('前 12 项，完整记录见 Excel', '\n'.join(lines) or '无跳过项')

    def export(self):
        if self.busy or not self.scan:
            return
        path = filedialog.asksaveasfilename(defaultextension='.xlsx', filetypes=[('Excel','*.xlsx')])
        if path:
            try:
                self.scan.export(path)
                messagebox.showinfo('导出成功', path)
            except Exception as exc:
                messagebox.showerror('导出失败', str(exc))

    def apply(self, move):
        if self.busy or not self.checked:
            return
        rows = [self.scan.rows[int(i)] for i in self.checked]
        paths = sorted({str(row[1].path) for row in rows})
        dest = filedialog.askdirectory(title='选择同一磁盘上的目标目录') if move else None
        if move and not dest:
            return
        action = f'移动至 {dest}' if move else '送入系统回收站'
        msg = f'将 {len(paths)} 个 B 文件{action}？\n'
        if self.kind:
            msg += '相似度不代表内容一致，请先核对预览。\n'
        msg += '\n'.join(paths[:8]) + ('\n…' if len(paths)>8 else '')
        if messagebox.askyesno('确认处理勾选的文件', msg, default='no'):
            self.note.set('正在复核并处理文件…')
            self.submit(lambda: process(rows, dest), self.completed)

    def completed(self, result):
        done, errors = result
        self.reset()
        self.note.set(f'已处理 {done} 个，跳过 {len(errors)} 个。请重新扫描。')
        if errors:
            messagebox.showwarning('未处理的文件（前 8 项）', '\n'.join(errors[:8]))
