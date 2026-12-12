import unittest
from core.buddhist_mantras import find_mantras, convert_translit, MANI_LAT, TARA_LAT, AH_LAT, VAJRA_LAT
from core.pipeline import process, TARGET_TODO, TARGET_TRANSLIT

class Mantras(unittest.TestCase):
 def test_variants(self):
  groups=[
   (MANI_LAT,['ом мани падме хум','ом мани пад ме хунг','омманипадмехум','о ма ни падме хум']),
   (TARA_LAT,['ом таре туттаре туре соха','омтаретуттаретуресооха','ом таре туттаре сооха','ом дара дуд дара дуру сууха']),
   (AH_LAT,['ом а хум','омахунг','om ah hung']),
   (VAJRA_LAT,['ом ваджра па ни хум пад','омваҗрапаниһунгпад','om vajra pani hung phat']),
  ]
  for latin,variants in groups:
   for text in variants:
    with self.subTest(text=text):
     m=find_mantras(text); self.assertEqual(len(m),1); self.assertEqual(m[0][2],latin)
     self.assertEqual(find_mantras(latin)[0][2],latin)
     self.assertEqual(process(text,TARGET_TODO).todo,m[0][3])
     self.assertEqual(process(text,TARGET_TRANSLIT).translit,latin)
 def test_user_corrected_mantra(self):
  for text in ['ом мани падме хунг', 'oṃ má ṇi pad me ʰ:üṁ']:
   res=process(text,TARGET_TODO)
   self.assertEqual(res.translit,'oṃ má ṇi pad me ʰ:üṁ')
   self.assertEqual(res.todo,'ᢀᡆ ᡏᠠ᠋ ᢏᡅ ᡌᠠᡑ ᡏᡄ ᢀᠾᡃᡉ')
 def test_boundaries(self):
  for text in ['домахум','ом а хуммер','ом ваджра пани хум','ом таре туттаре']:
   self.assertEqual(find_mantras(text),[],text)
 def test_two_in_context(self):
  text='ом мани падме хум, ом а хунг!'
  m=find_mantras(text); self.assertEqual(len(m),2)
  self.assertEqual(convert_translit(text,lambda x:x),m[0][3]+', '+m[1][3]+'!')
