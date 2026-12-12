import unittest
from core.ocr import to_translit,tidy
from core.galik_ocr import normalize_galik_ocr
from core.translit_todo import todo_to_translit,normalize_ocr

class GalikOCR(unittest.TestCase):
 def test_corrected_mantra(self):
  text='ᢀᡆ ᡏᠠ᠋ ᢏᡅ ᡌᠠᡑ ᡏᡄ ᢀᠾᡃᡉ'
  self.assertEqual(normalize_galik_ocr(text),text)
  self.assertEqual(to_translit(text),'oṃ má ṇi pad me ʰ:üṁ')
 def test_historical_reading(self):
  text='ᢀᡆ ᡏᠠ᠋ ᢏᡅ ᡌᠠᡃᡑ ᡏᡄ ᢀᠾᡃᡇ'
  self.assertEqual(to_translit(normalize_galik_ocr(text)),'oṃ má ṇi pād me ʰ:uṃ')
 def test_rendered_mantra_through_ocr(self):
  import io
  from core.todo_image import render_todo_paragraph
  from core.ocr import recognize
  text='ᢀᡆ ᡏᠠ᠋ ᢏᡅ ᡌᠠᡑ ᡏᡄ ᢀᠾᡃᡉ'
  picture=render_todo_paragraph(text,font_size=64,max_column_height=5000,margin=40)
  data=io.BytesIO();picture.save(data,format='PNG')
  result=recognize(data.getvalue(),overlay=False,script='todo')
  self.assertEqual(result.todo,text)
  self.assertEqual(result.translit,'oṃ má ṇi pad me ʰ:üṁ')
 def test_other_galik(self):
  self.assertEqual(to_translit('ᡋᡆᡑᠾᡅ ᠰᠠᢐᢦ'),'bodʰi saťṽ')
  self.assertEqual(to_translit('ᢎᠠᡎᡅᠨᡅ'),'ḍagini')
  self.assertEqual(tidy('ᠾ ᢀ'),'ᠾ ᢀ')
 def test_ordinary_unchanged(self):
  for s in ('ᡋᡇᠷᡍᠠᠨ ᡋᠠᡎᠱᡅ','ᡏᠠ᠋'):
   self.assertEqual(to_translit(s),todo_to_translit(s));self.assertEqual(normalize_galik_ocr(s),normalize_ocr(s))
