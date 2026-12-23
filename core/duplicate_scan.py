import os
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from core import hash_duplicate, image_duplicate, text_duplicate

MODES = {
    '哈希码查重': (None, hash_duplicate.find),
    '相似文本查重': ({'.txt', '.md', '.log', '.pdf', '.docx'}, text_duplicate.find),
    '相似图片查重': ({'.jpg', '.jpeg', '.png', '.bmp', '.webp'}, image_duplicate.find)
}


def stamp(path):
    info = path.stat()
    return (info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_dev, info.st_ino,
            info.st_nlink)


@dataclass
class File:
    path: Path
    stamp: tuple
    detail: str = ''
    preview: str = ''

    @property
    def size(self):
        return self.stamp[0]

    def verify(self):
        if self.path.is_symlink() or self.path.resolve() != self.path or stamp(self.path) != self.stamp:
            raise OSError('路径或文件已变化，请重新扫描')


class Full(Exception):
    pass


class Scan:
    def __init__(self, mode, folder, threshold, db):
        self.mode, self.folder, self.db = mode, Path(folder).resolve(), Path(db).resolve()
        self.threshold = threshold
        self.stop = Event()
        self.status = ('正在遍历目录', 0)
        self.rows, self.errors = [], []
        self.hits = self.count = 0
        self.partial = False

    def check(self):
        if self.stop.is_set():
            raise InterruptedError('已停止扫描')

    def progress(self, i, total, label):
        self.status = (f'{label}  {i}/{total}', 100*i/total)

    def skip(self, path, exc):
        self.errors.append((str(path), str(exc)))

    def add(self, a, b, score, group=None):
        if score >= self.threshold:
            if len(self.rows) >= 5000:
                raise Full
            self.rows.append((a, b, score, group))

    def run(self):
        if not 0 < self.threshold <= 1 or not self.folder.is_dir():
            raise ValueError('请检查目录与阈值')
        extensions, find = MODES[self.mode]
        files = []
        seen = set()
        for root, dirs, names in os.walk(self.folder, onerror=lambda e: self.skip(e.filename, e)):
            self.check()
            dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(root,d))
                             and not getattr(os.path, 'isjunction', lambda p: False)(os.path.join(root,d)))
            for name in sorted(names):
                self.check()
                p = Path(root) / name
                if extensions and p.suffix.lower() not in extensions:
                    continue
                if p.parent == self.db.parent and name.startswith(self.db.name):
                    continue
                try:
                    if p.is_symlink() or not p.is_file() or p.resolve() != p:
                        continue
                    info = stamp(p)
                    identity = info[3:5]
                    if info[4] and identity in seen:
                        continue
                    seen.add(identity)
                    files.append(File(p, info))
                except OSError as exc:
                    self.skip(p, exc)
        self.count = len(files)
        try:
            find(files, self)
        except Full:
            self.partial = True
        self.check()
        if extensions:
            self.rows.sort(key=lambda row: -row[2])
        return self

    def export(self, path):
        from openpyxl import Workbook
        wb = Workbook()
        sheet = wb.active
        sheet.title = self.mode
        sheet.append(['组号', '相似度', '文件 A', '字节 A', '详情 A', '文件 B', '字节 B', '详情 B'])
        for a, b, score, group in self.rows:
            sheet.append([group, score, str(a.path), a.size, a.detail, str(b.path), b.size, b.detail])
            sheet.cell(sheet.max_row, 2).number_format = '0.00%'
        sheet.freeze_panes = 'C2'
        sheet.auto_filter.ref = sheet.dimensions
        for col in 'CFEH':
            sheet.column_dimensions[col].width = 48
        log = wb.create_sheet('扫描记录')
        log.append(['目录', str(self.folder)])
        log.append(['阈值', self.threshold])
        log.append(['文件数', self.count])
        log.append(['达到结果上限', str(self.partial)])
        log.append(['跳过的路径', '原因'])
        for p, reason in self.errors:
            log.append([p, reason])
            log.cell(log.max_row, 2).data_type = 's'
        wb.save(path)


def process(rows, destination=None):
    """Process only B files. A files in this batch must remain available."""
    keep = {a.path for a, *_ in rows}
    done, errors = set(), []
    for a, b, score, group in rows:
        if b.path in done:
            continue
        try:
            if b.path in keep:
                raise ValueError('同时是所选行的 A 文件，已保护')
            a.verify()
            b.verify()
            if group:
                with a.path.open('rb') as left, b.path.open('rb') as right:
                    while True:
                        block = left.read(1024*1024)
                        if block != right.read(1024*1024):
                            raise ValueError('逐字节复核未通过')
                        if not block:
                            break
                a.verify()
                b.verify()
            if destination:
                target = Path(destination) / b.path.name
                if target.exists() or target.is_symlink():
                    raise FileExistsError('目标已存在同名文件')
                # On Windows rename refuses collisions and cross-volume moves.
                b.path.rename(target)
            else:
                from send2trash import send2trash
                send2trash(str(b.path))
            done.add(b.path)
        except Exception as exc:
            errors.append(f'{b.path}  {exc}')
    return len(done), errors
