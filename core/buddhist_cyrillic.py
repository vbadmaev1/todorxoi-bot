"""Подтверждённые калмыцкие формы буддийских терминов и кириллические записи мантр."""
import re
import unicodedata
from .buddhist_mantras import find_mantras, SEP

# Основы и окончания даны отдельно, чтобы не обрезать продолжения слов.
_BODHI = r'(?:bodʰi|bodhi|bodi|bodki)'
_SATTVA = r'(?:saťṽ|saṫṽ|sadw|sadv|sado|sattva|satva)'
_TERMS = [
 (re.compile(r'(?<!\w)'+_BODHI+SEP+_SATTVA+SEP+r'(?:nartu)(?!\w)',re.I),'бодьсаднрт'),
 (re.compile(r'(?<!\w)'+_BODHI+SEP+_SATTVA+SEP+r'(?:nar)(?!\w)',re.I),'бодьсаднр'),
 (re.compile(r'(?<!\w)'+_BODHI+SEP+_SATTVA+SEP+r'(?:yin)(?!\w)',re.I),'бодьсадын'),
 (re.compile(r'(?<!\w)'+_BODHI+SEP+_SATTVA+SEP+r'(?:du)(?!\w)',re.I),'бодьсадд'),
 (re.compile(r'(?<!\w)'+_BODHI+SEP+_SATTVA+r'(?!\w)',re.I),'бодьсад'),
 (re.compile(r'(?<!\w)'+_BODHI+SEP+r'du(?!\w)',re.I),'бодьд'),
 (re.compile(r'(?<!\w)'+_BODHI+r'(?!\w)',re.I),'бодь'),
 (re.compile(r'(?<!\w)(?:mañẑušri|manẑušri|manǰušri|manzushri|maṃzu'+SEP+r'širi|maṁzu'+SEP+r'širi)'+SEP+r'yin(?!\w)',re.I),'Манзушрин'),
 (re.compile(r'(?<!\w)(?:mañẑušri|manẑušri|manǰušri|manzushri|maṃzu'+SEP+r'širi|maṁzu'+SEP+r'širi)(?!\w)',re.I),'Манзушри'),
 (re.compile(r'(?<!\w)(?:očirbāni|očirbani|očirvani)(?!\w)',re.I),'Очрвань'),
 (re.compile(r'(?<!\w)(?:caγān|cāγān)'+SEP+r'maxala(?:i)?(?!\w)',re.I),'цаһан махла'),
 (re.compile(r'(?<!\w)(?:arỹ|ārya|arya)'+SEP+r'(?:balo|bala|bal)(?!\w)',re.I),'Арьябал'),
 (re.compile(r'(?<!\w)šang'+SEP+r'ʰá'+SEP+r'lá'+SEP+r'yin(?!\w)',re.I),'Шаңхалан'),
 (re.compile(r'(?<!\w)šang'+SEP+r'ʰá'+SEP+r'lá(?!\w)',re.I),'Шаңхала'),
 (re.compile(r'(?<!\w)(?:burxan|burhan)'+SEP+r'baqši(?!\w)',re.I),'бурхн багш'),
 (re.compile(r'(?<!\w)(?:dara|dāre|dare)'+SEP+r'ekeyin(?!\w)',re.I),'Дара-экин'),
 (re.compile(r'(?<!\w)(?:dara|dāre|dare)'+SEP+r'(?:eke|ek)(?!\w)',re.I),'Дара-эк'),
 (re.compile(r'(?<!\w)maṇi(?!\w)',re.I),'маань'),
]
_MANTRAS = {
 'oṃ má ṇi pad me ʰ:üṁ':'ом мани падме хум',
 # Современное распространённое название мантры; рукописный вариант отличается.
 'oṃ dara düd dara dürü sṽ ʰá:':'ом таре туттаре туре сууха',
 'oṃ a ʰ:uṃ':'ом а хум',
 'oṃ vaẑra pā ṇi ʰ:uṃ pad':'ом ваҗра пани хум пад',
}

def _normalized(text):
 chars=[];starts=[];ends=[];i=0
 while i<len(text):
  j=i+1
  while j<len(text) and unicodedata.combining(text[j]):j+=1
  for ch in unicodedata.normalize('NFC',text[i:j]):chars.append(ch);starts.append(i);ends.append(j)
  i=j
 return ''.join(chars),starts,ends

def find_buddhist_cyrillic(text):
 """Исходные границы + кириллица; совпадения только по целым формам."""
 matches=[]
 for start,end,latin,_ in find_mantras(text):
  if re.search('[a-zA-Z]',text[start:end]):
   # Рукописная форма dara düd... не совпадает с современным tare tuttare...
   result=_MANTRAS[latin]
   if latin=='oṃ dara düd dara dürü sṽ ʰá:' and re.search(r'dara|düd|sṽ',unicodedata.normalize('NFC',text[start:end]),re.I):
    result='ом дара дүд дара дүрү сууха'
   matches.append((start,end,result))
 normalized,starts,ends=_normalized(text)
 for pat,out in _TERMS:
  for m in pat.finditer(normalized):matches.append((starts[m.start()],ends[m.end()-1],out))
 matches.sort(key=lambda x:(x[0],-(x[1]-x[0])))
 result=[];end=0
 for row in matches:
  if row[0]>=end:result.append(row);end=row[1]
 return result
