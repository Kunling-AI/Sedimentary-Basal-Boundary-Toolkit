"""OCR contract and PDF preview regressions without OS-specific runtimes."""
from pathlib import Path
import io
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
import portable_ocr
from paper_import.discovery import ocr_lines
from services.pdf_preview import render_pdf
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

TSV = ('level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'
       '4\t1\t1\t1\t1\t0\t0\t0\t0\t0\t-1\t\n'
       '5\t1\t1\t1\t1\t1\t10\t20\t30\t8\t95\tFig.\n'
       '5\t1\t1\t1\t1\t2\t45\t20\t12\t8\t95\t9\n'
       '5\t1\t2\t1\t1\t1\t10\t80\t30\t8\t95\tFig.\n'
       '5\t1\t2\t1\t1\t2\t45\t80\t12\t8\t95\t9\n')


class PortabilityTests(unittest.TestCase):
    def test_tesseract_rectangles_keep_distinct_identical_lines(self):
        data = portable_ocr.parse_tsv(TSV)
        self.assertEqual(data['text'], 'Fig. 9\nFig. 9')
        self.assertEqual(data['words'][0]['x'], 10)
        self.assertNotEqual(data['words'][0]['line_id'], data['words'][2]['line_id'])
        with tempfile.TemporaryDirectory() as directory:
            with patch('paper_import.discovery.recognize', return_value=data):
                lines, error = ocr_lines(Image.new('RGB', (200, 100)), Path(directory), None, 100, 50)
        self.assertIsNone(error)
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]['text'], 'Fig. 9')
        self.assertEqual(lines[0]['x1'], 28.5)
        self.assertEqual(lines[1]['top'], 40)

    def test_tesseract_failure_is_reported_to_caller(self):
        with patch('portable_ocr.shutil.which', return_value=None):
            with self.assertRaisesRegex(RuntimeError, 'Tesseract'):
                portable_ocr.recognize('missing.png')

    def test_tesseract_uses_selected_languages_and_returns_word_contract(self):
        with patch('portable_ocr.shutil.which', return_value='/bin/tesseract'):
            with patch.dict('os.environ', {'TOOLKIT_OCR_LANG': 'eng+chi_sim'}):
                with patch('portable_ocr.subprocess.run', return_value=types.SimpleNamespace(stdout=TSV)) as run:
                    data = portable_ocr.recognize('figure with spaces.png')
        self.assertEqual(run.call_args.args[0], ['/bin/tesseract','figure with spaces.png','stdout','-l','eng+chi_sim','tsv'])
        self.assertEqual(data['backend'], 'tesseract')
        self.assertEqual(len(data['words']), 4)

    def test_pdf_preview_renders_without_poppler(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root/'sample.pdf'
            canvas = Canvas(str(pdf), pagesize=(144, 72))
            canvas.drawString(10, 30, 'Preview')
            canvas.save()
            with patch('services.pdf_preview.shutil.which', return_value=None):
                with patch('services.pdf_preview.Path.home', return_value=root/'no-bundled-tools'):
                    result = render_pdf(pdf, root/'preview')
            self.assertEqual(result['page_count'], 1)
            self.assertEqual(result['width'], 600)
            self.assertEqual(result['height'], 300)
            with Image.open(root/'preview/page.png') as image:
                self.assertEqual(image.size, (600, 300))


if __name__ == '__main__':
    unittest.main()
