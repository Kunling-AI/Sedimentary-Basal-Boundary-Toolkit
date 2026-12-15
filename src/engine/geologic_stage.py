"""Translate complete Chinese restoration labels and preserve their qualifiers."""
import re
import unicodedata


PERIODS = {
    '前寒武纪': 'Precambrian', '寒武纪': 'Cambrian', '奥陶纪': 'Ordovician',
    '志留纪': 'Silurian', '泥盆纪': 'Devonian', '石炭纪': 'Carboniferous',
    '二叠纪': 'Permian', '三叠纪': 'Triassic', '侏罗纪': 'Jurassic',
    '白垩纪': 'Cretaceous', '古近纪': 'Paleogene', '新近纪': 'Neogene',
    '第四纪': 'Quaternary', '古新世': 'Paleocene', '始新世': 'Eocene',
    '渐新世': 'Oligocene', '中新世': 'Miocene', '上新世': 'Pliocene',
    '更新世': 'Pleistocene', '全新世': 'Holocene', '古生代': 'Paleozoic',
    '中生代': 'Mesozoic', '新生代': 'Cenozoic',
}
PERIODS.update({name[:-1] + '世': value for name, value in list(PERIODS.items())
                if name.endswith('纪') and name not in ('前寒武纪', '第四纪')})
FORMATIONS = dict(三潭='Santan', 柳浪='Liulang', 玉泉='Yuquan', 龙井='Longjing',
                  花港='Huagang', 平湖='Pinghu', 梅山='Meishan', 三亚='Sanya',
                  陵水='Lingshui', 崖城='Yacheng', 韩江='Hanjiang', 珠江='Zhujiang',
                  珠海='Zhuhai', 恩平='Enping', 文昌='Wenchang', 粤海='Yuehai', 万山='Wanshan')
QUALIFIERS = dict(早='Early', 中='Middle', 晚='Late', 下='Lower', 上='Upper')


def period(text):
    for name, english in PERIODS.items():
        match = re.fullmatch('([早中晚上下]?)' + name + '([早中晚]?)(?:期)?', text)
        if match:
            base = ' '.join(word for word in (QUALIFIERS.get(match[1]), english) if word)
            return QUALIFIERS[match[2]] + ' part of the ' + base if match[2] else base
    return None


def stratigraphic_unit(text):
    if text in ('第四系', '第四纪'):
        return 'Quaternary strata'
    if text.endswith('组') and text[:-1] in FORMATIONS:
        return 'the ' + FORMATIONS[text[:-1]] + ' Formation'
    if text.endswith('统') and text[:-1] + '世' in PERIODS:
        return PERIODS[text[:-1] + '世'] + ' strata'
    return None


def translate_stage(value):
    text = re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(value or ''))).strip('。')
    if not re.search(r'[\u3400-\u9fff]', text):
        return None
    text = re.sub(r'^\(?[a-zA-Z]\)[.、]?', '', text)
    if text in ('现今', '现今图', '现代'):
        return 'Present'
    event = re.fullmatch(r'(.+?)沉积(前|后|期|时期)', text)
    if event:
        units = [stratigraphic_unit(part) for part in re.split(r'[+、和及]', event[1])]
        if all(units):
            prefix = {'前': 'Before', '后': 'After', '期': 'During', '时期': 'During'}[event[2]]
            return prefix + ' deposition of ' + ' and '.join(units)
    # OCR sometimes reads the range dash as the Chinese numeral one.
    text = re.sub(r'(?<=[世纪代])一(?=[早中晚上下第古新始渐更全白侏三二])', '-', text)
    suffix = re.search(r'(末期|末|之前|之后)$', text)
    context = ''
    if suffix:
        context = {'末期': 'End of ', '末': 'End of ', '之前': 'Before ', '之后': 'After '}[suffix[0]]
        text = text[:suffix.start()]
    parts = re.split(r'([至到和及\-–—~～])', text)
    names = [period(part) for part in parts[::2]]
    if not all(names):
        return None
    result = names[0]
    for joiner, name in zip(parts[1::2], names[1:]):
        result += (' and ' if joiner in ('和', '及') else ' - ') + name
    return context + result
