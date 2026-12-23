import re
import unicodedata
from threading import Lock

pdf_lock = Lock()
STOP = set('的 了 和 是 在 与 或 及 也 都 而 就 有 to a an the of and'.split())


def read(path):
    suffix = path.suffix.lower()
    if suffix == '.docx':
        from docx import Document
        doc = Document(path)
        parts = [p.text for p in doc.paragraphs]
        parts.extend(c.text for t in doc.tables for r in t.rows for c in r.cells)
        return '\n'.join(parts)
    if suffix == '.pdf':
        import pymupdf
        with pdf_lock, pymupdf.open(str(path)) as doc:
            return '\n'.join(page.get_text() for page in doc)
    data = path.read_bytes()
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16')
    if b'\0' in data:
        raise ValueError('疑似二进制')
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode('gb18030')


def tokens(text):
    import jieba
    text = unicodedata.normalize('NFKC', text).casefold()
    return [w for w in jieba.cut(text) if w not in STOP and re.search(r'\w', w)]


def find(files, run):
    import jieba
    from sklearn.feature_extraction.text import TfidfVectorizer
    docs, valid = [], []
    for i, f in enumerate(files, 1):
        run.check()
        try:
            if f.size > 32 * 1024**2:
                raise ValueError('文件超过 32 MiB')
            text = read(f.path)
            if len(text) > 2000000:
                raise ValueError('正文超过 200 万字符')
            words = tokens(text)
            if not words:
                raise ValueError('无有效文字，扫描件需先 OCR')
            f.verify()
            f.preview = text[:3000]
            f.detail = f'{len(text)} 字符'
            docs.append(words)
            valid.append(f)
        except Exception as exc:
            run.skip(f.path, exc)
        run.progress(i, len(files), '读取并分词')
    if len(valid) < 2:
        return
    matrix = TfidfVectorizer(analyzer=lambda words: words, norm='l2').fit_transform(docs)
    for i in range(1, len(valid)):
        run.check()
        scores = (matrix[:i] @ matrix[i].T).tocoo()
        for j, score in zip(scores.row, scores.data):
            run.add(valid[j], valid[i], min(1., round(float(score), 12)))
        run.progress(i, len(valid)-1, '计算余弦相似度')
