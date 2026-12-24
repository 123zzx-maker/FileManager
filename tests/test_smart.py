import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pymupdf
from docx import Document
from PIL import Image, ImageDraw
from openpyxl import load_workbook
from core.duplicate_scan import MODES, Scan, process


class SmartTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root/'cache.sqlite'
        self.a = self.root/'a.txt'
        self.b = self.root/'b.txt'

    def scan(self, index=0, level=1):
        return Scan(list(MODES)[index], self.root, level, self.db).run()

    def test_cache_and_report(self):
        self.a.write_bytes(b'abc')
        self.b.write_bytes(b'abc')
        (self.root/'unique').write_bytes(b'ab')
        self.assertEqual(self.scan().hits, 0)
        result = self.scan()
        self.assertEqual(result.hits, 2)
        self.assertEqual(len(result.rows), 1)
        path = self.root/'test.xlsx'
        result.export(path)
        book = load_workbook(path)
        self.assertEqual(book.active['C2'].value, str(self.a))
        book.close()
        self.b.write_bytes(b'xyz')
        self.assertFalse(self.scan().rows)

    def test_move_and_guard(self):
        self.a.write_bytes(b'abc')
        self.b.write_bytes(b'abc')
        rows = self.scan().rows
        dest = self.root/'dest'
        dest.mkdir()
        self.assertEqual(process(rows, self.root)[0], 0)
        self.b.write_bytes(b'new content')
        self.assertEqual(process(rows, dest)[0], 0)
        self.b.write_bytes(b'abc')
        self.assertEqual(process(self.scan().rows, dest), (1, []))
        self.assertTrue(self.a.exists())
        self.assertTrue((dest/'b.txt').exists())

    @patch('send2trash.send2trash')
    def test_recycle(self, mock):
        self.a.touch()
        self.b.touch()
        self.assertEqual(process(self.scan().rows), (1, []))
        mock.assert_called_once_with(str(self.b))

    def test_text(self):
        text = '中文文档查重测试，春天来了公园里百花盛开。'
        self.a.write_text(text, encoding='gb18030')
        doc = Document()
        doc.add_paragraph(text)
        doc.save(self.root/'test.docx')
        self.b.write_text('completely unrelated', encoding='utf8')
        (self.root/'empty.md').touch()
        result = self.scan(1, .85)
        self.assertEqual(len(result.errors), 1)
        self.assertEqual(len(result.rows), 1)
        self.assertAlmostEqual(result.rows[0][2], 1)

    def test_pdf(self):
        text = 'similar file detection example'
        self.a.write_text(text)
        with pymupdf.open() as doc:
            doc.new_page().insert_text((50, 50), text)
            doc.save(str(self.root/'test.pdf'))
        self.assertEqual(len(self.scan(1, .95).rows), 1)

    def test_picture(self):
        image = Image.new('RGB', (320, 240), 'white')
        ImageDraw.Draw(image).ellipse((10, 40, 130, 110), fill='red')
        image.save(self.root/'big.png')
        image.resize((160, 120)).save(self.root/'small.jpg')
        result = self.scan(2, .85)
        self.assertEqual(len(result.rows), 1)
        self.assertEqual(result.rows[0][0].detail, '320×240')

    def test_cancel(self):
        scan = Scan(list(MODES)[0], self.root, 1, self.db)
        scan.stop.set()
        self.assertRaises(InterruptedError, scan.run)

    def test_distinct_solid_colors(self):
        for color in ('red', 'blue', 'black', 'white'):
            Image.new('RGB', (60, 60), color).save(self.root/(color+'.png'))
        self.assertFalse(self.scan(2, .9).rows)

    def test_near_color_and_exact(self):
        for name, color in [('a', 'red'), ('b', 'red'), ('c', '#fe0000')]:
            Image.new('RGB', (60, 60), color).save(self.root/(name+'.png'))
        self.assertEqual(len(self.scan(2, .9).rows), 3)
        self.assertEqual(len(self.scan(2, 1).rows), 1)

    def test_transparency(self):
        for alpha in (0, 255):
            Image.new('RGBA', (32, 32), (255, 255, 255, alpha)).save(self.root/f'{alpha}.png')
        self.assertFalse(self.scan(2, .9).rows)

    def test_resized_solid(self):
        for width in (64, 128):
            Image.new('RGB', (width, width), 'blue').save(self.root/f'{width}.png')
        self.assertEqual(self.scan(2, .9).rows[0][2], .9999)
