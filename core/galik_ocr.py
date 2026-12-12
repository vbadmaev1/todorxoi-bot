"""Бережная обработка галиков в результате OCR."""
import re
from .translit_todo import normalize_ocr, todo_to_translit

GALIK = {'ᠺ':'ḱ','ᠻ':'ķ','ᢉ':'ǵ','ᢊ':'ṅ','ᢌ':'ṭ','ᢍ':'ţ','ᢎ':'ḍ','ᢏ':'ṇ',
         'ᢐ':'ť','ᢘ':'ṫ','ᢒ':'ṕ','ᢔ':'ṣ','ᢙ':'ž','ᢖ':'ź','ᢗ':'ʼ',
         'ᠾ':'ʰ','ᢧ':'ỹ','ᢦ':'ṽ','ᢁ':'ḥ','ᢀ':'ṃ'}
_RUN = re.compile(r'[\u180b-\u180f\u1820-\u18aa]+')
_ACCENT = {'a':'á','e':'é','i':'í','o':'ó','u':'ú','ö':'ö́','ü':'ǘ'}

def has_galik(word):
 return any(c in GALIK for c in word)

def normalize_galik_ocr(text):
 """Обычные правила правки не применяются к словам с галиками."""
 saved=[]
 def hide(m):
  word=m.group()
  if not has_galik(word):return word
  i=len(saved);saved.append(word);return '\ue000'+str(i)+'\ue001'
 result=normalize_ocr(_RUN.sub(hide,text))
 return re.sub('\ue000(\\d+)\ue001',lambda m:saved[int(m.group(1))],result)

def _read_word(word, interpret_fvs):
 if not has_galik(word) and not (interpret_fvs and '᠋' in word):return todo_to_translit(word)
 # The user's Unicode convention puts anusvara before the word, but the
 # reading places it at the end. Preserve its count, including old suffixes.
 marks=word.count('ᢀ');word=word.replace('ᢀ','');out=[];chunk=[]
 def flush():
  if chunk:out.append(todo_to_translit(''.join(chunk)));chunk.clear()
 i=0
 while i<len(word):
  c=word[i]
  if c in GALIK:
   flush();out.append(GALIK[c])
   if c=='ᠾ' and i+1<len(word) and word[i+1]=='ᡃ':out.append(':');i+=1
  elif c=='᠋' and interpret_fvs:
   flush()
   if out and out[-1] and out[-1][-1] in _ACCENT:out[-1]=out[-1][:-1]+_ACCENT[out[-1][-1]]
   else:out.append("'")
  else:chunk.append(c)
  i+=1
 flush();value=''.join(out)
 if marks:
  nasal='ṁ' if value.startswith('ʰ:') and value.endswith('ü') else 'ṃ'
  value+=nasal*marks
 return value

def galik_to_translit(text):
 if not has_galik(text):return todo_to_translit(text)
 # FVS1 is also used by ordinary Todo; interpret it as an accent only in a
 # line that contains an actual galik, otherwise keep existing behaviour.
 parts=[]
 for line in text.split('\n'):
  context=has_galik(line)
  parts.append(_RUN.sub(lambda m:_read_word(m.group(),context),line))
 return '\n'.join(parts)
