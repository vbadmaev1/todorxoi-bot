"""Точные формы мантр: распознавание текста и запись тодо для бота."""
import re
import unicodedata

SEP = r'[^\S\r\n\v\f]*[-‑–]?[^\S\r\n\v\f]*'
OM = r'(?:ом|оṃ|oṃ|om|о|ум)'
HUM = r'(?:хумм?|хунг|һум|һунг|хумг|hum|hung|huṃ|hūṃ|ʰ:uṃ|ʰ:üṁ)'
END = r'(?:сваха|сваһа|соо?ха|соо?һа|сууха|сууха|svāhā|svaha|soha|sṽ'+SEP+r'ʰá:)'
def form(*parts):
    return re.compile(r'(?<![\w])' + SEP.join(parts) + r'(?![\w])', re.I)

MANI_LAT = 'oṃ má ṇi pad me ʰ:üṁ'
TARA_LAT = 'oṃ dara düd dara dürü sṽ ʰá:'
AH_LAT = 'oṃ a ʰ:uṃ'
VAJRA_LAT = 'oṃ vaẑra pā ṇi ʰ:uṃ pad'
FORMS = [
 (form(OM,r'(?:ма'+SEP+r'ни|маани|ma'+SEP+r'ni|maṇi|má'+SEP+r'ṇi)',r'(?:пад'+SEP+r'м[еэа]|бад'+SEP+r'м[еэа]|pad'+SEP+r'me|pād'+SEP+r'me)',HUM),MANI_LAT,'ᢀᡆ ᡏᠠ᠋ ᢏᡅ ᡌᠠᡑ ᡏᡄ ᢀᠾᡃᡉ'),
 (form(OM,r'(?:таре|tare|tāre|даре|дәри|дара|dara)',r'(?:тут'+SEP+r'таре|тутаре|ту'+SEP+r'таре|tut'+SEP+r'tare|tuttāre|tutare|дүд'+SEP+r'дара|дуд'+SEP+r'дара|düd'+SEP+r'dara)',r'(?:(?:туре|ture|дүрү|дуру|dürü)'+SEP+r')?'+END),TARA_LAT,'ᢀᡆ ᡑᠠᠷᠠ ᡑᡉᡑ ᡑᠠᠷᠠ ᡑᡉᠷᡉ ᠰᢦ ᠾᠠ᠋ᡃ'),
 (form(OM,r'(?:ваджра|ваҗра|ваҗир|ваҗр|ваджр|vajra|vaẑra)',r'(?:па'+SEP+r'ни|пани|pā'+SEP+r'ṇi|pani|paṇi)',HUM,r'(?:пад|пхат|фат|phat|phaṭ|pad)'),VAJRA_LAT,'ᢀᡆ ᡖᠠᡜᠷᠠ ᡌᠠᡃ ᢏᡅ ᢀᠾᡃᡇ ᡌᠠᡑ'),
 (form(OM,r'(?:а|ах|a|ah)',HUM),AH_LAT,'ᢀᡆ ᠠ ᢀᠾᡃᡇ'),
]

def find_mantras(text):
    # NFC для поиска с сохранением индексов исходного текста.
    normalized=[]; starts=[]; ends=[]; i=0
    while i < len(text):
        j=i+1
        while j<len(text) and unicodedata.combining(text[j]): j+=1
        for c in unicodedata.normalize('NFC',text[i:j]):
            normalized.append(c); starts.append(i); ends.append(j)
        i=j
    matches=[]
    for pat,latin,todo in FORMS:
        for m in pat.finditer(''.join(normalized)):
            matches.append((starts[m.start()],ends[m.end()-1],latin,todo))
    matches.sort(key=lambda x:(x[0],-(x[1]-x[0])))
    out=[]; end=0
    for item in matches:
        if item[0]>=end: out.append(item); end=item[1]
    return out

def convert_translit(text, ordinary):
    matches=find_mantras(text)
    if not matches: return ordinary(text)
    out=[]; end=0
    for start,stop,_,todo in matches:
        out.extend((ordinary(text[end:start]),todo)); end=stop
    out.append(ordinary(text[end:])); return ''.join(out)
