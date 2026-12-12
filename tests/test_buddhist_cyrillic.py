import unicodedata,unittest
from core.to_cyrillic import to_cyrillic
from core.buddhist_cyrillic import find_buddhist_cyrillic
class BuddhistCyrillic(unittest.TestCase):
 def test_mantras(self):
  tests={'oṃ má ṇi pad me ʰ:üṁ':'Ом мани падме хум',
   'oṃ má ṇi pād me ʰ:uṃ':'Ом мани падме хум',
   'ommanipadmehung':'Ом мани падме хум',
   'oṃ dara düd dara dürü sṽ ʰá:':'Ом дара дүд дара дүрү сууха',
   'om tare tuttare ture soha':'Ом таре туттаре туре сууха',
   'oṃ a ʰ:uṃ':'Ом а хум',
   'oṃ vaẑra pā ṇi ʰ:uṃ pad':'Ом ваҗра пани хум пад'}
  for a,b in tests.items():
   with self.subTest(a=a):self.assertEqual(to_cyrillic(a),b)
 def test_terms_and_forms(self):
  tests={'bodʰi':'Бодь','bodʰi saťṽ':'Бодьсад','bodhi sadw yin':'Бодьсадын',
   'bodhi sadw nar':'Бодьсаднр','bodhi sadw du':'Бодьсадд',
   'mañẑušri':'Манзушри','mañẑušri yin':'Манзушрин','očirbāni':'Очрвань','caγān maxalai':'Цаһан махла','arỹ balo':'Арьябал','šang ʰá lá':'Шаңхала',
   'šang ʰá lá yin':'Шаңхалан','burxan baqši':'Бурхн багш','dara eke':'Дара-эк','dāre ekeyin':'Дара-экин','maṇi':'Маань'}
  for a,b in tests.items():
   with self.subTest(a=a):self.assertEqual(to_cyrillic(a),b)
 def test_context_and_bounds(self):
  self.assertEqual(to_cyrillic('bodʰi saťṽ, bodʰi!'),'Бодьсад, бодь!')
  self.assertEqual(to_cyrillic('bodʰi saťṽ, kele bēr'),'Бодьсад, келәр')
  self.assertEqual(to_cyrillic('bodʰi, mañẑušri!'),'Бодь, Манзушри!')
  self.assertEqual(to_cyrillic(unicodedata.normalize('NFD','oṃ má ṇi pad me ʰ:üṁ')),'Ом мани падме хум')
  self.assertFalse(find_buddhist_cyrillic('bodhisattvax'))
  self.assertEqual(to_cyrillic('kele bēr'),'Келәр')
 def test_todo_input_to_cyrillic(self):
  from core.pipeline import process,TARGET_TRANSLIT
  text='ᢀᡆ ᡏᠠ᠋ ᢏᡅ ᡌᠠᡑ ᡏᡄ ᢀᠾᡃᡉ'
  result=process(text,TARGET_TRANSLIT)
  self.assertEqual(result.translit,'oṃ má ṇi pad me ʰ:üṁ')
  self.assertEqual(result.cyrillic,'Ом мани падме хум')
 def test_ocr_path(self):
  from core.ocr import to_cyrillic_columns,to_translit
  t='ᢀᡆ ᡏᠠ᠋ ᢏᡅ ᡌᠠᡑ ᡏᡄ ᢀᠾᡃᡉ'
  self.assertEqual(to_cyrillic_columns([to_translit(t)]),['Ом мани падме хум'])
