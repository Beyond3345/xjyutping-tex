#!/usr/bin/env python3
"""Generate the xjyutping data files from the upstream sources.

    python3 tools/build-data.py [--sources DIR] [--py-data DIR]

Run it from anywhere; paths are resolved from this file.  The sources are
third-party data kept outside the repository, by default in the folder
jyutData next to this repository (tools/fetch-sources.sh fetches them):

  jyutping-table-master/list.tsv               LSHK Jyutping table, CC BY 4.0
  rime-cantonese/jyut6ping3.chars.dict.yaml    rime-cantonese, CC BY 4.0
  rime-cantonese/jyut6ping3.words.dict.yaml    rime-cantonese, CC BY 4.0
  rime-cantonese/essay-cantonese.txt           rime-cantonese, CC BY 4.0
  opencc/HKVariants.txt, opencc/TWVariants.txt OpenCC, Apache-2.0
  opencc/STCharacters.txt, STPhrases.txt,      OpenCC, Apache-2.0 (for
      TSCharacters.txt, TSPhrases.txt          simplified input)
  jyut-dict/src/dictionaries/cedict/data/
      CC-CANTO.txt   CC-Canto (Pleco Inc.), CC BY-SA 3.0
      READINGS.txt   Cantonese readings of CC-CEDICT words (Pleco), CC BY-SA 3.0
  cantonese-books-data/<book>/*資料.json        粵音資料集叢 book data (jyut.net,
                                               by 石見田), no licence stated
  ToJyutping-main/src/ToJyutping/trie.txt      ToJyutping (CanCLID), BSD-2-Clause
  words-hk/wordslist.json                      words.hk (粵典) word list, public
                                               domain

and, in this repository, tools/wenetspeech-yue-counts.tsv: how often each
word and character is used in the transcripts of WenetSpeech-Yue (ASLP-lab,
CC BY-NC 4.0), counted by eval/wenet_counts.py of the jyutData folder.

rime-cantonese is authoritative.  words.hk, CC-Canto, the CC-CEDICT readings
and ToJyutping only add words that are not in its list and that the list would
read otherwise; ToJyutping also chooses between the readings rime itself gives
a word (see load_tojyutping).  The books only add characters that LSHK and
rime lack (see BOOKS).

Outputs:
  xjyutping-chars.def   (this repository) default reading of every
                        character, polyphone flags, variant -> canonical
                        character map, run-final readings
  xjyutping-words.def   (this repository) word readings, max word length
                        per final character
  xjyutping-simp.def    (this repository) what Kangxi radicals and
                        compatibility ideographs stand for (read in every
                        script mode), and the data for simplified input:
                        which traditional character a simplified one is read
                        as, the traditional-only characters, and the aliases
                        and rules of simplified mode (see "Simplified input"
                        below; the format and the lookup are described in
                        plans/simplified-data-format.md of the workspace)
  tools/simplified-clashes.tsv  (this repository) for review: the simplified
                        spellings shared by words with different readings
  --py-data DIR         the same tables as UTF-8 TSV for the Python package
                        xjyutping-py (default: ../xjyutping-py/src/xjyutping/
                        data next to this repository, if it exists):
      chars.tsv     char, default, other readings (space separated), 1 if
                    polyphone else 0
      finals.tsv    char, reading at the end of a run
      next.tsv      char and the one or two after it, its reading before them
      prev.tsv      the one or two characters before a char and the char, its
                    reading after them
      variants.tsv  variant, canonical character
      words.tsv     word (and canonical-spelling alias), readings
      simp.tsv      simplified character, the character it is read as,
                    class (a: in every script mode, s: in simplified mode)
      trad.tsv      traditional-only characters
      simp_words.tsv  alias of simplified mode, readings, cost
      simp_prev.tsv, simp_next.tsv  rules of simplified mode
"""
import collections
import json
import math
import pathlib
import re
import sys
import unicodedata

REPO = pathlib.Path(__file__).resolve().parent.parent     # xjyutping-tex
ROOT = REPO.parent / 'jyutData'                            # the sources
PY_DATA = REPO.parent / 'xjyutping-py' / 'src' / 'xjyutping' / 'data'
SYL = re.compile(r'^[a-z]+[1-6]$')
VERSION = '2026/12/26 v2.1.0'

# Standalone default readings.  The first block settles characters that
# rime-cantonese leaves undecided (every reading has the same weight); the
# second overrides literary or rare defaults whose standalone use in Hong Kong
# text is clearly something else.  Words and phrases come from the word
# list; these only apply to a character standing alone.
CURATED_DEFAULTS = {
    '會': 'wui5',   # 我會去 (will/can); 開會, 社會 ... come from the word list
    '生': 'saang1', # 生仔, 生嘅; 生活/學生 come from the word list
    '行': 'haang4', # 行去 (walk); 銀行/行為 come from the word list
    '料': 'liu2',   # 有料, 材料 via words
    '咪': 'mai6',   # 咪係囉
    '率': 'leot2',
    '刊': 'hon2',
    '撈': 'lou1',
    '彙': 'wui6',
    '嗎': 'maa3',
    '嘎': 'gaa4',
    '量': 'loeng6', # 廢物量, 交易量; the verb 量 comes from words

    '返': 'faan1',  # 得返, 返中環; literary 往返/返回 are words
    '呀': 'aa3',    # the ordinary particle (LSHK has no aa4)
    '驚': 'geng1',  # 好驚, 唔使驚; 驚喜/震驚 are words
    '吓': 'haa5',   # aspect marker 睇吓, 試吓
    '爭': 'zaang1', # 爭我一百蚊; 爭取/競爭 are words
    '划': 'waa4',   # 划算, 划船 (劃 carries waak6)
    '幢': 'zong6',  # classifier; LSHK has no dung6
    '呢': 'ne1',    # the particle; the demonstrative 呢張床 comes from CURATED_NEXT
    # 1.4.0, after ToJyutping and the Hong Kong Cantonese Corpus: the
    # particles 囖, 嚹 and 㗎 as LSHK lists them first, 嘞 as laak3, and 揾,
    # which Hong Kong writing uses for 搵 (look for; OpenCC already folds it
    # into 搵 for word lookup)
    '囖': 'lo1', '嚹': 'laa3', '㗎': 'gaa3', '嘞': 'laak3', '揾': 'wan2',
    # 1.5.0, after HKCanCor, CantoMap and the judged Wikipedia sample: 重
    # alone is the adverb 'still, also' (重有, 重未, 重會 ...; the corpus has
    # zung6 248 times, cung5 8); 嘩 alone is the interjection; 嘍 alone the
    # particle; 嗯 the backchannel, which both corpora hear as m6
    '重': 'zung6', '嘩': 'waa3', '嘍': 'lo3', '嗯': 'm6',
    # 1.5.0, after the judged round on SpiCE and WenetSpeech-Yue: the
    # particles 咧 (le1) and 咯 (lo3) as present-day Hong Kong writing uses
    # them; the colloquial nouns 聲 'sound', 名 'name' and 命 'life', 着
    # 'wear' and the delimitative 下 (睇下, 商量下), which HKCanCor has alone
    # 80 times to 5; 哩 alone is the particle (and the demonstrative before a
    # classifier, see CURATED_NEXT); 晁 is the surname
    '咧': 'le1', '咯': 'lo3', '聲': 'seng1', '名': 'meng2', '命': 'meng6',
    '着': 'zoek3', '下': 'haa5', '哩': 'ne1', '晁': 'ciu4',
    '粒': 'nap1',   # lap1 is the n- said as l-
    '儲': 'cou5',   # 儲錢, 儲埋 'save up' (HKCanCor 22 of 22); 儲存/儲備 are words
    # after the second judged round (fresh text of SpiCE, WSYue, MagicHub
    # and WenetSpeech-Yue): the backchannel 哦 (CantoMap hears o6 most
    # often; HKCanCor writes o5, o4 is the rarest), 斷 'break', 畫 'draw'
    # (the noun 一幅畫 comes from words), 相 'photo', 訂 'book', the
    # filler 欸, and 擗, 扱, 拂, 魏 and 繩 as they are said
    '哦': 'o6', '斷': 'tyun5', '畫': 'waak6', '相': 'soeng2', '訂': 'deng6',
    '欸': 'e6', '擗': 'pek6', '扱': 'kap1', '拂': 'fat1', '魏': 'ngai6',
    '繩': 'sing2', '醒': 'seng2', '呣': 'm6',
    '卡': 'kaat1',  # 'card' alone (寫卡); 卡通, 卡路里 are words
    # after the corrections a teacher sent from xjyutping-Tool (2026-11): 袋
    # alone is the noun 'bag, pocket' (個袋, 衫袋, 冇帶袋; HKCanCor has doi2
    # 27 times to doi6 4); the verb (袋住, 袋錢) and the measure word (一袋米)
    # come from words
    '袋': 'doi2',
    # shapes whose own dictionary reading is another word's: 祇 is written for
    # 只 'only' (祇有, 祇要), 硏 for 研 and 㨂 for 揀; and 冚 'to cover', whose
    # other reading comes from words (冚唪唥)
    '雀': 'zoek2',  # 'bird' alone (隻雀, 養雀); 麻雀 and 孔雀 are words
    '祇': 'zi2', '硏': 'jin4', '㨂': 'gaan2', '冚': 'kam2',
    # 2026-12, after the example sentences of words.hk and the labelled speech:
    # nouns with their changed tone and verbs as they are said alone
    '位': 'wai2', '房': 'fong2', '片': 'pin2',
    '匿': 'nei1', '搓': 'caai1', '漚': 'au3', '黏': 'nim4', '跣': 'sin3',
    '腍': 'nam4', '剩': 'zing6', '著': 'zoek3',
    '埲': 'bung6', '壅': 'ung1', '棘': 'kik1', '錐': 'jeoi1', '柒': 'cat6',
    '晾': 'long3', '笏': 'wat1', '蓆': 'zek6',
}

# The reading of a character standing alone before the character(s) given:
# the demonstrative 呢 (ni1) before a classifier or a number, except where
# the particle 呢 (ne1) is followed by a word that starts with one (呢一定,
# 呢點解).  Longer patterns win.  These never change how a run is split.
DEMONSTRATIVE_BEFORE = ('個啲度處邊便陣排次種類樣件份位間條隻只片方盞道張本部架首篇段句班'
                        '群羣批堆對雙套款場屆期年晚日餐杯碗碟盒包樽罐粒顆枝支把塊'
                        '單封座棟幢層區副門項點課科頁輛棵匹趟番頂下刻頭一兩三四五六七'
                        '八九十百千幾')
PARTICLE_BEFORE = ['一定', '一齊', '一直', '一係', '一路', '一早', '一般', '一向',
                   '一樣', '一起', '點解', '點樣', '點知', '本來', '本身', '下次',
                   '下晝', '下個', '下一', '對你', '對我', '對佢', '對於', '包括',
                   '頭先', '日日', '邊個', '只係', '只要', '只有', '只不過',
                   '方便', '片刻',
                   # 頂 'hold out, push against' and 頂多, 頂籠 'at most', 頂級, not the
                   # classifier of 呢頂帽 (WenetSpeech-Yue: 佢呢頂唔順, 呢頂多)
                   *('頂' + c for c in '唔住得咗佢你到多籠級尖硬層禮心')]
# 下 alone is haa5 (see CURATED_DEFAULTS) but 'next, lower' before these;
# 咁 is gam3 'so' before an adjective, but gam2 'like this, then' at the
# end of a run (see CURATED_FINALS), before a particle or a filler, and
# before a pronoun or a word that starts a clause (咁我哋去啦, 係咁㗎,
# 咁但係, 咁所以, 咁即係).
LOWER_BEFORE = '一半'
# AA地 'somewhat A' (熱熱地 jit6 jit2 dei2) is added for these adjectives; the
# rule in main() also applies to every AA地 the sources give. Left out: those
# read as written adverbs (大大地, 慢慢地, 遠遠地, 冷冷地).
AA_DEI = ('紅黑白黃綠藍灰肥瘦長短高矮闊窄厚薄重輕軟硬鬆實乾濕暖熱凍涼苦甜酸辣鹹淡'
          '香臭腥靚醜怪傻蠢戇癡懶攰痕痛癢悶驚嬲滑嫩韌稔脆熟油圓尖扁彎斜貴平')
# Colloquial adjective readings where the character's default is literary
AA_DEI_READING = {'重': 'cung5', '輕': 'heng1', '韌': 'ngan6', '平': 'peng4'}
MANNER_BEFORE = '㗎囉啦喎嘅呀啊咩喇嘛呢咧咋啫噃誒欸嗯嚟我你佢又都點咪但所其如而即跟另首'
# 女 alone is 'female' (neoi5) before a noun (女同事, 女歌星) but 'daughter'
# (neoi2) before a particle, a verb, a pronoun or a number (我個女啊, 個女
# 會, 佢個女三歲) and at the end of a run (see CURATED_FINALS).
DAUGHTER_BEFORE = '啊呀喎㗎囉啦喇咩呢吖嚟來都會係就又有喺讀做去我你佢三四五六七八九十兩幾'
# 哩 is also written for the demonstrative (哩個, 哩度, as in HKCanCor);
# alone it stays lei5 'mile'.
# Other characters, found on the tuning half of HKCanCor and checked
# against Hong Kong usage: 零 'odd' after an amount (三千零蚊, 個零鐘),
# the delimitative 下 before 噉 (修下噉), 正 'great' (正啊), and 來 in the
# colloquial 係 X 來嘅 construction, as older writing spells 嚟.
CURATED_NEXT = {**{d + c: 'ni1' for d in '呢哩' for c in DEMONSTRATIVE_BEFORE},
                # at most two characters after 呢: the readers look no further
                **{'呢' + w[:2]: 'ne1' for w in PARTICLE_BEFORE},
                '上晒': 'soeng5', '零蚊': 'leng4', '零鐘': 'leng4', '零月': 'leng4', '下噉': 'haa5', '正啊': 'zeng3',
                '來嘅': 'lai4', '來㗎': 'lai4', '畫一': 'waak6', '畫個': 'waak6',
                '咁不如': 'gam2', '請嘅': 'ceng2', '請嚟': 'ceng2', '請飲': 'ceng2',
                '請食': 'ceng2', '請我': 'ceng2', '請佢': 'ceng2', '請人': 'ceng2',
                '為佢': 'wai6', '為你': 'wai6', '為我': 'wai6', '上得': 'soeng5',
                # the classifier 頂 of sedan chairs and hats, as in 頂帽
                **{'頂' + c: 'deng2' for c in '轎草竹綠烏皇紫'},
                '朝下': 'ciu4', '朝上': 'ciu4', '朝向': 'ciu4', '朝住': 'ciu4',
                **{'平' + c: 'peng4' for c in '囉啦喎㗎呀啊咗少'},
                '當佢係': 'dong3', '當我係': 'dong3', '當你係': 'dong3',
                **{'成' + c: 'seng4' for c in '世句堆晚條棟隻架盒碟包'},
                **{'下' + c: 'haa6' for c in LOWER_BEFORE},
                **{'咁' + c: 'gam2' for c in MANNER_BEFORE},
                **{'女' + c: 'neoi2' for c in DAUGHTER_BEFORE}}

# 2026-12: more patterns, from the usual contexts of the characters misread in
# fresh transcripts (judged rounds r7 and r9 of the jyutData folder) and the
# tuning half of HKCanCor.  咁 is gam3 only before an adjective or a verb of
# degree (SO_BEFORE, which the rules by the character before give way to); it
# is gam2 'thus; then' before other verbs, pronouns and conjunctions.
SO_BEFORE = ('多大好耐遠高靚細快容辛難深緊長叻厲犀危精熱聰易急夜冷早近重低傻慘得平貴勁蠢笨煩忙悶肥瘦短少新舊老'
             '衰惡狠毒硬軟鹹甜酸苦辣香臭乾濕黑白紅複嚴特奇古怪神淒敢勇強弱可客有無心英交啱鍾中想驚怕憎嬲愛'
             '傷失感豪巴論粗幼闊窄密滿搞兒突偏沉熟痛攰激誇溫斯淡假真優完詳普簡遲頻繁嘈亂光暗濃稀恐興開年豈安震謹美險曳糟體純猥尷殘荒巧誠老順隨艱妖差陰裝筍忠明自響囂')
THUS_BEFORE = ('話問睇望喺同向亦就企笑坐跟叫行去對打聽走嗌喊飛仲先後今究等所以因豈又於除再只應三兩個第從進雖或之'
               '跑追攬鬧令原最搖每俾捉爬衝繫係幫經為諗講做到嚟過然當將跳舉一幾')
CURATED_NEXT.update({
    **{'咁' + c: 'gam3' for c in SO_BEFORE},
    **{'咁' + c: 'gam2' for c in THUS_BEFORE},
    **{'咁' + w: 'gam3' for w in ('一致', '聽話', '過分', '講究', '對唔', '清楚', '認真', '離譜', '離奇', '先進', '小心', '令人', '冇鬼', '冇用', '冇禮', '過癮', '成功', '曲折', '對路', '睇重')},
    **{'咁' + w: 'gam2' for w in ('安慰', '大家', '好多', '好啦', '有冇', '有啲', '有一', '有個', '唔係', '唔使', '唔該', '唔通',
                                 '唔知', '梗係', '真係', '真繫', '可以', '可能', '自己', '多謝', '開始', '無論', '中間')},
    # 只 is written for the classifier 隻 zek3 in text converted from
    # simplified characters; 只 'only' stays before the verbs of the second line
    **{'只' + c: 'zek3' for c in '腳熊兔狗龜碟船鞋鷹豬牙叉馬歌貓鬼戒蛋狐妖雞牛羊手耳大老女小白母'
                                 '艇鑊雀怪狼右左炮鴨殭靈銅黃黑眼獅漁巨烏蠔箭警杯葉鳥蛇魚虎象猴'},
    '只不過': 'zi2', '只可': 'zi2', **{'只' + c: 'zi2' for c in '見聽覺想剩需會知'},
    **{'呢只' + c: 'ne1' for c in '不可見聽覺想剩需會知'},
    # 吓 for 嚇 'frighten', and the particle 吓 before 到時 and 到底
    '吓到': 'haak3', '吓死': 'haak3', '吓親': 'haak3', '吓咗': 'haak3', '吓人': 'haak3', '吓一跳': 'haak3', '吓一吓': 'haak3', '吓一大': 'haak3',
    '吓到時': 'haa5', '吓到底': 'haa5',
    # 上 'get on, go up' is soeng5, but 'last' and the noun suffix soeng6
    **{'上' + c: 'soeng5' for c in '到過完了麥船殿飛機返翻'}, '上庸': 'soeng6', '上書房': 'soeng6', '上好': 'soeng6', '上到國': 'soeng6', '上城樓': 'soeng5', '上城頭': 'soeng5',
    **{'上' + c: 'soeng6' for c in '集一個世半年月週期次幾回'},
    # 下 'next; go down' (下集, 下山, 下雪) is haa6
    **{'下' + c: 'haa6' for c in '集山方官落雪雨旨聖令毒期週屆滑降潛'},
    **{'下個' + c: 'haa6' for c in '月禮星學世階路目年'}, '呢下面': 'ne1', '呢下邊': 'ne1',
    # 為 'for' is wai6, 'be, become' wai4
    **{'為' + c: 'wai6' for c in '咩呢自愛錢賺實家阿咗'}, '為大家': 'wai6', '為國爭': 'wai6', '為國效': 'wai6', '為國為': 'wai6', '為主公': 'wai6', '為老百': 'wai6',
    '當故': 'dong3', '當係': 'dong3', '當自己': 'dong3',
    **{'請' + c: 'ceng2' for c in '到返翻過個位條兩得唔晒'}, '請個安': 'cing2', '請各位': 'cing2', '請兩位': 'cing2',
    **{'成' + c: 'seng4' for c in '十百千兩三四五六七面頭家塊條隻只朝屋幾半點張棚艘座版隊場抽桶樽部間拃舊碌'},
    # 到 is dou3 'to, until' before a time, a place or a degree
    **{'到' + c: 'dou3' for c in '而今極最公嚟去落厭死透飛後尾咁入實粉眼頭成冇跌埋神'}, '到呢度': 'dou3', '到呢處': 'dou3', '到一半': 'dou3', '到第': 'dou3',
    '到嘢': 'dou2', '使咗': 'sai2', '使下': 'sai2', '使過': 'sai2', '使嘅': 'sai2', **{'使' + c: 'sai2' for c in '錢咩乜鬼唔三雙一'}, **{'使' + c: 'si2' for c in '人我你佢'}, '度橋': 'dok6', '種啲': 'zung3', '種瓜': 'zung3',
    '兩銀': 'loeng2', '下咗': 'haa6', '下戰': 'haa6', '成廿': 'seng4', '成過': 'seng4',
    '少英': 'siu3', '少天': 'siu3', '霖把': 'lam1', '散拖': 'saan2', '生於': 'sang1', '轉為': 'zyun2', '應咗': 'jing3', '應天': 'jing3', '分之': 'fan6',
    '醒來': 'sing2', '樣嘢': 'joeng6', '冚唪': 'ham6', '冚掃': 'ham6', '冚蘭': 'ham6', '冚橫': 'ham6', '冚冷': 'ham6', '為今': 'wai4', '為官': 'wai4', '位數': 'wai6', '成家立': 'sing4', **{'平' + c: 'peng4' for c in '嘅𡃉囖吖'}, '名場': 'ming4', '名震': 'ming4', '名揚': 'ming4', '來𡃉': 'lai4', '來𠺢': 'lai4',
    '少龍': 'siu3', '數一': 'sou2', '數埋': 'sou2', '數佢': 'sou2', '彈一': 'taan4', '淡嘅': 'taam5',
    **{'着' + c: 'zoek6' for c in '我你她他'},
})

# 2026-12: after the example sentences of words.hk
CURATED_NEXT.update({
    **{'上' + w: 'soeng5' for w in ('公司', '斜', '博士', '大佛', '月球', '互聯', '講台', '舞台', '台', '臺', '大陸', '電', '天台', '街')},
    '下野': 'haa6', '下個隻': 'haa6',
    **{'成' + w: 'seng4' for w in ('個月', '個鐘', '個人', '個公', '個地', '地', '八十', '九十', '二十', '二百', '八百', '九百', '粒', '副', '餐', '枱', '檯', '噉', '單', '身', '晚', '包', '萬', '個')},
    **{'成' + w: 'sing4' for w in ('兩部', '兩半', '兩份', '兩邊', '三部', '三份', '四份', '龍')},
    **{'咪' + c: 'mai5' for c in '攪郁嘈鬼理再阻'}, '咪以為': 'mai5', '咪春問': 'mai5', '咪走雞': 'mai5', '咪走開': 'mai5',
    **{'請' + c: 'ceng2' for c in '工專左'},
    **{'為' + w: 'wai6' for w in ('球隊', '觀眾', '新人', '戰爭', '市民', '客人', '左')},
    **{'無' + c: 'mou5' for c in '咩晒乜嘢'},
    **{'種' + c: 'zung3' for c in '菜花田樹草稻米'}, '種小麥': 'zung3',
    '掂唔到': 'dim3', '掂唔倒': 'dim3', **{'掂' + c: 'dim3' for c in '到過落住電隻親'},
    '重嘢': 'cung5', '重一重': 'cung5', '中六合': 'zung3', '中鉛': 'zung3', '中龍': 'zung3', '中佢': 'zung3',
    **{'當' + c: 'dong3' for c in '賣沙補'},
    **{'名' + c: 'ming4' for c in '菜畫酒句號詞著符'}, '揼邪': 'dap6', '揼下': 'dap6', '揼垃': 'dam2', '揼低': 'dam2', '揼晒': 'dam2',
    **{'魚' + c: 'jyu4' for c in '骨尾乾腮鰓鱗類塘缸雷湯池網'},
    '斷斤': 'dyun3', '斷件': 'dyun3', '斷磅': 'dyun3', '間板': 'gaan3', '撻咖': 'daat3',
    **{'位' + c: 'wai6' for c in '於列居'}, '片葉': 'pin3', '片區': 'pin3', '片頭': 'pin3', '房事': 'fong4', **{'片' + c: 'pin3' for c in '樹海森草空片深天'}, **{'房' + c: 'fong4' for c in '租價市東產陵地貸'},
    '太醫': 'taai3', '太師': 'taai3', '太宗': 'taai3', '太子': 'taai3', '疊埋': 'daap6', '疊住': 'daap6', '請不': 'cing2',
    '掉咗佢': 'deu6', **{'掉' + c: 'deu6' for c in '煙垃個啲'}, '抖下': 'tau2', '抖吓': 'tau2', '抖氣': 'tau2',
    **{'釘' + c: 'deng1' for c in '埋返住喺'}, '搓手': 'co1', '位移': 'wai6', **{'正' + c: 'zing3' for c in '想係在喺眼好'},
    '來𡁵': 'lai4', '來咗': 'lai4', '來緊': 'lai4', '來𠸏': 'lai4', '著書': 'zyu3', '著有': 'zyu3', '著名': 'zyu3',
    '使到': 'si2', '使得': 'si2', '使到盡': 'sai2', '咁晏': 'gam3', '咁珍': 'gam3', '咁政': 'gam3', '咁牛': 'gam3', '咁乖': 'gam3', '咁窮': 'gam3',
    '會唔會': 'wui5',
})

# The reading of a character standing alone after the character(s) given (the
# last character of the pattern is the one read; ^ is the start of the run).
# CURATED_NEXT comes first; longer patterns win; these come before
# CURATED_FINALS.
CURATED_PREV = {
    # the verb complement 到 is dou2 'manage to' after these verbs, and dou3
    # 'to, until' elsewhere (去到, 講到, 嚇到)
    **{c + '到': 'dou2' for c in '夢望撞學描絡覺買握略諗受碰看想響捉接穩幫現查觸測立搶贏決請用娶賺攞揾搵執借偷估影'},
    **{w + '到': 'dou2' for w in ('注意', '留意', '領會', '體會', '吸引', '聯繫', '考慮', '認識')}, '直接到': 'dou3',
    **{c + '上': 'soeng5' for c in '踏騎愛得擦裝吊坐躺穿戴貼闖湧趕鎖套蓋披踩撞翻要就想去未唔先再你我'}, '思想上': 'soeng6',
    **{c + '下': 'haa6' for c in '城腳當立中而收埋往山犯'},
    **{c + '為': 'wai6' for c in '會夠要肯嚟想得只'}, '願意為': 'wai6', '忠心為': 'wai6', '可以為': 'wai6',
    **{c + '當': 'dong3' for c in '唔冇就能你佢咪仲似人被'}, '可以當': 'dong3', '所以當': 'dong1',
    **{c + '請': 'ceng2' for c in '我想去嚟要唔再會佢'},
    **{c + '只': 'zek3' for c in '一二兩三四五六七八九十百千萬幾半零呢嗰哩邊每成整咗細多住到將翻返冇'},
    # the classifier of people and 'seat' (HKCanCor has wai2 19 times to 0)
    **{c + '位': 'wai2' for c in '一兩三四五六七八九十幾多每個有啲口夠'},
    **{'第' + c + '位': 'wai6' for c in '一二三四五六七八九十'},
    '一成': 'sing4', '加成': 'sing4', '硬冚': 'ham6', '同雀': 'zoek3', '百兩': 'loeng2', '十兩': 'loeng2',
    # an amount + 度 'about' is dou2
    **{w + '度': 'dou2' for w in ('鐘', '蚊', '耐', '錢', '十張', '廿張', '個字')},
    **{c + '行': 'hang4' for c in '之此龍出'}, '呢行': 'hong4', '嗰行': 'hong4', '哩行': 'hong4',
    **{c + '吓': 'haa2' for c in '呢啦㗎啊呀嘛喇囉嘅噃話^'}, '驚吓': 'haak3', '恐吓': 'haak3',
    **{c + '咁': 'gam2' for c in '^聲慢靜輕細停斷命興力住地事嘅啦啊咯哦嘛呢咧㗎喇囉吓噃嗯唉嗱喂啫吖然意心氣情真緊'},
    **{w + '然咁': 'gam3' for w in '居竟突雖既仍'}, '天氣咁': 'gam3', '脾氣咁': 'gam3',
    **{c + '名': 'ming4' for c in '一兩三四五六七八九十幾多數大'},
    **{c + '近': 'kan5' for c in '好咁越幾太'},
    **{c + '將': 'zoeng3' for c in '猛勇副兵鋒'}, '家女將': 'zoeng3', '位女將': 'zoeng3',
    **{c + '中': 'zung3' for c in '估打點射擊實吉'},
    **{c + '着': 'zoek6' for c in '帶看愛聊望笑留拿陪站説趁等畫叫擊遇靠走抱裝隨順開想坐接藏牽'},
    **{c + '面': 'min2' for c in '台枱檯'}, '俾個面': 'min2', '個樣': 'joeng2', '嘅樣': 'joeng2', '點樣樣': 'joeng2',
    **{c + '正': 'zeng3' for c in '最幾鬼'}, **{c + '碟': 'dip2' for c in '版隻只張'}, **{c + '賊': 'caak2' for c in '個啲班隻捉'},
    '^為': 'wai6', '歲度': 'dou2', '定女': 'neoi2', '而生': 'sang1', '賜下': 'haa6', '咗樣': 'joeng2', '會當': 'dong3',
    **{c + '到': 'dou2' for c in '考誘'}, **{c + '上': 'soeng5' for c in '擰掟駁寫'},
    '母女': 'neoi2', '嘅畫': 'waa2', '斤重': 'cung5', '個妹': 'mui2', '條片': 'pin2', '所處': 'cyu2', '個妹頭': 'mui1', '去數': 'sou2',
    **{c + '醒': 'sing2' for c in '最好幾'}, **{c + '假': 'gaa3' for c in '完緊咗'},
    '餅帶': 'daai2', '盒帶': 'daai2', '過分': 'fan6',
}

# 2026-12: after the example sentences of words.hk
CURATED_PREV.update({
    **{c + '到': 'dou2' for c in '拎惹掂慳識搓映'},
    **{c + '上': 'soeng5' for c in '釘刻送連衝黐扣'},
    **{w + '下': 'haa6' for w in ('帶領', '指導', '陪同', '見證', '領導', '監督', '影響', '情況', '保護', '環境', '條件', '推動', '鼓勵', '陽光', '壓力')}, '妄下': 'haa6',
    **{c + '成': 'seng4' for c in '得係'}, '建議請': 'ceng2', '以請': 'ceng2', '牧師請': 'ceng2', '以為請': 'cing2',
    '^你咪': 'mai5',
    '劈中': 'zung3', '唔中': 'zung3',  '理想中': 'zung1', '現實中': 'zung1', '事實中': 'zung1',
    **{c + '正': 'zeng3' for c in '咁先'}, '真係正': 'zeng3', '得重': 'cung5', '拎重': 'cung5',
    **{c + '試': 'si5' for c in '完緊備個終'}, '為名': 'ming4',
    '冇人應': 'jing3', '咁應': 'jing3', '又唔應': 'jing3', '一撻': 'daat3',
    **{c + '太': 'taai2' for c in '陳李張黃王羅林吳周劉楊鄭蔡梁許謝鄧'},
    **{c + '文': 'man2' for c in '篇寫份嘢刨屌膠貼'},
    **{c + '牌': 'paai2' for c in '情雀出塊打張隻洗抽'}, **{c + '個女': 'neoi2' for c in '你我佢^'},
    **{c + '房': 'fong4' for c in '二三長樓心雲交'}, **{c + '位': 'wai6' for c in '之配皇王帝即篡學登眾奪傳缺'}, '至位': 'wai6', '^位': 'wai6',
    **{c + '片': 'pin3' for c in '一兩二三四五幾呢嗰成大每屬雪那這片'}, '呢片': 'pin3',
    **{c + '碟': 'dip2' for c in '新錦璃光'},
    **{c + '疊': 'dip6' for c in '重折堆'}, **{c + '平': 'peng4' for c in '夠鬼得貪較咁好最幾更抵'}, '粒糖': 'tong2', '個犯': 'faan2', '個盒': 'hap2', '講故': 'gu2', '聽故': 'gu2',
    '好橋': 'kiu2', '咁橋': 'kiu2', '賣橋': 'kiu2', '我數': 'sou2', '條隊': 'deoi2', '排緊隊': 'deoi2', '香港隊': 'deoi2', '球隊': 'deoi2',
    '仲使': 'sai2', '錢使': 'sai2', '咗來': 'lai4', '快啲掉': 'deu6', '咁掉': 'deu6',
    **{c + '樓': 'lau2' for c in '賣買租供冇棟座層幢手啲起封睇二三四五六七八九十間落'},
    **{c + '賊': 'caak2' for c in '做捉'},
    **{'第' + c + '隊': 'deoi6' for c in '一二三四五六七八九十'},
    **{c + '彈': 'taan4' for c in '琴佢'}, '退會': 'wui2', '迷會': 'wui2', '喺會': 'wui2', '勝會': 'wui6',
    **{c + '剩': 'sing6' for c in '過只'},
})

# Short-vowel spellings of particles that some word lists use (la1 for 啦,
# ga3 for 㗎) are written with aa in Jyutping; 嘞 is laak3.  At the end of
# a word, 啊 and 㗎 take their usual tone rather than the rising one of a
# question (你做乜啊 aa3, as HKCanCor has 啊 aa3 2 011 times and CantoMap
# hears aa3 1 334 times against aa2 61).
PARTICLE_SPELLING = {'la1': 'laa1', 'la3': 'laa3', 'la4': 'laa4', 'a1': 'aa1',
                     'a3': 'aa3', 'ga3': 'gaa3', 'ga4': 'gaa4', 'ma3': 'maa3',
                     'za3': 'zaa3'}
FINAL_PARTICLE_TONE = {('啊', 'aa2'): 'aa3', ('㗎', 'gaa2'): 'gaa3',
                       ('呀', 'aa4'): 'aa3', ('嘛', 'maa5'): 'maa3'}
# 呢 le1 is the particle ne1 said with l-, 唔 ng5 or m1 inside a word is m4,
# and 啊 before 嘛 is aa1 (啊嘛, as 吖嘛).
PARTICLE_ANYWHERE = {('呢', 'le1'): 'ne1', ('粒', 'lap1'): 'nap1', ('呀', 'aa4'): 'aa3',
                     ('咯', 'lok3'): 'lo3', ('唔', 'ng5'): 'm4', ('唔', 'm1'): 'm4'}


def respell(word, syls):
    """syls with the particle spellings above made standard."""
    out = [PARTICLE_SPELLING.get(s, s) for s in syls]
    out = ['laak3' if c == '嘞' and s in ('laa3', 'laak3') else s for c, s in zip(word, out)]
    if len(out) == len(word):
        out = [PARTICLE_ANYWHERE.get((c, s), s) for c, s in zip(word, out)]
        if word.endswith('啊嘛') or word.endswith('呀嘛'):
            out[-2] = 'aa1'
        if out:
            out[-1] = FINAL_PARTICLE_TONE.get((word[-1], out[-1]), out[-1])
    return out

# A different reading when the character ends a run of Chinese characters
# (before punctuation, Latin text or the end).  Since 1.5.0 the particle
# 呢 is the default and needs none.
CURATED_FINALS = {
    '咁': 'gam2',    # 就係咁, 唔好咁
    '重': 'cung5',   # 唔算重: 'still' never ends a clause
    '請': 'ceng2',   # 有人請, 我請 'treat'; 'please' never ends a clause
    '女': 'neoi2',   # 我有一個三歲嘅女 'daughter'; 'female' comes before a noun
    '使': 'sai2',    # 未使, 夠佢使 'spend, use'; 'cause' needs an object
    '近': 'kan5',    # 好近, 離得近; 接近 and 附近 are words
    # 2026-12, after words.hk: nouns with their changed tone
    '碟': 'dip2', '籌': 'cau2',
    '隊': 'deoi2', '啝': 'wo4',
}

# Variant shapes missing from the OpenCC tables.
CURATED_VARIANTS = {
    '恒': '恆',
    # 俾 is how most people write 畀 'give' (1,737 to 184 in the fresh
    # transcripts), and the list spells its words with 畀 (俾面, 俾錢)
    '俾': '畀',
    # older printed shapes, with which words.hk and some fonts spell words
    **dict(('硏研', '眞真', '鷄雞', '敎教', '吿告', '奬獎', '錬鍊', '葯藥', '愼慎', '駡罵', '滙匯',
            '淸清', '靑青', '槪概', '旣既', '卽即', '擧舉', '歳歲', '緖緒', '嗮晒', '㨂揀')),
}

# Word readings to add or correct on top of rime-cantonese.  Several are
# guards: longer words that keep a new entry from capturing a phrase it
# should not (集中咗 for 中咗, 絕種咗 for 種咗 ...).
CURATED_WORDS = {
    # corrections of 2026-12-07 (feedback/evaluation-2026-12-07.md)
    '著西裝': 'zoek3 sai1 zong1', '樂而忘返': 'lok6 ji4 mong4 faan2',
    # rime errors
    '畀咗': 'bei2 zo2', '畀咗你': 'bei2 zo2 nei5', '畀咗佢': 'bei2 zo2 keoi5',
    '畀咗我': 'bei2 zo2 ngo5', '畀咗未': 'bei2 zo2 mei6',
    '畀咗錢': 'bei2 zo2 cin2', '畀咗錢未': 'bei2 zo2 cin2 mei6',
    '有朋自遠方來': 'jau5 pang4 zi6 jyun5 fong1 loi4',
    '相處': 'soeng1 cyu5', '共處': 'gung6 cyu5',
    '前人種樹': 'cin4 jan4 zung3 syu6',
    '少壯': 'siu3 zong3', '少壯不努力': 'siu3 zong3 bat1 nou5 lik6',
    '世上無難事': 'sai3 soeng6 mou4 naan4 si6',
    '屢見不鮮': 'leoi5 gin3 bat1 sin1',
    '外銷量': 'ngoi6 siu1 loeng6', '碳排放量': 'taan3 paai4 fong3 loeng6',
    '輸送量': 'syu1 sung3 loeng6',
    '會唔會': 'wui5 m4 wui5', '幾度': 'gei2 dou6', '揣度': 'cyun2 dok6',
    '間房': 'gaan1 fong2', '成日': 'seng4 jat6', '係呀': 'hai6 aa3',
    # literary words that must keep their reading after a default change
    '返回': 'faan2 wui4', '返鄉': 'faan2 hoeng1', '返航': 'faan2 hong4',
    '返程': 'faan2 cing4', '返還': 'faan2 waan4', '返國': 'faan2 gwok3',
    '積重難返': 'zik1 zung6 naan4 faan2',
    '驚聞': 'ging1 man4', '驚見': 'ging1 gin3', '驚爆': 'ging1 baau3',
    '驚現': 'ging1 jin6', '驚叫': 'ging1 giu3', '驚傳': 'ging1 cyun4',
    '驚變': 'ging1 bin3', '驚艷': 'ging1 jim6', '驚悉': 'ging1 sik1',
    '大吃一驚': 'daai6 hek3 jat1 ging1',
    '量體溫': 'loeng4 tai2 wan1', '量血壓': 'loeng4 hyut3 aat3',
    # missing words
    '好正': 'hou2 zeng3', '好精': 'hou2 zeng1', '把聲': 'baa2 seng1',
    '好平': 'hou2 peng4', '咁平': 'gam3 peng4', '最平': 'zeoi3 peng4',
    '平嘢': 'peng4 je5',
    '瞓唔到覺': 'fan3 m4 dou2 gaau3',
    '成個鐘': 'seng4 go3 zung1', '成身': 'seng4 san1', '成間': 'seng4 gaan1',
    '彈琴': 'taan4 kam4', '彈鋼琴': 'taan4 gong3 kam4',
    '彈結他': 'taan4 git3 taa1', '彈吉他': 'taan4 gat1 taa1',
    '彈古箏': 'taan4 gu2 zang1',
    '張相': 'zoeng1 soeng2', '相集': 'soeng2 zaap6',
    '着咗件': 'zoek3 zo2 gin6', '着衫': 'zoek3 saam1',
    '着多件褸': 'zoek3 do1 gin6 lau1', '着多件衫': 'zoek3 do1 gin6 saam1',
    '著住': 'zoek3 zyu6',
    '訂位': 'deng6 wai2', '訂枱': 'deng6 toi2', '冇位': 'mou5 wai2',
    '問下': 'man6 haa5', '問下個月': 'man6 haa6 go3 jyut6',
    '問下個禮拜': 'man6 haa6 go3 lai5 baai3',
    '今晚會': 'gam1 maan5 wui5', '聽晚會': 'ting1 maan5 wui5',
    '琴晚會': 'kam4 maan5 wui5',
    '行車線': 'hang4 ce1 sin3', '而行': 'ji4 hang4',
    '恒生': 'hang4 sang1', '不亦說乎': 'bat1 jik6 jyut6 fu4',
    '中咗': 'zung3 zo2', '集中咗': 'zaap6 zung1 zo2',
    '人話': 'jan4 waa6', '講人話': 'gong2 jan4 waa2',
    '唔講人話': 'm4 gong2 jan4 waa2',
    '發佈會': 'faat3 bou3 wui2', '發布會': 'faat3 bou3 wui2',
    '調高': 'tiu4 gou1', '強調高': 'koeng4 diu6 gou1',
    '數吓': 'sou2 haa5', '數完': 'sou2 jyun4',
    '應聘': 'jing3 ping3', '個名': 'go3 meng2', '頂帽': 'deng2 mou2',
    '上咗': 'soeng5 zo2', '乾隆': 'kin4 lung4', '朝住': 'ciu4 zyu6',
    '種咗': 'zung3 zo2', '絕種咗': 'zyut6 zung2 zo2', '畫咗': 'waak6 zo2',
    '屏住': 'bing2 zyu6', '屏息': 'bing2 sik1', '盛飯': 'sing4 faan6',
    '行長': 'hong4 zoeng2',
    '做邊行': 'zou6 bin1 hong4', '轉咗工': 'zyun3 zo2 gung1',
    '一唱一和': 'jat1 coeng3 jat1 wo6', '小心地滑': 'siu2 sam1 dei6 waat6',
    '成個人': 'seng4 go3 jan4', '成個人生': 'seng4 go3 jan4 sang1',
    '成件事': 'seng4 gin6 si6', '件事': 'gin6 si6', '成頭家': 'seng4 tau4 gaa1',
    '輕輕': 'hing1 hing1', '輕輕地': 'hing1 hing1 dei2', '輕輕哋': 'heng1 heng1 dei2',
    '為配合': 'wai6 pui3 hap6', '為確保': 'wai6 kok3 bou2', '為免': 'wai6 min5',
    # 平啲 'cheaper', with guards for X平 words followed by 啲
    '平啲': 'peng4 di1', '公平啲': 'gung1 ping4 di1', '不公平啲': 'bat1 gung1 ping4 di1',
    '持平啲': 'ci4 ping4 di1', '擺平啲': 'baai2 ping4 di1', '扁平啲': 'bin2 ping4 di1',
    '躺平啲': 'tong2 ping4 di1', '燙平啲': 'tong3 ping4 di1', '鏟平啲': 'caan2 ping4 di1',
    '填平啲': 'tin4 ping4 di1', '水平啲': 'seoi2 ping4 di1', '太平啲': 'taai3 ping4 di1',
    '和平啲': 'wo4 ping4 di1', '開平啲': 'hoi1 ping4 di1', '攤平啲': 'taan1 ping4 di1',
    '整平啲': 'zing2 ping4 di1', '壓平啲': 'aat3 ping4 di1',
    # 1.1.0: 慢慢行 is wrong in rime; the others lose a tie to the longer
    # final word (屋|企住, 都|會話, 生|詞表)
    '慢慢行': 'maan6 maan2 haang4', '屋企住': 'uk1 kei2 zyu6',
    '都會話': 'dou1 wui5 waa6', '生詞表': 'saang1 ci4 biu2',
    # 1.2.0: rime reads 合 gap3 here (its own 化合 is faa3 hap6), and 會否
    # wui2 (the modal is wui5); CC-Canto and the CC-CEDICT readings agree
    '化合物': 'faa3 hap6 mat6', '會否': 'wui5 fau2',
    # 1.4.0: 都會 is far more often 都 + the modal 會 (wui5) than 'metropolis'
    # (大都會, 國際大都會 and 都會大學 keep wui6; rime also gives wui6 to
    # 間中都會 and 係人都會), and rime reads 係呢 hai5.  The particle 呢 before
    # 就, 都 and 又 (佢呢就 ...) is never the demonstrative.
    '都會': 'dou1 wui5', '間中都會': 'gaan3 zung1 dou1 wui5',
    '係人都會': 'hai6 jan4 dou1 wui5', '國際都會': 'gwok3 zai3 dou1 wui6',
    '都會區': 'dou1 wui6 keoi1', '係呢': 'hai6 ne1',
    '呢就': 'ne1 zau6', '呢都': 'ne1 dou1', '呢又': 'ne1 jau6',
    # rime has le1 (the particle) in 呢趟 'this trip' and gam3 in 咁呢 and 咁又,
    # against CURATED_NEXT; HKCanCor, which writes gam2 as 噉, has 噉呢 145
    # times and 噉又 52 times, and never 咁呢 or 咁又
    '呢趟': 'ni1 tong3', '咁呢': 'gam2 ne1', '咁又': 'gam2 jau6',
    # 1.5.0: 重 'heavy' now that 重 alone is zung6; 上 in the tone names and
    # as the verb 'put on, serve'; 判斷 'judge' is dyun3 (dyun6 is 'break');
    # the MTR lines read 綫 sin3 (鐵綫 'wire' would take them otherwise)
    '好重': 'hou2 cung5', '太重': 'taai3 cung5', '咁重': 'gam3 cung5',
    '噉重': 'gam2 cung5', '幾重': 'gei2 cung5', '重咗': 'cung5 zo2',
    '重唔重': 'cung5 m4 cung5', '有幾重': 'jau5 gei2 cung5',
    '陰上': 'jam1 soeng5', '陽上': 'joeng4 soeng5', '陰上聲': 'jam1 soeng5 sing1',
    '陽上聲': 'joeng4 soeng5 sing1', '平上去入': 'ping4 soeng5 heoi3 jap6',
    '放上': 'fong3 soeng5', '上枱': 'soeng5 toi2',
    '判斷': 'pun3 dyun3', '判斷力': 'pun3 dyun3 lik6',
    '東鐵綫': 'dung1 tit3 sin3', '東鐵線': 'dung1 tit3 sin3',
    '傾下偈': 'king1 haa5 gai2', '傾吓偈': 'king1 haa5 gai2', '上斜': 'soeng5 ce3',
    # 1.5.0, after the judged round on SpiCE and WenetSpeech-Yue (each
    # agreed by the judges and checked against the dictionaries)
    '咁樣': 'gam2 joeng2', '咁就': 'gam2 zau6', '係咁': 'hai6 gam2',
    '會話': 'wui5 waa6', '英語會話': 'jing1 jyu5 wui6 waa2',
    '英文會話': 'jing1 man2 wui6 waa2', '會話班': 'wui6 waa2 baan1',
    '會話課': 'wui6 waa2 fo3', '純粹': 'seon4 seoi6', '吩咐': 'fan1 fu3',
    '衙門': 'ngaa4 mun4', '斷咗': 'tyun5 zo2', '斷晒': 'tyun5 saai3',
    '寧願': 'ning4 jyun2', '一味': 'jat1 mei6', '厲害': 'lai6 hoi6',
    '舅父': 'kau5 fu2', '舅母': 'kau5 mou5', '呵呵': 'ho1 ho1',
    '呵呵呵': 'ho1 ho1 ho1', '熊啤啤': 'hung4 be1 be1', '處置': 'cyu2 zi3',
    '大娘': 'daai6 noeng4', '姊妹': 'zi2 mui6', '表妹夫': 'biu2 mui6 fu1',
    '收聽': 'sau1 ting1', '打聽': 'daa2 ting3', '回朝': 'wui4 ciu4',
    '為咩': 'wai6 me1', '上上下下': 'soeng6 soeng6 haa6 haa6',
    '年年有魚': 'nin4 nin4 jau5 jyu4', '擰轉頭': 'ning6 zyun3 tau4',
    '得著': 'dak1 zoek6', '沉重': 'cam4 zung6', '重傷': 'zung6 soeng1',
    '更重': 'gang3 cung5', '最重': 'zeoi3 cung5', '比較重': 'bei2 gaau3 cung5',
    '唔輕': 'm4 heng1', '好輕': 'hou2 heng1', '太輕': 'taai3 heng1',
    '咁輕': 'gam3 heng1', '請咗': 'ceng2 zo2', '請緊': 'ceng2 gan2',
    '請埋': 'ceng2 maai4', '畫吓': 'waak6 haa5', '畫下': 'waak6 haa5',
    '畫緊': 'waak6 gan2', '亂畫': 'lyun6 waak6', '碗湯': 'wun2 tong1',
    '好冇': 'hou2 mou5', '大驚': 'daai6 ging1', '小將': 'siu2 zoeng3',
    '棗核': 'zou2 wat6', '上乘': 'soeng6 sing4', '敏捷': 'man5 zit6',
    '使到': 'si2 dou3', '當面': 'dong1 min6', '方位': 'fong1 wai6',
    '時分': 'si4 fan1', '醒咗': 'seng2 zo2', '調息': 'tiu4 sik1',
    '駱駝': 'lok3 to4', '嘻嘻': 'hei1 hei1', '撞邪': 'zong6 ce4',
    '我媽咪': 'ngo5 maa1 mi4', '噔噔聲': 'dang1 dang1 seng1',
    '著緊': 'zoek3 gan2', '著咗': 'zoek3 zo2', '著衫': 'zoek3 saam1',
    '著鞋': 'zoek3 haai4', '唔著': 'm4 zoek3',
    '一哩': 'jat1 lei5', '兩哩': 'loeng5 lei5', '十哩': 'sap6 lei5',
    '百哩': 'baak3 lei5', '千哩': 'cin1 lei5', '幾哩': 'gei2 lei5',
    '生成': 'sang1 sing4', '成個': 'seng4 go3', '成班': 'seng4 baan1',
    '公仔麪': 'gung1 zai2 min6', '公仔麵': 'gung1 zai2 min6',
    '鴦走': 'joeng1 zau2', '出面': 'ceot1 min6', '摩洛哥': 'mo1 lok6 go1',
    '狹窄': 'haap6 zaak3', '修訂': 'sau1 ding3', '教堂': 'gaau3 tong4',
    '魚珠': 'jyu4 zyu1', '趙佗': 'ziu6 to4', '海幢': 'hoi2 cong4',
    '海幢寺': 'hoi2 cong4 zi6', '扒類': 'paa2 leoi6', '會見到': 'wui5 gin3 dou3',
    '為求': 'wai6 kau4', '為方便': 'wai6 fong1 bin6', '為保護': 'wai6 bou2 wu6',
    '平機票': 'peng4 gei1 piu3', '平過': 'peng4 gwo3', '幾平': 'gei2 peng4',
    '麻雀': 'maa4 zoek2', '打麻雀': 'daa2 maa4 zoek2', '度來度去': 'dok6 loi4 dok6 heoi3',
    '呢位': 'ni1 wai2', '嗰位': 'go2 wai2',
    '上嚟講': 'soeng6 lai4 gong2', '上過': 'soeng5 gwo3', '上巴士': 'soeng5 baa1 si2',
    '重重覆覆': 'cung4 cung4 fuk1 fuk1', '生字': 'saang1 zi6', '人物': 'jan4 mat6',
    '處理': 'cyu5 lei5', '宿舍': 'suk1 se3', '孫悟空': 'syun1 ng6 hung1',
    '左右': 'zo2 jau6', '小弟弟': 'siu2 dai4 dai2', '實踐': 'sat6 cin5',
    '兩份': 'loeng5 fan6', '熱門': 'jit6 mun4', '叱吒': 'cik1 zaa3', '入城': 'jap6 sing4',
    '藉口': 'ze6 hau2', '長相': 'zoeng2 soeng3', '心地': 'sam1 dei6',
    '一聲': 'jat1 seng1', '講實話': 'gong2 sat6 waa6', '度住': 'dou6 zyu6',
    '行行下': 'haang4 haang4 haa5', '行俠': 'hang4 hap6', '名醫': 'ming4 ji1',
    '同名': 'tung4 ming4', '之名': 'zi1 ming4', '軍隊': 'gwan1 deoi2',
    '預測': 'jyu6 cak1', '莫測': 'mok6 cak1', '變化莫測': 'bin3 faa3 mok6 cak1',
    '上邊': 'soeng6 bin6', '下邊': 'haa6 bin6', '裏邊': 'leoi5 bin6', '入邊': 'jap6 bin6',
    '幅畫': 'fuk1 waa2', '張畫': 'zoeng1 waa2', '一幅畫': 'jat1 fuk1 waa2',
    '睇畫': 'tai2 waa2', '畫展': 'waa2 zin2', '乒乒乓乓': 'bing1 bing1 bam1 bam1',
    '生死': 'sang1 sei2', '十九': 'sap6 gau2', '私立': 'si1 lap6', '獨立': 'duk6 lap6',
    '使用': 'si2 jung6', '照樣': 'ziu3 joeng6', '聽説': 'ting1 syut3', '聽說': 'ting1 syut3',
    '斧頭': 'fu2 tau4', '滑頭': 'waat6 tau4', '陰平': 'jam1 ping4', '陽平': 'joeng4 ping4',
    '挨打': 'ngaai4 daa2', '挨餓': 'ngaai4 ngo6', '朝服': 'ciu4 fuk6', '面朝': 'min6 ciu4',
    '旅行先': 'leoi5 hang4 sin1', '重做': 'cung4 zou6', '重一啲': 'cung5 jat1 di1',
    '行上': 'haang4 soeng5', '走上': 'zau2 soeng5', '爬上': 'paa4 soeng5',
    '跳上': 'tiu3 soeng5', '飛上': 'fei1 soeng5', '搬上': 'bun1 soeng5',
    '擺上': 'baai2 soeng5', '啱著': 'ngaam1 zoek3',
    # after the last judged round
    '難為': 'naan4 wai4', '掌櫃': 'zoeng2 gwai6', '發辦': 'faat3 baan6',
    '上門': 'soeng5 mun4', '加重': 'gaa1 zung6', '小女': 'siu2 neoi5',
    '魔女': 'mo1 neoi5', '生產': 'saang1 caan2', '生病': 'saang1 beng6',
    '打平': 'daa2 ping4', '傢俱': 'gaa1 geoi6', '輕手輕腳': 'heng1 sau2 heng1 goek3',
    '鋪頭': 'pou3 tau2', '情況下': 'cing4 fong3 haa6', '環境下': 'waan4 ging2 haa6',
    '前提下': 'cin4 tai4 haa6', '影響下': 'jing2 hoeng2 haa6', '領導下': 'ling5 dou6 haa6',
    '幫助下': 'bong1 zo6 haa6', '支持下': 'zi1 ci4 haa6', '劍下': 'gim3 haa6',
    '塗上': 'tou4 soeng5', '寫上': 'se2 soeng5', '填上': 'tin4 soeng5',
    '掛上': 'gwaa3 soeng5', '導致到': 'dou6 zi3 dou3', '房舍': 'fong4 se3',
    '處理得': 'cyu5 lei5 dak1', '魚身': 'jyu4 san1',
    '競爭力': 'ging6 zang1 lik6', '紙角': 'zi2 gok3',
    '公眾號': 'gung1 zung3 hou6', '遊山玩水': 'jau4 saan1 waan4 seoi2',
    '啤啤': 'be1 be1', '貝勒': 'bui3 lak6', '瞓緊覺': 'fan3 gan2 gaau3',
    '唔重': 'm4 cung5', '定喇': 'ding6 laa3',
    '為國為民': 'wai6 gwok3 wai6 man4', '為國捐軀': 'wai6 gwok3 gyun1 keoi1',
    '為民請命': 'wai6 man4 cing2 ming6', '鄧小平': 'dang6 siu2 ping4',
    '習近平': 'zaap6 gan6 ping4', '林雪平': 'lam4 syut3 ping4',
    # 平 alone after a degree word is 'cheap' (好平啊, 越嚟越平), while 平靜
    # and 平時 still win the split on frequency
    **{d + '平': r + ' peng4' for d, r in (('好', 'hou2'), ('咁', 'gam3'), ('幾', 'gei2'),
        ('超', 'ciu1'), ('最', 'zeoi3'), ('又', 'jau6'), ('越', 'jyut6'), ('唔', 'm4'))},
    '越嚟越平': 'jyut6 lai4 jyut6 peng4', '越來越平': 'jyut6 loi4 jyut6 peng4',
    # after the corrections a teacher sent from xjyutping-Tool (2026-11): 購物袋
    # (excluded above for CC-Canto's 購 gau3), 河 'rice noodles' and the
    # 舖 spelling of rime's 涼茶鋪; the verb and the measure word 袋 now that
    # 袋 alone is the noun; guards for 女 'female' before a particle, now that
    # 女 alone there is 'daughter'
    '購物袋': 'kau3 mat6 doi2', '越南河': 'jyut6 naam4 ho2', '涼茶舖': 'loeng4 caa4 pou2',
    '袋住': 'doi6 zyu6', '袋埋': 'doi6 maai4', '袋晒': 'doi6 saai3', '袋咗': 'doi6 zo2',
    '袋錢': 'doi6 cin2', '袋起': 'doi6 hei2', '每袋': 'mui5 doi6', '成袋': 'seng4 doi6',
    **{n + '袋': r + ' doi6' for n, r in zip('一兩三四五六七八九十幾半', (
        'jat1', 'loeng5', 'saam1', 'sei3', 'ng5', 'luk6', 'cat1', 'baat3', 'gau2', 'sap6', 'gei2', 'bun3'))},
    '小龍女': 'siu2 lung4 neoi5', '一男一女': 'jat1 naam4 jat1 neoi5',
    '兩男一女': 'loeng5 naam4 jat1 neoi5', '一男兩女': 'jat1 naam4 loeng5 neoi5',
    '有男有女': 'jau5 naam4 jau5 neoi5', '男男女女': 'naam4 naam4 neoi5 neoi5',
    '男定女': 'naam4 ding6 neoi5', '男定係女': 'naam4 ding6 hai6 neoi5', '妖女': 'jiu1 neoi5',
    # 吃 is a variant of 喫, whose word 喫飯 rime reads with the colloquial
    # jaak3; spelt 吃飯 it is read hek3 (2026-11).  So are 吃屎 and 堂吃,
    # which only written Chinese spells so (喫蕉, 喫茄 and 喫𡲢 are Cantonese
    # however they are spelt, and keep jaak3); 口吃 'stutter' is gat1
    '吃飯': 'hek3 faan6', '吃屎': 'hek3 si2', '堂吃': 'tong4 hek3', '口吃': 'hau2 gat1',
    # after the judged round on simplified text (r6, 2026-11): rime reads 會戰
    # wui2 and 腌肉 jim1 (its 醃豬肉 and 醃製 are jip3), and 締 is dai3 in 締結
    # as in its 締約 and 締盟
    '會戰': 'wui6 zin3', '締結': 'dai3 git3', '腌肉': 'jip3 juk6',
    # 行 'shop, firm' is hong2 (words.hk, which has 米糧行 and 中資行, hence 糧行; rime has
    # 車行, 琴行, 藥行 ...).  Shops that WenetSpeech-Yue or the frequency list
    # of rime names, one by one: in 花行, 魚行, 書行, 水果行 and 當行 the
    # transcripts nearly always have 'walk' or 行業, 行為 (蔡金花行入, 執書行頭)
    **{w: r + ' hong2' for w, r in {
        '金行': 'gam1', '錶行': 'biu1', '手錶行': 'sau2 biu1', '鐘錶行': 'zung1 biu1', '米行': 'mai5',
        '糧行': 'loeng4', '米糧行': 'mai5 loeng4', '布行': 'bou3', '五金行': 'ng5 gam1',
        '地產行': 'dei6 caan2', '電器行': 'din6 hei3', '樂器行': 'ngok6 hei3',
        '唱片行': 'coeng3 pin2', '典當行': 'din2 dong3', '中資行': 'zung1 zi1'}.items()},
    # guards for them: 行 'walk' after a name in -金 or -布, and the proverb
    # 食鹽多過你食米，行橋多過你行路
    '程咬金': 'cing4 ngaau5 gam1', '呂布': 'leoi5 bou3', '哥倫布': 'go1 leon4 bou3',
    '食米': 'sik6 mai5',
    # 將 'general' in 上將 and 中將 (zoeng3 in the CC-CEDICT readings).  Not as
    # words of two characters: 歷史上將, 牀上將 and 過程中將 'in ... will' would
    # take them (about half of the uses in WenetSpeech-Yue that no word here
    # covers).  上將軍 is zoeng1 there, as 大將軍 is
    **{w + '上將': r + ' soeng6 zoeng3' for w, r in {
        '海軍': 'hoi2 gwan1', '陸軍': 'luk6 gwan1', '空軍': 'hung1 gwan1', '美軍': 'mei5 gwan1',
        '一級': 'jat1 kap1', '二級': 'ji6 kap1', '五星': 'ng5 sing1', '五虎': 'ng5 fu2',
        '天策': 'tin1 caak3', '天朝': 'tin1 ciu4', '頭等': 'tau4 dang2', '員': 'jyun4',
        '一位': 'jat1 wai6', '兩位': 'loeng5 wai6', '呢位': 'ni1 wai2', '嗰位': 'go2 wai2',
        '一個': 'jat1 go3', '兩個': 'loeng5 go3', '呢個': 'ni1 go3', '嗰個': 'go2 go3', '邊個': 'bin1 go3',
        '名': 'ming4', '嘅': 'ge3', '做': 'zou6', '為': 'wai4', '取': 'ceoi2', '國': 'gwok3'}.items()},
    **{w + '中將': r + ' zung1 zoeng3' for w, r in {
        '海軍': 'hoi2 gwan1', '陸軍': 'luk6 gwan1', '空軍': 'hung1 gwan1', '日軍': 'jat6 gwan1',
        '一位': 'jat1 wai6', '呢位': 'ni1 wai2', '嘅': 'ge3', '做': 'zou6', '係': 'hai6',
        '身為': 'san1 wai4'}.items()},
    '上將軍': 'soeng6 zoeng1 gwan1',
    '鎮長': 'zan3 zoeng2',      # the CC-CEDICT readings; rime has 村長 zoeng2
    # 邊樹 'where' is syu3, but these are trees (河邊樹 and 山邊樹 are read so
    # already; 窗邊樹 and 江邊樹 are 'at the window, at the river')
    '路邊樹': 'lou6 bin1 syu6', '池邊樹': 'ci4 bin1 syu6', '湖邊樹': 'wu4 bin1 syu6',
    '溪邊樹': 'kai1 bin1 syu6',
    # 零 'and some' is leng4, as in 零蚊 and 零月 (CURATED_NEXT): HKCanCor has
    # it in 十零日, 十零蚊, 百零歲 and 百零萬 (and ling4 in 十零度).  Not a rule
    # for 零歲, which is also 'aged 0'
    '十零': 'sap6 leng4', '幾十零': 'gei2 sap6 leng4',
    **{n + '十零': r + ' sap6 leng4' for n, r in zip('二三四五六七八九', (
        'ji6', 'saam1', 'sei3', 'ng5', 'luk6', 'cat1', 'baat3', 'gau2'))},
    '廿零歲': 'jaa6 leng4 seoi3', '卅零歲': 'saa1 leng4 seoi3', '百零歲': 'baak3 leng4 seoi3',
    '百零萬': 'baak3 leng4 maan6',
    # words the filter below refuses, or that the sources spell otherwise or
    # only have inside others: 房門 and 喪志 (CC-CEDICT readings), 什錦
    # (ToJyutping), 撥扇 (CC-Canto), 冚被, 欖核, 疋布 and 揸咪 (rime, as 𢫏被 and
    # 欖覈 and in 一疋布咁長 and 揸住支咪).  Left out: 桃核 (hat6 in the 2004
    # dictionary), 度計 (nearly always 喺度|計 or 溫度計) and 咪箱 (in no source)
    '房門': 'fong2 mun4', '房門口': 'fong2 mun4 hau2', '冚被': 'kam2 pei5', '喪志': 'song3 zi3',
    '什錦': 'zaap6 gam2', '撥扇': 'put3 sin3', '欖核': 'laam2 wat6', '橄欖核': 'gaam3 laam2 wat6',
    '揸咪': 'zaa1 mai1', '疋布': 'pat1 bou3',
}

# After comparing the list with words.hk (2026-12): misprints of the sources
# (十國 kwok3, 受唔起 m3, 金石良言 daam3), readings that words.hk and Hong Kong
# usage do not have, and words that the filter in main() refuses although they
# are right.  Where words.hk is only stricter than usage (十九 sap1 gau1, 一味
# mei2, 屢見不鮮 sin2, 考試 si3), the usual reading stays.
CURATED_WORDS.update({
    # from the judged rounds r7 and r9
    '少俠': 'siu3 hap6', '項少龍': 'hong6 siu3 lung4', '行囊': 'hang4 nong4', '行者': 'hang4 ze2', '下行': 'haa6 hang4',
    '放聲': 'fong3 sing1', '冷聲': 'laang5 sing1', '相救': 'soeng1 gau3', '覆命': 'fuk1 ming6',
    '昂船洲': 'ngong4 syun4 zau1', '反饋': 'faan2 gwai6', '愛上': 'ngoi3 soeng5', '拉近': 'laai1 gan6', '走近': 'zau2 gan6',
    '有名無實': 'jau5 ming4 mou4 sat6', '放聲氣': 'fong3 seng1 hei3',
    '流轉': 'lau4 zyun2', '細數': 'sai3 sou2', '此生': 'ci2 sang1',
    '賊佬': 'caak6 lou2',
    '成吉思汗': 'sing4 gat1 si1 hon4', '草上飛': 'cou2 soeng6 fei1', '淡淡': 'daam6 daam6', '當下': 'dong1 haa6',
    '銅雀': 'tung4 zoek3', '使君': 'si3 gwan1', '請罪': 'cing2 zeoi6', '行針': 'hang4 zam1',
    '行禮': 'hang4 lai5', '丘處機': 'jau1 cyu2 gei1', '命官': 'ming6 gun1', '長幼': 'zoeng2 jau3', '佐治': 'zo2 zi6',
    '梵爾賽宮': 'faan4 ji5 coi3 gung1', '任我行': 'jam6 ngo5 hang4',
    '高高興興': 'gou1 gou1 hing3 hing3', '侍女': 'si6 neoi5', '交流會': 'gaau1 lau4 wui2',
    '打死': 'daa2 sei2', '打死狗講價': 'daa2 sei2 gau2 gong2 gaa3', '有名': 'jau5 meng2',
    '把口': 'baa2 hau2', '慚愧': 'caam4 kwai5', '當正': 'dong3 zeng3', '下滑': 'haa6 waat6',
    '合肥': 'hap6 fei4', '紅豆': 'hung4 dau2', '綠豆': 'luk6 dau2', '仗義': 'zoeng6 ji6',
    '仗義執言': 'zoeng6 ji6 zap1 jin4', '見怪': 'gin3 gwaai3', '紫禁城': 'zi2 gam3 sing4',
    '汙糟邋遢': 'wu1 zou1 laat6 taat3', '邋遢': 'laat6 taat3', '俠客': 'hap6 haak3', '請客': 'ceng2 haak3',
    '真心話': 'zan1 sam1 waa2', '吞吞吐吐': 'tan1 tan1 tou3 tou3', '堅定不移': 'gin1 ding6 bat1 ji4',
    '不厭其煩': 'bat1 jim3 kei4 faan4', '孟加拉': 'maang6 gaa1 laai1', '馬尼拉': 'maa5 nei4 laai1',
    '烏拉圭': 'wu1 laai1 gwai1', '南斯拉夫': 'naam4 si1 laai1 fu1', '心抱': 'sam1 pou5', '拿捏': 'naa4 nip6',
    '攞獎': 'lo2 zoeng2', '殺青': 'saat3 cing1', '翻來覆去': 'faan1 loi4 fuk1 heoi3', '自摸': 'zi6 mo1',
    '虛張聲勢': 'heoi1 zoeng1 sing1 sai3', '跳繩': 'tiu3 sing2', '加納': 'gaa1 naap6',
    '摩納哥': 'mo1 naap6 go1', '博茨瓦納': 'bok3 ci4 ngaa5 naap6',
    '布基納法索': 'bou3 gei1 naap6 faat3 sok3', '我行我素': 'ngo5 hang4 ngo5 sou3', '熟女': 'suk6 neoi2',
    '睇白': 'tai2 baak6', '考量': 'haau2 loeng6', '言聽計從': 'jin4 ting3 gai3 cung4',
    '道聽途說': 'dou6 ting3 tou4 syut3', '改邪歸正': 'goi2 ce4 gwai1 zing3', '烏頭': 'wu1 tau2',
    '立憲': 'laap6 hin3', '首尾': 'sau2 mei5', '首尾呼應': 'sau2 mei5 fu1 jing3',
    '劫富濟貧': 'gip3 fu3 zai3 pan4', '善行': 'sin6 hang6', '自強不息': 'zi6 koeng4 bat1 sik1',
    '複數': 'fuk1 sou3', '捷報': 'zit3 bou3', '百家姓': 'baak3 gaa1 sing3', '佚名': 'jat6 ming4',
    '出奇制勝': 'ceot1 kei4 zai3 sing3', '十國': 'sap6 gwok3', '反客爲主': 'faan2 haak3 wai4 zyu2',
    '反客為主': 'faan2 haak3 wai4 zyu2', '昂首挺胸': 'ngong4 sau2 ting5 hung1',
    '朝氣蓬勃': 'ziu1 hei3 pung4 but6', '絨布': 'jung2 bou3', '行當': 'hong4 dong3',
    '車尾箱': 'ce1 mei5 soeng1', '鬼斧神工': 'gwai2 fu2 san4 gung1', '全脂': 'cyun4 zi1',
    '受唔起': 'sau6 m4 hei2', '玩唔起': 'waan2 m4 hei2', '妻離子散': 'cai1 lei4 zi2 saan3',
    '尾班': 'mei5 baan1', '尾班車': 'mei5 baan1 ce1', '熟能生巧': 'suk6 nang4 sang1 haau2',
    '疼愛': 'tung3 oi3', '笑盈盈': 'siu3 jing4 jing4', '紅妝': 'hung4 zong1',
    '郎才女貌': 'long4 coi4 neoi5 maau6', '錯落有致': 'co3 lok6 jau5 zi3', '啞然失笑': 'aa2 jin4 sat1 siu3',
    '大陸架': 'daai6 luk6 gaa3', '年富力強': 'nin4 fu3 lik6 koeng4', '算係咁': 'syun3 hai6 gam2',
    '逼上梁山': 'bik1 soeng5 loeng4 saan1', '迫上梁山': 'bik1 soeng5 loeng4 saan1',
    '一鬨而散': 'jat1 hung3 ji4 saan3', '千錘百鍊': 'cin1 ceoi4 baak3 lin6',
    '厚此薄彼': 'hau5 ci2 bok6 bei2', '孑然一身': 'kit3 jin4 jat1 san1', '採擷': 'coi2 kit3',
    '搜尋引擎': 'sau2 cam4 jan5 king4', '殲滅戰': 'cim1 mit6 zin3', '汗青': 'hon6 cing1',
    '爲甚麼': 'wai6 sam6 mo1', '為甚麼': 'wai6 sam6 mo1', '矯揉造作': 'giu2 jau4 zou6 zok3',
    '矯揉做作': 'giu2 jau4 zou6 zok3', '荸薺': 'but6 cai4', '落紅': 'lok6 hung4',
    '養精蓄銳': 'joeng5 zing1 cuk1 jeoi6', '養精蓄鋭': 'joeng5 zing1 cuk1 jeoi6',
    '寶瓶座': 'bou2 ping4 zo6', '毛里塔尼亞': 'mou4 lei5 taap3 nei4 aa3', '滑音': 'waat6 jam1',
    '熬出頭': 'ngou4 ceot1 tau4', '當衰': 'dong1 seoi1', '移風易俗': 'ji4 fung1 jik6 zuk6',
    '虧蝕': 'kwai1 sit6', '走漏眼': 'zau2 lau6 ngaan5', '遣散費': 'hin2 saan3 fai3',
    '頤指氣使': 'ji4 zi2 hei3 si2', '癮君子': 'jan5 gwan1 zi2', '色厲內荏': 'sik1 lai6 noi6 jam5',
    '慈航普渡': 'ci4 hong4 pou2 dou6', '沐猴而冠': 'muk6 hau4 ji4 gun3', '艇家': 'teng5 gaa1',
    '艇戶': 'teng5 wu6', '良民證': 'loeng4 man4 zing3', '蔡李佛': 'coi3 lei5 fat6', '走位': 'zau2 wai2',
    '位高權重': 'wai6 gou1 kyun4 zung6', '場口': 'coeng4 hau2', '此風不可長': 'ci2 fung1 bat1 ho2 zoeng2',
    '種牛痘': 'zung3 ngau4 dau2', '賽果': 'coi3 gwo2', '咁就差唔多': 'gam2 zau6 caa1 m4 do1',
    '唔夠喉': 'm4 gau3 hau4', '水橫枝': 'seoi2 waang4 zi1', '水浸眼眉': 'seoi2 zam3 ngaan5 mei4',
    '上氣唔接下氣': 'soeng6 hei3 m4 zip3 haa6 hei3', '天朗氣清': 'tin1 long5 hei3 cing1',
    '廚房佬': 'cyu4 fong2 lou2', '押櫃': 'aat3 gwai2', '死雞撐飯蓋': 'sei2 gai1 caang3 faan6 goi3',
    '各散東西': 'gok3 saan3 dung1 sai1', '處之泰然': 'cyu3 zi1 taai3 jin4',
    '真金不怕紅爐火': 'zan1 gam1 bat1 paa3 hung4 lou4 fo2', '先一排': 'sin1 jat1 paai4',
    '嶺大': 'ling5 daai6', '證件相': 'zing3 gin2 soeng2', '大祠堂': 'daai6 ci4 tong2', '瀨粉': 'laai6 fan2',
    '直通巴士': 'zik6 tung1 baa1 si2', '賤種': 'zin6 zung2', '如坐針氈': 'jyu4 zo6 zam1 zin1',
    '長子嫡孫': 'zoeng2 zi2 dik1 syun1', '米豆': 'mai5 dau2', '興趣盎然': 'hing3 ceoi3 ong3 jin4',
    '感興趣': 'gam2 hing3 ceoi3', '妄下判斷': 'mong5 haa6 pun3 dyun3',
    '妄下定論': 'mong5 haa6 ding6 leon6', '拗手瓜': 'aau2 sau2 gwaa1',
    '揸住雞毛當令箭': 'zaa1 zyu6 gai1 mou4 dong3 ling6 zin3', '蚌精': 'pong5 zing1',
    '一雞兩味': 'jat1 gai1 loeng5 mei2', '塗改帶': 'tou4 goi2 daai2', '夠有突': 'gau3 jau5 dat6',
    '廣東牌': 'gwong2 dung1 paai2', '阿駝行路': 'aa3 to2 haang4 lou6', '風水尾': 'fung1 seoi2 mei5',
    '鹹碟': 'haam4 dip2', '打水片': 'daa2 seoi2 pin2', '扣賬卡': 'kau3 zoeng3 kaat1',
    '撼頭埋牆': 'ham2 tau2 maai4 coeng4', '坎頭埋牆': 'ham2 tau2 maai4 coeng4', '教育署': 'gaau3 juk6 cyu5',
    '敨大氣': 'tau2 daai6 hei3', '更弦易轍': 'gang1 jin4 jik6 cit3', '改弦易轍': 'goi2 jin4 jik6 cit3',
    '洗甲水': 'sai2 gaap3 seoi2', '欖隧': 'laam5 seoi6', '狗都唔吼': 'gau2 dou1 m4 hau1',
    '畫公仔唔使畫出腸': 'waak6 gung1 zai2 m4 sai2 waak6 ceot1 coeng2',
    '畫公仔唔駛畫出腸': 'waak6 gung1 zai2 m4 sai2 waak6 ceot1 coeng2', '發木獨': 'faat3 muk6 duk6',
    '貨不對辦': 'fo3 bat1 deoi3 baan2', '單幢樓': 'daan1 zong6 lau2',
    '密食當三番': 'mat6 sik6 dong3 saam1 faan1', '必理痛': 'bit1 lei5 tung3', '冚竇': 'kam2 dau3',
    '瑤台': 'jiu4 toi4', '雅興': 'ngaa5 hing3', '驚慄': 'ging1 leot6',
    '食碗面反碗底': 'sik6 wun2 min2 faan2 wun2 dai2', '長崎': 'coeng4 kei4', '鋼線': 'gong3 sin2',
    '金石良言': 'gam1 sek6 loeng4 jin4', '重開': 'cung4 hoi1', '重賽': 'cung4 coi3', '重聚': 'cung4 zeoi6',
    '重考': 'cung4 haau2', '重置': 'cung4 zi3', '重症': 'cung5 zing3', '都成問題': 'dou1 seng4 man6 tai4',
    '迫力碟': 'bik6 lik1 dip2', '轉賬': 'zyun2 zoeng3', '轉贈': 'zyun2 zang6', '言重': 'jin4 zung6',
    '覺醒': 'gok3 sing2', '衣帽間': 'ji1 mou2 gaan1', '行銷': 'hang4 siu1', '行事': 'hang4 si6',
    '蕩氣迴腸': 'dong6 hei3 wui4 coeng4', '落斜': 'lok6 ce3', '莫名': 'mok6 ming4',
    '草草收尾': 'cou2 cou2 sau1 mei5', '膠原蛋白': 'gaau1 jyun4 daan2 baak6', '聲律': 'sing1 leot6',
    '聲符': 'sing1 fu4', '老馮': 'lou5 fung2', '老黎': 'lou5 lai2', '緩解': 'wun6 gaai2',
    '禁片': 'gam3 pin2', '眼核': 'ngaan5 wat6', '盲盒': 'maang4 hap2', '現樓': 'jin6 lau2',
    '玩物': 'wun6 mat6', '牌面': 'paai4 min2', '片尾': 'pin2 mei5', '片花': 'pin2 faa1',
    '率真': 'seot1 zan1', '照會': 'ziu3 wui6', '為口奔馳': 'wai6 hau2 ban1 ci4',
    '爲口奔馳': 'wai6 hau2 ban1 ci4', '滴水不漏': 'dik6 seoi2 bat1 lau6',
    '游手好閒': 'jau4 sau2 hou3 haan4', '流水行雲': 'lau4 seoi2 hang4 wan4',
    '正中下懷': 'zing3 zung3 haa6 waai4', '樂師': 'ngok6 si1', '槓鈴': 'gong3 ling4', '棋盤': 'kei4 pun2',
    '核彈': 'hat6 daan2', '果籃': 'gwo2 laam2', '會展': 'wui6 zin2', '更迭': 'gang1 dit6',
    '暈眩': 'wan4 jyun6', '易服': 'jik6 fuk6', '昂坪': 'ngong5 ping4', '日行一善': 'jat6 hang4 jat1 sin6',
    '收生': 'sau1 sang1', '抽油煙機': 'cau1 jau4 jin1 gei1', '德高望重': 'dak1 gou1 mong6 zung6',
    '少不更事': 'siu3 bat1 gang1 si6', '宿位': 'suk1 wai2', '安理會': 'on1 lei5 wui2', '學精': 'hok6 zeng1',
    '好高騖遠': 'hou3 gou1 mou6 jyun5', '好大喜功': 'hou3 daai6 hei2 gung1',
    '好事之徒': 'hou3 si6 zi1 tou4', '外長': 'ngoi6 zoeng2', '坐堂': 'zo6 tong4',
    '地積比率': 'dei6 zik1 bei2 leot2', '比率': 'bei2 leot2', '名節': 'ming4 zit3', '名種': 'ming4 zung2',
    '名模': 'ming4 mou4', '名器': 'ming4 hei3', '咁解': 'gam2 gaai2', '吉士粉': 'gat1 si6 fan2',
    '厭女': 'jim3 neoi5', '卡牌': 'kaat1 paai2', '候命': 'hau6 ming6', '供品': 'gung3 ban2',
    '人面獸心': 'jan4 min6 sau3 sam1', '人面識別': 'jan4 min6 sik1 bit6',
    '不見經傳': 'bat1 gin3 ging1 zyun6', '不明來路': 'bat1 ming4 loi4 lou6', '下架': 'haa6 gaa3',
    '一躍而下': 'jat1 joek6 ji4 haa6', '完全冇': 'jyun4 cyun4 mou5', '上緊': 'soeng5 gan2',
    '重重疊疊': 'cung4 cung4 dip6 dip6', '周柏豪': 'zau1 paak3 hou4', '苦瓜湯': 'fu2 gwaa1 tong1',
    '冇兒冇女': 'mou5 ji4 mou5 neoi5', '不好意思': 'bat1 hou2 ji3 si1', '出此下策': 'ceot1 ci2 haa6 caak3',
    '模擬考試': 'mou4 ji5 haau2 si5',
})

# 2026-12: where the build read a word otherwise than the word list or the
# example sentences of words.hk, and two blind judges both took theirs.
CURATED_WORDS.update({
    '烏錐馬': 'wu1 zeoi1 maa5',  # written for 烏騅, the horse
    '單刀赴會': 'daan1 dou1 fu6 wui6', '疊友': 'daap6 jau2', '疊幾': 'daap6 gei2',
    '咪拘': 'mai5 keoi1', '侲侲哋': 'san5 san5 dei2', '乳溝': 'jyu5 kau1',
    '咸片': 'haam4 pin2', '甘心命抵': 'gam1 sam1 ming6 dai2', '辣火頭': 'naat3 fo2 tau4',
    '畢地': 'bat1 dei2', '咀藐藐': 'zeoi2 miu2 miu2', '開天索價落地還錢': 'hoi1 tin1 saak3 gaa3 lok6 dei6 waan4 cin4',
    '黃皮樹了哥': 'wong4 pei2 syu6 liu1 go1', '疊正': 'daap6 zeng3', '急驚風遇著慢郎中': 'gap1 ging1 fung1 jyu6 zoek6 maan6 long4 zung1',
    '立黐黐': 'nap6 ci1 ci1', '法蘭': 'faat3 laan1', '番薯葉': 'faan1 syu4 jip6',
    '紅𩵼': 'hung4 jau2', '沬水': 'mei6 seoi2', '收唔收到': 'sau1 m4 sau1 dou2',
    '有辦你睇': 'jau5 baan2 nei5 tai2', '達卡': 'daat6 kaa1', '調侃': 'tiu4 hon2',
    '椅憑': 'ji2 peng1', '門骹': 'mun4 gaau3', '兩粒': 'loeng5 nap1',
    '腍啤啤': 'nam4 be4 be4', '區會': 'keoi1 wui2', 
    '跣呔': 'sin3 taai1', '雞髀打人牙鉸軟': 'gai1 bei2 daa2 jan4 ngaa4 gaau3 jyun5', '奶屎忽': 'laai2 si2 fat1',
    '醫管局': 'ji1 gun2 guk2', '行運一條龍': 'haang4 wan6 jat1 tiu4 lung4', '省悟': 'sing2 ng6',
    '盲目崇拜': 'maang4 muk6 sung4 baai3', '朝奉': 'ciu4 fung2', '下頷': 'haa6 ham5',
    '嘰嘰𠺝𠺝': 'gi4 gi1 gat6 gat6', '靈魂人物': 'ling4 wan4 jan4 mat2', '挾腳': 'gip6 goek3',
    '雞話': 'gai1 waa2', '打鑼打鼓': 'daa2 lo4 daa2 gu2', '花𡃁倞': 'faa1 leng1 keng1',
    '柒少陣當幫忙': 'cat6 siu2 zan6 dong1 bong1 mong4', '單棟樓': 'daan1 dung6 lau2', '喺唔喺度': 'hai2 m4 hai2 dou6',
    '骯髒': 'ong1 zong1', '喼弗': 'kip1 fit1', '亂噏': 'lyun6 ap1',
    '上天有好生之德': 'soeng6 tin1 jau5 hou3 sang1 zi1 dak1', '港隊': 'gong2 deoi2', '復會': 'fuk6 wui2',
    '渣渣聲': 'zaa4 zaa2 seng1', '柒過關家姐': 'cat6 gwo3 gwaan1 gaa1 ze2', '耷迫力': 'dap1 bik6 lik1',
    '凹頭': 'aau3 tau2', '鏗鈴哐唥': 'king1 ling1 kwaang1 laang1', '鶴藪': 'hok6 dau3',
    '骿骨': 'peng1 gwat1', '碾壓': 'zin2 aat3', '炖翁': 'dan6 jung1',
    '𣲷油': 'nap6 jau2', '魚鮫': 'jyu4 gaau3', '閃炩炩': 'sim2 ling3 ling3',
    '撈取': 'laau4 ceoi2', '吟噚': 'ngam4 cam4', '魚頭雲': 'jyu4 tau4 wan2',
    '魚眼鏡頭': 'jyu4 ngaan5 geng3 tau4', '啡低': 'fe4 dai1', '依樣畫葫蘆': 'ji1 joeng6 waak6 wu4 lou4',
    '魚眼鏡': 'jyu4 ngaan5 geng3', '坐銀望金': 'zo6 ngan4 mong6 gam1', '更生人士': 'gang1 sang1 jan4 si6',
    '型英帥靚正': 'jing4 jing1 seoi3 leng3 zeng3', '電鰻': 'din6 maan6', '鶴藪白菜': 'hok6 dau3 baak6 coi3',
    '神麴': 'san4 kuk1', '逆轉勝': 'jik6 zyun2 sing3', '唔着': 'm4 zoek6',
    '厚叠叠': 'hau5 dep6 dep6', '𢪎蛋': 'faak3 daan2', '藐咀': 'miu2 zeoi2',
    '充內行': 'cung1 noi6 hong4', '迫碟': 'bik1 dip2', '𠊎話': 'ngaai4 waa2',
    '自生自滅': 'zi6 sang1 zi6 mit6', '鳩之媽碌': 'gau1 zi1 maa1 luk1', '著龍袍唔似太子': 'zoek3 lung4 pou4 m4 ci5 taai3 zi2',
    '鉸腳': 'gaau3 goek3', '後上': 'hau6 soeng5', '窗骹': 'coeng1 gaau3',
    '痾唔唔': 'o1 m1 m1', '七上八下': 'cat1 soeng5 baat3 haa6', '急驚風遇着慢郎中': 'gap1 ging1 fung1 jyu6 zoek6 maan6 long4 zung1',
    '匙柄': 'ci4 beng3', '初試啼聲': 'co1 si3 tai4 sing1', '軨冚': 'ling1 kam2',
    '我有啲': 'ngo5 jau5 di1', '凳憑': 'dang3 peng1', '滑嘟嘟': 'waat6 dyut1 dyut1',
    '碳粉盒': 'taan3 fan2 hap2', '冇挨冇憑': 'mou5 aai1 mou5 bang6', '老嚙嚙': 'lou5 nget4 nget4',
    '冇厘心機': 'mou5 lei4 sam1 gei1', '脾罅': 'bei2 laa3', '做親': 'zou6 can1',
    '瓜𠮨藤藤𠮨瓜': 'gwaa1 naai3 tang4 tang4 naai3 gwaa1', '煙囱': 'jin1 tung1', 
    '堅揪': 'gin1 cau1', '掰掰': 'baai1 baai3', '魚腮': 'jyu4 soi1',
    '北京塡鴨': 'bak1 ging1 tin4 aap2', '老蘭': 'lou5 laan2', '由佢': 'jau4 keoi5',
    '頻輪': 'pan4 lan4', '講乜': 'gong2 mat1', '被舖': 'pei5 pou1',
    '𡃁倞': 'leng1 keng1', '鳩之孖碌': 'gau1 zi1 maa1 luk1', '阿駝瞓棺材': 'aa3 to2 fan3 gun1 coi4',
    '乜嘢新絲蘿蔔皮': 'mat1 je5 san1 si1 lo4 baak6 pei4', '度住屎窟裁褲': 'dok6 zyu6 si2 fat1 coi4 fu3', '蠄蟧絲網': 'kam4 lou4 si1 mong1',
    '辣手摧花': 'laat6 sau2 ceoi1 faa1', '朝著': 'ciu4 zoek6', '扭盡六壬': 'nau2 zeon6 luk6 jam4',
    '掣面': 'zai3 min2', '屙唔唔': 'o1 m1 m1', '尖聲': 'zim1 seng1',
    '三個女人一個墟': 'saam1 go3 neoi5 jan2 jat1 go3 heoi1', '飛虎隊': 'fei1 fu2 deoi2', '出師有名': 'ceot1 si1 jau5 ming4',
    '上壆': 'soeng5 bok3', '乙反': 'ji1 faan2', '上天花板': 'soeng5 tin1 faa1 baan2',
    '目標人物': 'muk6 biu1 jan4 mat2', '痾唔': 'o1 m1', '奶屎窟': 'laai2 si2 fat1',
    '蹺口': 'kiu5 hau2', '呻窮': 'san3 kung4', '吊頸都要抖下氣': 'diu3 geng2 dou1 jiu3 tau2 haa5 hei3',
    '畫舫': 'waa6 fong2', '滴水': 'dik6 seoi2', '麻骨枴杖': 'maa4 gwat1 gwaai2 zoeng2',
    '挨憑': 'aai1 bang6', '利事逗來': 'lai6 si6 dau6 loi4', '拉釘': 'laai1 deng1',
    '主會': 'zyu2 wui2', '𣲷黐黐': 'nap6 ci1 ci1', '嶼巴': 'jyu4 baa1',
    '牙鉸戰': 'ngaa4 gaau3 zin3', '雜扒': 'zaap6 paa2', '頭禡': 'tau4 ngaa4',
    '耷車': 'dap1 ce1', '晾高': 'long3 gou1',
    '龕位': 'ham1 wai2', '鷄話': 'gai1 waa2', '水話': 'seoi2 waa2',
    '神麯': 'san4 kuk1', '端端度度': 'dyun1 dyun1 dok6 dok6', '羅厘': 'lo3 li1',
    '螳臂當車': 'tong4 bei3 dong2 geoi1', '重仔': 'cung5 zai2', '咪表': 'mai1 biu1',
    '返趄': 'faan1 ce2', '鷄髀打人牙鉸軟': 'gai1 bei2 daa2 jan4 ngaa4 gaau3 jyun5', '白豆': 'baak6 dau2',
    '域多利亞城': 'wik6 do1 lei6 aa3 sing4', '去定': 'heoi3 ding6', '冷泡': 'laang5 paau3',
    '重囝': 'cung5 zai2', '𢪎個輪': 'faak3 go3 leon2', '幫到你': 'bong1 dou2 nei5',
    '坐亞望冠': 'zo6 aa3 mong6 gun3', '着唔落': 'zoek3 m4 lok6', '值理會': 'zik6 lei5 wui2',
    '磧數': 'zaak6 sou3', '柒出國際': 'cat6 ceot1 gwok3 zai3', '敬業樂群': 'ging3 jip6 ngaau6 kwan4',
    '唔臭腥': 'm4 cau3 seng1', '拍乸': 'paat1 naa4', '抱憾終生': 'pou5 ham6 zung1 sang1',
    '髧兜': 'dam3 dau1', '中國歷史上': 'zung1 gwok3 lik6 si2 soeng6', '力行鷄': 'lik6 hang4 gai1',
    '玩到大': 'waan2 dou3 daai6', '蕃薯葉': 'faan1 syu4 jip6', '墊住': 'zin3 zyu6',
    '放緩': 'fong3 wun6', '夠晒皮': 'gau3 saai3 pei2', '木行': 'muk6 hong2',
    '一擗泥': 'jat1 pet6 nai4', '炩面': 'ling6 min2', '鯊魚': 'saa1 jyu4',
    '轉按': 'zyun2 on3', '有錢冇碇使': 'jau5 cin2 mou5 deng6 sai2', '打荷': 'daa2 ho2',
    '前頭婆': 'cin4 tau4 po4', '食七咁食': 'sik6 cat1 gam2 sik6', '愈幫愈忙': 'jyut6 bong1 jyut6 mong4',
    '沙白': 'saa1 baak2', '到貼地': 'dou3 tip3 dei2', '咭牌': 'kaat1 paai2',
    '會景': 'wui6 ging2', '可怒也': 'ko1 nu1 je1', '屙唔': 'o1 m1',
})

# Words of CC-Canto and the CC-CEDICT Cantonese readings that are not added
# (every added word was checked by hand).  Most give a character a reading
# that Hong Kong usage and rime do not use (乙 jyut3, 這 ze5, 陷 haam6,
# 寺 zi6, 購 gau3, 擾 jiu5, 噶 gaa1 ...), drop a colloquial changed tone
# (慳錢 cin4, 練習簿 bou6, 黃大仙廟 miu6), read a Hong Kong name otherwise
# (柯士甸 din6, 楊千嬅 waa4, 許冠傑 gun1) or are wrong (同學會 wui5,
# 左行 haang1); others would take characters from their neighbours (方法|會
# would become 方|法會, 中學|到 中|學到, 家長|會擔心 家長會|擔心).  The last line
# is from words.hk: neighbours (呢個區|會, 最後|上, 啲水|話) and rarer readings.
EXCLUDED_WORDS = set('''
一年生 一打 一更 一毛錢 七姊妹 七姊妹星團 七姊妹道 三相 三相點
上甘嶺 上甘嶺區 不勝其擾 不對勁 不擴散核武器條約 不暇 不蒸饅頭爭口氣
丕績 丙烷 乙丑 乙二醇 乙亥 乙型 乙基 乙太 乙巳 乙方 乙未 乙炔
乙烯 乙種 乙肝 乙部 乙酉 乙酰 乙醛 了當 二年生 亞喀巴 交易會
人肉搜索 伊媚兒 併捲機 併系群 侵擾 保有 修會 修道張 偷雞不著蝕把米
傣族 傳幫帶 優惠券 元江哈尼族彞族傣族自治縣 兄弟會 光孝寺 光明頂 全會
八達嶺 公主道 公立醫院 兼並與收購 兼併 出勤率 划船 初生 利什曼病
副將 加勁 努庫阿洛法 勇悍 勘測 勛績 北京烤鴨 區間 十六烷值 半生
南普陀寺 博士買驢 卡洛馳 吃拿卡要 同和站 同學會 含蘊 吳興 周會 咄咄
咄咄稱奇 和勝和 和達清夫 哄抬物價 哲蚌寺 唐招提寺 唐老鴨 商洛 商洛市
商洽 單立文 噶倫 噶哈巫族 噶嗒 噶嘣 噶噶 噶布倫 噶拉 噶爾 噶爾縣
噶瑪蘭 噶瑪蘭族 噶舉派 噶隆 噶霏 國會議員 國會議長 圓明園 坎塔布連
坎塔布連山脈 坎塔布連海 坎大哈 坎大哈省 坎帕拉 坎特伯雷 坎特伯雷大主教
坎貝爾 坎貝爾侏儒倉鼠 坦噶尼喀 坦噶尼喀湖 報告會 塌陷 塔公寺 塔爾寺
塗乙 塗漿檯 塗鴨 多年生 夢到 大慈恩寺 大昭寺 大雅鄉 大麥町 太僕寺
太空探索 奈洛比 女修道張 好奇會吃苦頭的 好心倒做了驢肝肺 好整以暇
好玩兒 媽閣廟 嬌媚 孔乙己 孔雀女 孟連傣族拉祜族佤族自治縣 季會 學到
學舌 宗喀巴 室町 家長會 密會 富蘊 富蘊縣 寬帶 寶達邨 對乙酰氨基酚
小昭寺 小雅 少林寺 尤坎 尼雅 尼雅河 屈指可數 崇洋媚外 崗頂站
嶺上開花 左行 巴伐洛堤 市議會 布坎南 布氏桿菌病 布洛陀 席不暇暖 帳簾
干擾素 平頂山 平頂山市 幹將 幾遠 店錢 庫珀帶 廣雅 張惠妹 强制性
彈盡糧絕 彩擴 待乙妥 德宏傣族景頗族自治州 快刀斷亂麻 情陷夜中環 惠遠寺
慈善機構 慈照寺 慳錢 戎行 戒斷 戛然 戛然而止 手彈 折中 抹去 抹平
捷安特 捷爾任斯克 捷爾梅茲 捷達航空貨運 掏錢 探測器 接待處 掩映 搔擾
撟舌 撤併 擴大化 收購要約 敬上 敵將 數學符號 斯捷潘
新平彞族傣族自治縣 新界地產和富大埔 新紀 新藝綜合體 斷路器 日喀則
日喀則地區 日喀則市 日無暇晷 星光行 星架坡 春試 昨早
景谷傣族彞族自治縣 智力測驗 書會 朗拿甸奴 木柵 木柵線 李斯特氏桿菌
東區走廊 東協 板鴨 林和西站 柯士甸 柯士甸道 校友會 核不擴散 核擴散
桿菌 梳刷 棉襖 楊千嬅 橄欖球 欲取姑予 欺哄 歐洲核研究組織 歪瓜劣棗
氯乙烯 沉陷 沒溜兒 沖涼涼 法會 洛寧縣 洛川縣 洛扎縣 洛江區 洛浦縣
洛溪站 洛隆縣 洛龍區 洪廟村 海幢寺 海底擴張 海底擴張說 淫猥 深不可測
準噶爾 準將 溜之大吉 滇藏川 滬綜指 激忿 灌腸 炭疽桿菌 無暇 煎魚
照會 熱水澡 燈會 爽捷 牙縫刷 狗玩兒的 猥褻 獷悍 玉皇頂 玩兒不轉
玩兒命 玩兒壞 玩兒完 玩兒得轉 玩兒花招 玩失蹤 玩藝兒 甄綜 甲乙 甲亢
甲狀腺功能亢進 申購 登位 百分 目及 直行 瞞哄 知會 知識論 秋試
科舉考試 第二處 筆會 約分 紅寺堡 紅寺堡區 紅寺堡鎮 納什維爾 紛擾
結核桿菌 練習簿 織田信長 繚繞 繞一圈 繞遠兒 纏擾 羊腸小道 老爺嶺
耍錢 耿馬傣族佤族自治縣 聖路易斯 聚乙烯 聚氯乙烯 肉毒桿菌 能說會道
臥位 自愧不如 自愧弗如 興都庫什 船到橋門自會直 苯乙烯 莫洛尼 莰烷
菏蘭 華嚴經 萌渚嶺 萬難 葉蘊儀 蒙娜麗莎 蒙特卡洛法 蕉嶺 蕉嶺縣
蕾哈娜 薩噶達娃節 薩斯喀徹溫 藍妹 蠡測 行衰運 袷襖 製表 複試 西門町
西雙版納傣族自治州 覆蓋面 觥籌交錯 許冠傑 許冠英 調嘴學舌 諂媚 豬舍
貝聿銘 買斷 賞錢 購物券 購物大廈 購物廣場 購物袋 購物車 購買者 贖錢
赤坎區 超高速乙太網路 越演越烈 越陷越深 趙構 跨地區 跨學科 跨海大橋
跨線橋 跨鶴揚州 跨鶴西遊 路易十四 路易威登 路易港 身陷 身陷囹圄
軍團桿菌 軍帽 農會 返券黃牛 送客檯 送返 這刻 這是 這次 達嚕噶齊
那打素醫院 酥酪 醃漬 量販店 金平苗族瑤族傣族自治縣 金平苗瑤傣自治縣
金銀膶 閉塞眼睛捉麻雀 閑暇 關帝廟 關廟 防水表 阿喀琉斯 陜西 院試
陷於癱瘓 階地 雙江拉祜族佤族布朗族傣族自治縣 電位 電玩 震中 霍亂桿菌
靈谷寺 靈雀寺 青年會 非微擾 非誠勿擾 面試會 頤和園 頻帶 首重
香港考試及評核局 馬噶爾尼 馬噶爾尼使團 馬戛爾尼 馬戛爾尼使團 馬拉喀什
馬斯喀特 騎驢找驢 騷擾客蚤 騷驢 驍悍 驢友 驢年馬月 驢脣馬觜 驢駒子
驢騾 高大上 高蹺 鬧哄哄 鬧著玩兒 魂牽夢繞 鮑威爾 鮑德里亞 鮑羅丁
鱖魚 鵠立 黃大仙廟 黎曼面 點將 龍舌蘭酒
油浸黄花雀 武行 區會 主會 後上 水話 法蘭 打勝仗 官樣文章 街頭街尾 波斯尼亞及黑塞哥維那
'''.split())

# Sentence-final particles: their tone follows the intonation, so a new word
# may not change the default reading of one at its end (你好嗎 maa1).
PARTICLES = '呀啊吖喇啦嘞囉咯喎㗎嘅咩嗎呢噃啫咋嘛喔哦吓啩'

# The character dictionaries of cantonese-books-data used for characters that
# LSHK and rime-cantonese lack, most authoritative first.  The last five
# files are four pre-1940 books, used through the modern Jyutping their
# digitiser derived (粵拼讀音).  Not used: the older books, which carry
# reconstructed readings only (粵拼擬音), and 1962_廣州音字彙, withdrawn from
# the collection as inaccurate.
BOOKS = [
    '2004_廣州話正音字典/B01_資料.json',
    '1992_常用字廣州話讀音表/C01_資料.json',
    '1992_香港中學生中文詞典/B01_資料.json',
    '1988_廣州話標準音字彙/B01_資料.json',
    '1974_1996_粵語同音字典/B01_資料.json',
    '1941_粵音韻彙/B01_資料.json',
    '1985_粵語查音識字字典/B01_資料.json',
    '1971_同音字彙/B01_資料.json',
    '1947_The_Students_Cantonese_English_Dictionary/B01_資料.json',
    '1967_部身字典/B01_資料.json',
    '1941_道字典/B01_資料.json',
    '1939_道漢字音/C01_卷一_道漢字典_資料.json',
    '1939_道漢字音/D01_卷二_粵語音典_資料.json',
    '1931_民眾識字粵語拼音字彙/B01_資料.json',
    '1916_廣話國語一貫未定稿/B01_資料.json',
    '1914_分部分音廣話九聲字宗/B01_資料.json',
]
# Labels (讀音標記) of readings that never become the default: popular but
# incorrect, old, archaic, original, wrong, rare, proper names only.
NOT_DEFAULT = ('俗', '舊', '古', '本', '原', '誤', '罕', '專名')


# --- Simplified input -------------------------------------------------------
# Simplified characters are folded (mapped) to traditional ones only to look
# words and readings up; the text itself is never changed.  The fold table is
# OpenCC's STCharacters with the first traditional candidate as the target.
# A character is of class
#   a  if it exists only in simplified script (们, 这): folded in every script
#      mode, and a sign that the text is simplified;
#   s  if it is also a traditional character (后, 里, 干), or if the word list
#      itself spells a word with it (脚, 响, 么): folded in simplified mode only.
# Left out: the Hong Kong and Taiwan shapes that the variant table already
# folds (群, 床, 揾), characters whose target has no reading, and those that
# fold to themselves (只, 松, and the ones kept by SIMP_TARGETS).
#
# SIMP_TARGETS corrects the first candidate for Cantonese: simplified
# character -> the character it is read as (itself: not folded).  Each was
# found on HKCanCor, CantoMap, SpiCE and the Wikipedia articles turned into
# simplified characters (eval/simp.py of the jyutData folder); the counts are
# the characters standing alone that the correction puts right and wrong.
SIMP_TARGETS = {
    '哗': '嘩',     # the interjection waa3, not 譁 waa1 (294 to 0)
    '系': '係',     # the copula: 唔系, 即系, 系咪 (140 to 4; 系統, 關系 are words)
    '吓': '吓',     # the particle haa5 (睇吓); 嚇 comes from words and SIMP_NEXT
    '郁': '郁',     # juk1 'move' (14 to 0); 抑鬱, 鬱悶 are words
    '晒': '晒',     # the list spells 357 words with 晒 and 49 with 曬; both saai3
    '霉': '霉',     # mui4, as the 27 words the list spells with it (黴 is mei4)
    '铺': '舖',     # pou3 'shop' (15 to 4); 鋪 'spread' comes from words
    '挨': '捱',     # ngaai4 'endure' (7 to 1)
    '干': '乾',     # gon1 'dry' (5 to 0); 幹 comes from words (幹部, 幹嘛)
    '仆': '仆',     # puk1 'fall' (2 to 0); 僕 comes from words (僕人)
    '钟': '鐘',     # 粒鐘, 鐘頭, 零鐘 (6 to 1); 鍾意 becomes an alias
    '签': '簽',     # both cim1; the list has 58 words with 簽 (簽名) and 22 with 籤
}
# Spellings of simplified-script Cantonese that OpenCC does not know, as
# rows of class s: character -> the character it is read as in simplified
# mode.  噶 is written for the particle 㗎 (3,154 times in 20,000 lines of
# the simplified transcripts of WenetSpeech-Yue, and never anything else).
# The words that really have 噶 keep their reading through aliases: those of
# the word list, of OpenCC's phrases and of the dictionaries, and
# SIMP_SPELLINGS.
SIMP_EXTRA = {'噶': '㗎'}

# Readings of a character standing alone in simplified mode, by the folded
# characters around it.  SIMP_PREV: the character before it + the character.
# SIMP_NEXT: the character + the one or two after it, as CURATED_NEXT (which
# is still used, and whose patterns are also added in their simplified
# spelling; see simplified).  Like CURATED_NEXT they never change how a run
# is split.  The next rules come first.
#
# 只 alone stays 只 zi2 'only'; it is the classifier 隻 zek3 after a number, a
# demonstrative or a verb with 咗, 住 or 到 (60 to 2 on the texts above), and
# before a noun or adjective that the simplified transcripts of
# WenetSpeech-Yue have after it (40 to 1), but not in 只不過 and 只可以.  檯
# toi2 'table' after its classifiers (3 to 0), 摺 zip3 in 套摺 (5 to 0), and
# 嚇 haak3 in 嚇到 and 嚇死 (4 to 0).
#
# After the judged round on simplified text (r6), counted on the simplified
# transcripts by reading the examples:
#  - 只 stays zi2 before 見, 聽, 覺, 想, 剩, 需, 會 and 知 although a rule
#    above would make it 隻 (记住只听: 3 to 0), and 呢 before such a 只 is
#    the particle ne1 (呢只不过, 呢只可以: 6 to 0);
#  - 吓到時 and 吓到底 are the particle 吓 and 到時, 到底 (3 to 0);
#  - 铺 alone is the shop 舖 pou3 (SIMP_TARGETS), but the verb 鋪 pou1 before
#    咗, 晒, 過, 成, 滿, 厚, 起 and 造, and the classifier of games and turns
#    after 一, 兩 and 幾 (一铺牌).  Of 54 铺 labelled by hand this puts 17
#    more right and none wrong.  The other way round (鋪 by default, 舖 after
#    間, 個, 啲, 吉, 封 and before 度, 仔) gets 10 more verbs than this and
#    loses 12 shops there and 9 on the corpora.
SIMP_PREV = {
    '張臺': 'toi2', '圍臺': 'toi2', '套折': 'zip3',
    '一舖': 'pou1', '兩舖': 'pou1', '幾舖': 'pou1',
}
SIMP_NEXT = {
    **{'舖' + c: 'pou1' for c in '咗晒過成滿厚起造'},
}

# A listed word that simplified mode would not find at all gets an alias
# although its reading would come out the same, if it is usual enough (its
# cost is below this; 精緻, 體系, 宣佈 and 鍾意 are).  Its simplified spelling
# folds to another one (精致, as 致 stays 致; 体系, as 系 is 係), and without
# the alias a neighbour takes its characters (好精 + 致, 行 + 政体 + 系).
# About 60 words; on the judged round they put 4 characters right and none
# wrong, on the simplified transcripts 14 and 1.  Without the limit there are
# 1,260, for 4 more right and 1 more wrong on the transcripts.
SIMP_USUAL = 125

# Simplified spellings shared by listed words with different readings (回复
# is 回覆 and 回復): the more usual word wins.  These are decided by hand
# instead: simplified spelling -> the traditional word it is read as.
# tools/simplified-clashes.tsv lists every clash.
SIMP_WORDS = {
    '着紧': '着緊',             # 'to care', as in the simplified transcripts; 著緊 is 'wearing'
    '搜集': '搜集',             # 蒐集 is only frequent where OpenCC converted the text
    '反反复复': '反反複複', '重重复复': '重重複複',     # fuk1, as 反覆 and 重複
    '了如指掌': '了如指掌',     # liu5
    '一哄而散': '一哄而散',     # saan3 'disperse'
    '依郁': '依郁',             # ji1 juk1 'to stir'
}
# Simplified spellings read as a traditional spelling that is not a listed
# word: as traditional mode reads that spelling, and before any listed word
# written so.
#  - The words that really have 噶 and are in no source on their own.
#  - 折叠 is 摺疊 zip3 dip6 (the list only has 折疊 zit3 dip6), and 札记 is
#    札記 zaat3 gei3 (the list only has the rare 劄記 zaap3 gei3).
#  - 下游河 is 下游 + 河 (黄河下游河段).  下 + 遊河 costs less, because 下
#    alone is so usual in spoken Cantonese.
SIMP_SPELLINGS = '噶瑪 噶舉 薩噶達娃 摺疊 札記 下游河'.split()

# Simplified spellings that get no alias, although a listed word or a phrase
# of OpenCC is written so: in Cantonese text the same characters are more
# often something else (睇吓点 is 睇吓 + 點, 系上 is 係 + 上, 干到 is 乾到
# 'so dry that', 家里人 is 家裏 + 人, 噶喇 and 噶噶 are 㗎喇 and 㗎㗎, 复名
# is 復 + 名 rather than OpenCC's 複名, 个中 is 個 + 中間 rather than 箇中).
# Each one read text wrongly on the corpora, the simplified transcripts or
# the judged round r6, and none rightly.  呢只 (the listed 呢隻) is left to
# the rules: as a word it also took the particle 呢 and 只 'only' (呢只不过,
# 呢只可以: 6 wrong in the transcripts; without it 2 others are).
SIMP_EXCLUDED = set('''
睇吓点 吓乜 系上 个啲 下面条 几面上 里人 万一只 只日 州里 噶喇 噶噶 复名 个中 呢只
干到 干好 干完 干头 干得 干炒 干你 干我 干了 会干 去干 不干 又干 条干
'''.split())
# No phrase of two characters is taken (from OpenCC or the dictionaries) for
# these traditional characters: 几 the small table is rare beside 幾 (高几 is
# 高幾 far more often; 茶几 is a listed word and stays).
SIMP_NO_PHRASES = '几'


# Kangxi radicals and the two blocks of compatibility ideographs.
COMPAT = range(0x2F00, 0x2FD6), range(0xF900, 0xFADA), range(0x2F800, 0x2FA1E)


def is_han(c):
    o = ord(c)
    return (0x3400 <= o <= 0x4DBF or 0x4E00 <= o <= 0x9FFF or
            0xF900 <= o <= 0xFAFF or 0x20000 <= o <= 0x323AF or o == 0x3007)


def rime_rows(path):
    """Yield the tab-separated rows of a rime dict.yaml body."""
    body = False
    for line in open(path, encoding='utf8'):
        line = line.rstrip('\n')
        if line == '...':
            body = True
            continue
        if body and line and not line.startswith('#'):
            yield line.split('\t')


def load_lshk():
    readings = collections.defaultdict(list)
    with open(ROOT / 'jyutping-table-master/list.tsv', encoding='utf8') as f:
        next(f)
        for line in f:
            ch, _, jp = line.split('\t')[:3]
            if is_han(ch) and SYL.match(jp) and jp not in readings[ch]:
                readings[ch].append(jp)
    return readings


def load_rime_chars():
    """char -> [(reading, weight)], weight None for the primary reading."""
    chars = collections.defaultdict(list)
    for row in rime_rows(ROOT / 'rime-cantonese/jyut6ping3.chars.dict.yaml'):
        ch, jp = row[0], PARTICLE_SPELLING.get(row[1], row[1])
        weight = float(row[2].rstrip('%')) if len(row) > 2 and row[2] else None
        if len(ch) == 1 and is_han(ch) and SYL.match(jp):
            chars[ch].append((jp, weight))
    return chars


def load_variants(freq):
    """Map HK/TW variant forms to the OpenCC standard form rime uses.

    freq counts how often each character occurs in rime's word list; a
    mapping is kept only when rime prefers the standard form (so 參 is not
    folded into the rare 蔘, nor 針 into 鍼)."""
    standard = set()
    targets = collections.defaultdict(set)
    for name in ('HKVariants.txt', 'TWVariants.txt'):
        for line in open(ROOT / 'opencc' / name, encoding='utf8'):
            if line.startswith('#') or not line.strip():
                continue
            key, values = line.rstrip('\n').split('\t')
            standard.add(key)
            for v in values.split():
                if v != key:
                    targets[v].add(key)
    # A form that is itself standard (才, 煙, 核 ...) or ambiguous (么) stays.
    canon = {v: s for v, (s,) in ((v, tuple(ks)) for v, ks in targets.items()
                                  if len(ks) == 1)
             if v not in standard and len(v) == 1 and freq[s] >= freq[v]}
    canon.update(CURATED_VARIANTS)
    return canon


def load_book(path):
    """char -> [(reading, label)] of a cantonese-books-data file, in book
    order; the label (讀音標記) is '' when there is none."""
    def walk(x, out):
        if isinstance(x, dict):
            if isinstance(x.get('粵拼讀音'), str):
                label = x.get('讀音標記', x.get('標記')) or ''
                out.append((x['粵拼讀音'], ''.join(label)))     # a list of labels too
            for v in x.values():
                walk(v, out)
        elif isinstance(x, list):
            for v in x:
                walk(v, out)
        return out
    book = collections.defaultdict(list)
    for entry in json.load(open(path, encoding='utf8')):
        heads = entry.get('字頭')
        for ch in [heads] if isinstance(heads, str) else heads or []:
            if isinstance(ch, str) and len(ch) == 1:
                book[ch] += [r for r in walk(entry, []) if r not in book[ch]]
    return book


def load_cedict(path):
    """word -> readings of a CC-Canto style file (the Jyutping in braces
    after the pinyin).  Of alternatives 'a / b' the first is taken; a changed
    tone, marked cin4*2 or hang4*haang4, is read as the changed form."""
    words = collections.defaultdict(list)
    for line in open(path, encoding='utf8'):
        m = re.match(r'(\S+) \S+ \[[^]]*\] \{([^}]*)\}', line)
        if not m:
            continue
        syls = []
        for s in m.group(2).split('/')[0].lower().split():
            s, _, new = s.partition('*')
            syls.append(s[:-1] + new if new.isdigit() else new or s)
        syls = respell(m.group(1), syls)
        if syls not in words[m.group(1)]:
            words[m.group(1)].append(syls)
    return words


def load_wordshk(usual):
    """word -> [readings] of the word list of words.hk.  A star after a word
    marks a spelling that words.hk does not recommend; it is read the same.
    Words with a character outside usual, those of rime's word list, are left
    out: some are slips in simplified script (匀稱), which would make the
    character count as a traditional one."""
    out = {}
    with open(ROOT / 'words-hk' / 'wordslist.json', encoding='utf8') as f:
        for w, readings in json.load(f).items():
            w = w.rstrip('*')
            for syls in (respell(w, r.split()) for r in readings):
                if len(w) == len(syls) > 1 and usual.issuperset(w) and all(map(SYL.match, syls)) and syls not in out.setdefault(w, []):
                    out[w].append(syls)
    return out


def load_tojyutping(freq):
    """word -> [readings] of ToJyutping's trie: its words of two or more
    characters, in traditional script only (every character occurs in rime's
    word list, which is traditional; the trie also holds simplified forms)."""
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT / 'ToJyutping-main' / 'src'))
    from ToJyutping import Trie
    out = {}

    def walk(node, key):
        if node.v and len(key) > 1 and all(freq[c] for c in key):
            out[key] = [respell(key, [str(s.jyutping) for s in node.v[0]])]
        for c, child in node.items():
            walk(child, key + c)
    sys.setrecursionlimit(max(10000, sys.getrecursionlimit()))
    walk(Trie.root, '')
    return out


def load_counts(cw):
    """word or character -> how often it is used: its count in rime-cantonese's
    essay-cantonese.txt (a frequency list, CC BY 4.0) plus its count in the
    WenetSpeech-Yue transcripts (tools/wenetspeech-yue-counts.tsv, made by
    eval/wenet_counts.py of the jyutData folder), scaled to the same total.
    Both are keyed by spelling and by canonical spelling."""
    essay = {}
    for line in open(ROOT / 'rime-cantonese' / 'essay-cantonese.txt', encoding='utf8'):
        w, _, n = line.rstrip('\n').partition('\t')
        if n.isdigit():
            essay[w] = int(n)
    speech = collections.Counter()
    for line in open(REPO / 'tools' / 'wenetspeech-yue-counts.tsv', encoding='utf8'):
        w, _, n = line.rstrip('\n').partition('\t')
        speech[w] += int(n)
        if cw(w) != w:
            speech[cw(w)] += int(n)
    scale = sum(essay.values()) / max(1, sum(speech.values()))
    counts = collections.Counter(essay)
    for w, n in speech.items():
        counts[w] += n * scale
    return counts


# The cost of a word or of a character standing alone, 10 ln(total / (count
# + 1)) rounded, the count taken by spelling or canonical spelling: the
# segmenter takes, among the splits with the fewest words and single
# characters, the one of least total cost (the most usual words; 步行|街
# rather than 步|行街).
COST_SCALE = 10


def coster(counts, cw):
    """cost_of(key), and the cost of a word or character the list does not
    count (the .def files leave those out and give this default)."""
    total = sum(counts.values())
    cache = {}

    def cost_of(k):
        if k not in cache:
            n = counts.get(k, counts.get(cw(k), 0))
            cache[k] = round(COST_SCALE * math.log(total / (n + 1)))
        return cache[k]
    return cost_of, round(COST_SCALE * math.log(total))


def with_aliases(words, canon):
    """The word list plus aliases spelt with canonical characters, so 因為
    finds rime's 因爲; also the number of aliases dropped as clashes."""
    aliases, clashes = {}, 0
    for w, syls in words.items():
        cw = ''.join(canon.get(c, c) for c in w)
        if cw == w or cw in words:
            continue
        if cw in aliases and aliases[cw] != syls:
            clashes += 1
            continue
        aliases[cw] = syls
    return {**words, **aliases}, len(aliases), clashes


def reader(chars, canon, lex, cost_of, fold=None, alias=None, snext=None):
    """The readings of a run of text with the word list lex, segmented as
    xjyutping.sty and xjyutping-py do: the fewest words, then the fewest
    single characters, then the least total cost; on a full tie the longer
    final word wins.  cost_of(key) is the cost of a word or character.

    With fold (simplified character -> the character it is read as) the run
    is read as its folded spelling.  With alias (simplified mode: canonical
    folded spelling -> (readings, cost)) an alias comes before the word
    list, and the rules snext (see simplified) and SIMP_PREV are used."""
    fold, simp, alias, snext = fold or {}, alias is not None, alias or {}, snext or {}
    longest = collections.defaultdict(int)
    for w in list(lex) + list(alias):
        longest[w[-1]] = max(longest[w[-1]], len(w))

    def read(run):
        base = ''.join(fold.get(c, c) for c in run)
        cr = ''.join(canon.get(c, c) for c in base)

        def find(i, j):
            """The table and key the word run[i:j] is listed under: an alias,
            the folded spelling, its canonical spelling, or as typed."""
            for table, key in ((alias, cr[i:j]), (lex, base[i:j]), (lex, cr[i:j]), (lex, run[i:j])):
                if key in table:
                    return table, key

        cost, back = [(0, 0)] * (len(run) + 1), [1] * (len(run) + 1)
        for i in range(1, len(run) + 1):
            best = (cost[i - 1][0] + 100001, cost[i - 1][1] + cost_of(base[i - 1]))
            for size in range(2, min(i, max(longest[c] for c in (run[i - 1], base[i - 1], cr[i - 1]))) + 1):
                found = find(i - size, i)
                if found:
                    table, key = found
                    here = (cost[i - size][0] + 100000,
                            cost[i - size][1] + (table[key][1] if table is alias else cost_of(key)))
                    if here <= best:
                        best, back[i] = here, size
            cost[i] = best
        out, j = [], len(run)
        while j:
            i = j - back[j]
            if j - i > 1:
                table, key = find(i, j)
                out[:0] = table[key][0] if table is alias else table[key]
            else:
                nxt = (simp and snext.get(cr[i:i + 3])
                       or CURATED_NEXT.get(base[i:i + 3]) or CURATED_NEXT.get(cr[i:i + 3])
                       or simp and snext.get(cr[i:i + 2])
                       or CURATED_NEXT.get(base[i:i + 2]) or CURATED_NEXT.get(cr[i:i + 2])
                       or simp and i and SIMP_PREV.get(cr[i - 1:i + 1])
                       or i > 1 and (CURATED_PREV.get(base[i - 2:i + 1]) or CURATED_PREV.get(cr[i - 2:i + 1]))
                       or i and (CURATED_PREV.get(base[i - 1:i + 1]) or CURATED_PREV.get(cr[i - 1:i + 1]))
                       or not i and CURATED_PREV.get('^' + base[i]))
                out[:0] = [nxt or chars[base[i]][0]]
            j = i
        return out
    return read


def opencc(name):
    """key -> [values] of an OpenCC dictionary."""
    table = {}
    for line in open(ROOT / 'opencc' / name, encoding='utf8'):
        if line.strip() and not line.startswith('#'):
            key, values = line.rstrip('\n').split('\t')
            table[key] = values.split()
    return table


def t2s():
    """OpenCC's conversion of traditional to simplified characters (t2s):
    the longest phrase of TSPhrases, else the character by TSCharacters, the
    first candidate of each."""
    phrases, single = opencc('TSPhrases.txt'), opencc('TSCharacters.txt')
    top = max(map(len, phrases))

    def convert(text):
        out, i = '', 0
        while i < len(text):
            n = next((n for n in range(min(top, len(text) - i), 1, -1)
                      if text[i:i + n] in phrases), 1)
            out += (phrases if n > 1 else single).get(text[i:i + n], [text[i]])[0]
            i += n
        return out
    return convert


def spellings(conv):
    """(simplified, traditional, source) of the phrases of OpenCC's STPhrases
    (its phrases for the characters with several traditional forms) and of
    the words of CC-Canto and CC-CEDICT, simplified by conv (the simplified
    column of CC-Canto has spellings of its own, 啖 for 噉 and 渠 for 佢)."""
    for s, ts in opencc('STPhrases.txt').items():
        yield s, ts[0], 'OpenCC phrase'
    for name in ('CC-CANTO.txt', 'READINGS.txt'):
        for line in open(ROOT / 'jyut-dict/src/dictionaries/cedict/data' / name, encoding='utf8'):
            t = line.split(' ')[0]
            if not line.startswith('#'):
                yield conv(t), t, 'dictionary word'


def simplified(chars, canon, words, cost_of):
    """The data for simplified input: the fold table (simplified character
    -> (the character it is read as, class)), the traditional-only
    characters, the aliases of simplified mode (folded spelling -> (readings,
    cost, source)) and the clashes (see SIMP_TARGETS and SIMP_WORDS)."""
    st = opencc('STCharacters.txt')
    in_words = set(''.join(words))
    fold = {}
    for s, cands in st.items():
        t = SIMP_TARGETS.get(s, cands[0])
        if s not in canon and t != s and t in chars:
            fold[s] = (t, 's' if s in cands or s in in_words else 'a')
    for s in {t for t, _ in fold.values()} & set(fold):     # 苎 folds to 苧, itself a
        fold[s] = (fold[s][0], 's')                         # simplified form (of 薴)
    assert all(s in st for s in SIMP_TARGETS), 'SIMP_TARGETS: not a simplified character'
    assert all(s in chars and s not in st and s not in canon for s in SIMP_EXTRA), 'SIMP_EXTRA'
    fold.update({s: (t, 's') for s, t in SIMP_EXTRA.items()})
    # Traditional-only: OpenCC's t2s always writes another character for it.
    trad = sorted(t for t, ss in opencc('TSCharacters.txt').items()
                  if t not in ss and t in chars and t not in st)

    # Every listed word under the folded form of its simplified spelling.
    target = {s: t for s, (t, _) in fold.items()}
    key = lambda s: ''.join(canon.get(c, c) for c in (target.get(c, c) for c in s))
    conv = t2s()
    groups = collections.defaultdict(dict)      # folded spelling -> {word: simplified spelling}
    for w in words:
        s = conv(w)
        if len(s) == len(w):
            groups[key(s)][w] = s
    # Of the words written so, the most usual one is read; of the shapes of
    # one word (喫飯 and 吃飯), the one of CURATED_WORDS.
    cw = lambda w: ''.join(canon.get(c, c) for c in w)
    win = {k: min(ws, key=lambda w: (len({cw(v) for v in ws}) == 1 and w not in CURATED_WORDS,
                                     cost_of(w), w not in CURATED_WORDS, w != k, w))
           for k, ws in groups.items()}
    for s, w in SIMP_WORDS.items():
        assert w in groups[key(s)], 'SIMP_WORDS: %s is not a spelling of %s' % (s, w)
        win[key(s)] = w
    clashes = sorted(((k, sorted(ws, key=lambda w: (w != win[k], cost_of(w), w)))
                      for k, ws in groups.items() if len({tuple(words[w]) for w in ws}) > 1),
                     key=lambda c: (cost_of(c[1][1]), c[0]))

    # CURATED_NEXT under the folded simplified spelling of its patterns,
    # where that is another one (成隻 is written 成只, and 只 stays 只).
    snext = {key(conv(pat)): jp for pat, jp in CURATED_NEXT.items()
             if key(conv(pat)) not in CURATED_NEXT}
    snext.update(SIMP_NEXT)

    # An alias where simplified mode would read the spelling otherwise, or
    # would not find a usual word (SIMP_USUAL); shortest first, as only
    # shorter aliases change how a spelling is read.
    alias = {}
    trad_read = reader(chars, canon, words, cost_of)
    hand = {key(conv(t)): (conv(t), t, 'hand') for t in SIMP_SPELLINGS}
    extra = {}      # folded spelling -> the most usual (simplified, traditional, source)
    for s, t, src in spellings(conv):
        k = key(s)
        if (len(t) == len(s) > 1 and s not in SIMP_EXCLUDED and k not in groups and k not in hand
                and not (len(t) == 2 and set(t) & set(SIMP_NO_PHRASES))
                and all(c in chars for c in t) and all(target.get(c, c) in chars for c in s)
                and (k not in extra or (cost_of(t), t) < (cost_of(extra[k][1]), extra[k][1]))):
            extra[k] = (s, t, src)
    extra.update(hand)      # SIMP_SPELLINGS come before a listed word written so
    found = lambda k, s: k in words or s in words or ''.join(target.get(c, c) for c in s) in words
    for size in sorted(set(map(len, groups)) | set(map(len, extra))):
        read = reader(chars, canon, words, cost_of, target, dict(alias), snext)
        for k, ws in groups.items():
            if (len(k) == size and k not in hand and not SIMP_EXCLUDED & set(ws.values())
                    and (any(read(s) != words[win[k]] for s in ws.values())
                         or cost_of(win[k]) < SIMP_USUAL and not all(found(k, s) for s in ws.values()))):
                alias[k] = (words[win[k]], cost_of(win[k]), 'listed word')
        # the spellings that are not listed words: read as the data reads
        # their traditional form
        for k, (s, t, src) in extra.items():
            if len(k) == size and read(s) != trad_read(t):
                alias[k] = (trad_read(t), cost_of(t), src)
    # what the lookup relies on (plans/simplified-data-format.md, section 4)
    gone = {s for s, (_, cls) in fold.items() if cls == 'a'}
    assert all(t in chars and t not in gone for t, _ in fold.values())
    assert all(s in chars for s in set(fold) - gone) and not gone & in_words
    assert not set(trad) & set(fold)
    assert all(key(k) == k and len(k) == len(a[0]) > 1 for k, a in alias.items())
    assert all(key(pat) == pat for pat in list(SIMP_PREV) + list(snext))
    return fold, trad, alias, snext, clashes, groups


def pick_default(ch, rime, lshk):
    if ch in CURATED_DEFAULTS:
        return CURATED_DEFAULTS[ch]
    order = lshk.get(ch, [])
    rank = lambda r: order.index(r) if r in order else len(order)
    if rime:
        primary = [r for r, w in rime if w is None]
        if not primary:
            top = max(w for _, w in rime)
            primary = [r for r, w in rime if w == top]
        return min(primary, key=rank)      # stable: ties keep rime order
    return order[0]


def main():
    global ROOT
    import argparse
    ap = argparse.ArgumentParser(description='Generate the xjyutping data files.')
    ap.add_argument('--sources', type=pathlib.Path, default=ROOT,
                    help='directory holding the source folders (default: %(default)s)')
    ap.add_argument('--py-data', type=pathlib.Path, default=None,
                    help='data directory of the Python package (default: %s, '
                         'skipped if that package is not there)' % PY_DATA)
    args = ap.parse_args()
    ROOT = args.sources.resolve()
    py_data = args.py_data or (PY_DATA if PY_DATA.parent.is_dir() else None)

    lshk = load_lshk()
    rime = load_rime_chars()
    rows = [(r[0], respell(r[0], r[1].split())) for r in
            rime_rows(ROOT / 'rime-cantonese/jyut6ping3.words.dict.yaml')]
    freq = collections.Counter(c for w, _ in rows for c in w)
    canon = load_variants(freq)

    chars = {}      # char -> (default, other readings, flag as polyphone?)
    known = {}      # char -> every reading a source gives it
    for ch in sorted(set(lshk) | set(rime) | set(canon)):
        r = rime.get(ch) or rime.get(canon.get(ch, ''))
        l = lshk.get(ch) or lshk.get(canon.get(ch, ''), [])
        if not r and not l:
            continue
        default = pick_default(ch, r, {ch: l})
        if r:   # rime weights: none = primary, 5% common, 3% uncommon, 0% rare
            weight = {jp: 100 if w is None else w for jp, w in r}
        else:
            weight = {jp: 100 for jp in l}
        others = sorted((jp for jp, w in weight.items() if w >= 3 and jp != default),
                        key=lambda jp: l.index(jp) if jp in l else len(l))
        # A changed tone (人 jan4 -> jan2, 姨 ji4 -> ji1) belongs to words,
        # so it alone does not make a character ambiguous.
        changed = lambda jp: (jp[:-1] == default[:-1] and jp[-1] in '12'
                              and default[-1] not in '12')
        flag = any(weight[jp] >= 5 and not (changed(jp) and weight[jp] < weight.get(default, 100))
                   for jp in others)
        chars[ch] = (default, others, flag)
        known[ch] = set(weight) | set(l)

    # Characters LSHK and rime lack, from the first book that has them: its
    # first reading not labelled as incorrect, old or rare.  Compatibility
    # ideographs (the same characters as unified ones) are left out.
    from_books = collections.Counter()
    for name in BOOKS:
        for ch, rs in sorted(load_book(ROOT / 'cantonese-books-data' / name).items()):
            rs = [(jp, label) for jp, label in rs if SYL.match(jp)]
            if (ch in chars or not rs or not is_han(ch)
                    or unicodedata.normalize('NFC', ch) != ch):
                continue
            good = [jp for jp, label in rs if not any(x in label for x in NOT_DEFAULT)]
            default = (good or [rs[0][0]])[0]
            others = [jp for jp in dict.fromkeys(good) if jp != default]
            chars[ch] = (default, others, bool(others))
            known[ch] = {jp for jp, _ in rs}
            from_books[name.split('/')[0]] += 1
    chars = dict(sorted(chars.items()))

    # --- words -----------------------------------------------------------
    entries = collections.defaultdict(list)
    usage = collections.defaultdict(collections.Counter)
    for word, syls in rows:
        if (len(word) < 2 or len(syls) != len(word)
                or not all(c in chars for c in word)
                or not all(SYL.match(s) for s in syls)):
            continue
        if syls not in entries[word]:
            entries[word].append(syls)
        for c, s in zip(word, syls):
            usage[c][s] += 1

    def score(word, syls):          # how usual each syllable is for its char
        return sum(math.log(usage[c][s] + 1) for c, s in zip(word, syls))

    words = {w: max(rs, key=lambda s: score(w, s)) for w, rs in entries.items()}

    # Where rime gives a word several readings, ToJyutping's choice wins: it
    # follows Hong Kong usage (公園 gung1 jyun2, 郵局 jau4 guk2, 請假 ceng2).
    # Tested on the Hong Kong Cantonese Corpus (see CHANGELOG.md, Part II,
    # Section 9), taking its other readings too gained nothing.
    tojyutping = load_tojyutping(freq)
    overridden = 0
    for w, (syls,) in tojyutping.items():
        if w in words and w not in CURATED_WORDS and syls != words[w] and syls in entries[w]:
            words[w] = syls
            overridden += 1
    for w, jp in CURATED_WORDS.items():
        assert len(jp.split()) == len(w) and all(SYL.match(x) for x in jp.split()), w
        words[w] = jp.split()
    dupes = sum(1 for rs in entries.values() if len(rs) > 1)

    def adverbs(ws):    # The adverb suffix 地 (慢慢地, 麻麻地) is often written 哋.
        for w, syls in list(ws.items()):
            if w.endswith('地') and syls[-1] == 'dei2':
                words.setdefault(w[:-1] + '哋', syls)
    adverbs(words)

    # Words of words.hk, CC-Canto, the CC-CEDICT readings and ToJyutping that
    # the list (by raw or canonical spelling) does not have.  A reading is
    # taken if
    #  - each syllable is a reading LSHK, rime or the book gives its
    #    character, or a changed tone of one (tone 1 or 2);
    #  - it keeps a reading rime gives to every word and every pair of
    #    characters of the list inside it (rime stays authoritative);
    #  - it does not change the reading of a final particle (你好嗎 maa1);
    #  - for two characters AB: no word of the list ends in A with another
    #    reading, as a tie goes to the later word (屋企|住 -> 屋|企住).
    # words.hk and then CC-Canto, the Cantonese dictionaries, win over the
    # readings of Mandarin words and ToJyutping comes last; then the most usual syllables.
    cedict = ROOT / 'jyut-dict/src/dictionaries/cedict/data'
    sources = {'words.hk': load_wordshk(set(''.join(words))),
               'CC-Canto': load_cedict(cedict / 'CC-CANTO.txt'),
               'CC-CEDICT readings': load_cedict(cedict / 'READINGS.txt')}
    sources['ToJyutping'] = tojyutping
    cw = lambda w: ''.join(canon.get(c, c) for c in w)
    listed = {w: entries[w] if w in entries and w not in CURATED_WORDS else [s]
              for w, s in words.items()}
    listed = {**{cw(w): rs for w, rs in listed.items()}, **listed}
    pairs = collections.defaultdict(set)    # two characters -> readings in the list
    ends = collections.defaultdict(set)     # char -> readings ending a word of the list
    for w, rs in listed.items():
        for s in rs:
            ends[w[-1]].add(s[-1])
            for i in range(len(w) - 1):
                pairs[w[i:i + 2]].add((s[i], s[i + 1]))

    def problem(w, syls):
        """Why the reading syls of the new word w is not taken, or None."""
        if len(syls) != len(w) or not all(
                SYL.match(s) and (s in known[c] or s[-1] in '12' and
                                  any(k[:-1] == s[:-1] for k in known[c]))
                for c, s in zip(w, syls)):
            return 'unknown readings'
        if not all(syls[i:j] in listed.get(w[i:j], listed.get(cw(w[i:j]), [syls[i:j]]))
                   for i in range(len(w)) for j in range(i + 2, len(w) + 1)):
            return 'a word inside read otherwise'
        if not all(tuple(syls[i:i + 2]) in pairs.get(cw(w[i:i + 2]), {tuple(syls[i:i + 2])})
                   for i in range(len(w) - 1)):
            return 'two characters read otherwise'
        if w[-1] in PARTICLES and syls[-1] != chars[w[-1]][0]:
            return 'final particle'
        if len(w) == 2 and ends[cw(w[0])] - {syls[0]}:
            return 'first character ends a word read otherwise'
        return None

    rejected = collections.Counter()
    new = {}        # word -> (reading, source)
    for w in sorted(set().union(*sources.values())):
        if len(w) < 2 or w in listed or cw(w) in listed:
            continue
        if w in EXCLUDED_WORDS:
            rejected['excluded by hand'] += 1
            continue
        if not all(c in chars for c in w):
            rejected['characters outside the table'] += 1
            continue
        why = {(name, tuple(s)): problem(w, s) for name, src in sources.items()
               for s in src.get(w, [])}
        ok = [(name, list(s)) for (name, s), p in why.items() if not p]
        if not ok:
            rejected[next(iter(why.values()))] += 1
            continue
        name = ok[0][0]
        new[w] = (max((s for n, s in ok if n == name), key=lambda s: score(w, s)), name)

    # Only the words that change a reading: shortest first (only shorter
    # words can change how a word is read), add those that the list, with
    # the shorter words added, reads otherwise.
    cost_of, unknown_cost = coster(load_counts(cw), cw)
    added = {}
    for size in sorted({len(w) for w in new}):
        read = reader(chars, canon, with_aliases({**words, **added}, canon)[0], cost_of)
        added.update({w: s for w, (s, _) in new.items() if len(w) == size and read(w) != s})
    rejected['read so already'] = len(new) - len(added)
    words.update(added)
    adverbs(added)
    from_cedict = collections.Counter(new[w][1] for w in added)

    # AA地: the second A takes the high rising tone unless it is tone 1 or 2,
    # and 地 (哋) is dei2 (words.hk; the sources have 凍凍地 dung3 dung3).
    for a in AA_DEI:
        r = AA_DEI_READING.get(a, chars[a][0])
        words.setdefault(a + a + '地', [r, r, 'dei2'])
    adverbs(words)
    for w, syls in words.items():
        if len(w) == 3 and w[0] == w[1] and w[2] in '地哋':
            a = AA_DEI_READING.get(w[0], syls[0])
            words[w] = [a, a if a[-1] in '12' else a[:-1] + '2', 'dei2']

    allwords, n_aliases, clashes = with_aliases(words, canon)

    longest = collections.defaultdict(int)  # final char -> longest word
    for w in allwords:
        longest[w[-1]] = max(longest[w[-1]], len(w))

    # --- simplified input ------------------------------------------------
    fold, trad_only, simp_alias, simp_next, simp_clashes, spelt = simplified(chars, canon, allwords, cost_of)
    # A class-a character is read as the one it folds to in every mode, so
    # its own entry leaves the character table.
    gone = {s for s, (_, cls) in fold.items() if cls == 'a'}
    simp_longest = collections.defaultdict(int)     # only where an alias is longer
    for k in simp_alias:
        if len(k) > longest.get(k[-1], 0):
            simp_longest[k[-1]] = max(simp_longest[k[-1]], len(k))

    # --- output ----------------------------------------------------------
    header = [
        '%% Generated by tools/build-data.py -- do not edit.',
        '%% Distributed under CC BY-SA 4.0 (it adapts CC BY-SA material);',
        '%% see README.md for the sources and their authors.',
        '%% Sources: LSHK Jyutping table (CC BY 4.0),',
        '%%          rime-cantonese jyut6ping3 dictionaries (CC BY 4.0),',
        '%%          OpenCC HK/TW variant tables (Apache-2.0),',
        '%%          ToJyutping word list (CanCLID, BSD-2-Clause),',
        '%%          words.hk word list (public domain),',
    ]
    with open(REPO / 'xjyutping-chars.def', 'w', encoding='utf8') as f:
        f.write('\n'.join(header) + '\n%%          cantonese-books-data readings of '
                'characters (no licence stated).\n')
        f.write('\\ProvidesFile{xjyutping-chars.def}[%s xjyutping character data]\n' % VERSION)
        for ch, (default, others, flag) in chars.items():
            if ch in gone:
                continue
            if flag:        # polyphone: default, then the other readings
                f.write('\\xjp@M %s%s %s;\n' % (ch, default, ' '.join(others)))
            else:
                f.write('\\xjp@C %s%s;\n' % (ch, default))
        for v, s in sorted(canon.items()):
            if v in chars:
                f.write('\\xjp@V %s%s;\n' % (v, s))
        for ch, jp in CURATED_FINALS.items():
            f.write('\\xjp@F %s%s;\n' % (ch, jp))
        for pat, jp in sorted(CURATED_NEXT.items()):
            f.write('\\xjp@N %s=%s;\n' % (pat, jp))
        for pat, jp in sorted(CURATED_PREV.items()):
            f.write('\\xjp@P %s=%s;\n' % (pat, jp))
        f.write('\\xjp@D %d;\n' % unknown_cost)
        for ch in chars:
            if cost_of(ch) != unknown_cost and ch not in gone:
                f.write('\\xjp@K %s=%d;\n' % (ch, cost_of(ch)))
    with open(REPO / 'xjyutping-words.def', 'w', encoding='utf8') as f:
        f.write('\n'.join(header) + '\n%%          CC-Canto and CC-CEDICT Cantonese readings '
                '(CC BY-SA 3.0).\n')
        f.write('\\ProvidesFile{xjyutping-words.def}[%s xjyutping word data]\n' % VERSION)
        for w in sorted(allwords):
            f.write('\\xjp@W %s=%s;\n' % (w, ' '.join(allwords[w])))
        for w in sorted(allwords):
            if cost_of(w) != unknown_cost:
                f.write('\\xjp@K %s=%d;\n' % (w, cost_of(w)))
        for c in sorted(longest):
            f.write('\\xjp@E %s%d;\n' % (c, longest[c]))

    # The data for simplified input, in a file of its own: the first part
    # (up to \xjp@SQ) is needed in every script mode, the rest only when a
    # text may be simplified.
    folds = sorted(fold.items())
    # Kangxi radicals and compatibility ideographs stand for other characters
    # (the Python package works these out itself).
    compat = [(c, t) for r in COMPAT for c in map(chr, r)
              for t in [unicodedata.normalize('NFKC', c)] if t != c and (t in chars or t in fold)]
    with open(REPO / 'xjyutping-simp.def', 'w', encoding='utf8') as f:
        f.write('\n'.join(header[:3]) + '\n%% Sources: OpenCC character and phrase tables '
                '(Apache-2.0), and the\n%%          sources of xjyutping-words.def.\n')
        f.write('\\ProvidesFile{xjyutping-simp.def}[%s xjyutping simplified-input data]\n' % VERSION)
        for s, (t, cls) in folds:
            if cls == 'a':
                f.write('\\xjp@SA %s%s;\n' % (s, t))
        for c, t in compat:
            f.write('\\xjp@SR %s%s;\n' % (c, t))
        f.write('\\xjp@SQ;\n')
        for s, (t, cls) in folds:
            if cls == 's':
                f.write('\\xjp@SS %s%s;\n' % (s, t))
        for i in range(0, len(trad_only), 40):
            f.write('\\xjp@ST %s;\n' % ''.join(trad_only[i:i + 40]))
        for k, (syls, cost, _) in sorted(simp_alias.items()):
            f.write('\\xjp@SW %s=%d,%s;\n' % (k, cost, ' '.join(syls)))
        for pat, jp in sorted(SIMP_PREV.items()):
            f.write('\\xjp@SP %s=%s;\n' % (pat, jp))
        for pat, jp in sorted(simp_next.items()):
            f.write('\\xjp@SN %s=%s;\n' % (pat, jp))
        for c in sorted(simp_longest):
            f.write('\\xjp@SE %s%d;\n' % (c, simp_longest[c]))
    # The simplified spellings shared by words with different readings, for
    # review: the folded spelling, then each word (the one taken first) with
    # its simplified spelling, reading and cost; the most usual losers first.
    with open(REPO / 'tools' / 'simplified-clashes.tsv', 'w', encoding='utf8') as f:
        for k, ws in simp_clashes:
            f.write('\t'.join([k] + ['%s %s %s %d' % (w, spelt[k][w], ' '.join(allwords[w]), cost_of(w))
                                     for w in ws]) + '\n')

    # The same tables for the Python package (it derives the longest-word
    # bound from words.tsv itself).
    if py_data:
        py_data.mkdir(parents=True, exist_ok=True)

        def tsv(name, rows):
            with open(py_data / name, 'w', encoding='utf8', newline='\n') as f:
                f.writelines('\t'.join(row) + '\n' for row in rows)
        tsv('chars.tsv', ((ch, d, ' '.join(o), '1' if fl else '0', str(cost_of(ch)))
                          for ch, (d, o, fl) in chars.items() if ch not in gone))
        tsv('finals.tsv', CURATED_FINALS.items())
        # the readers look at the character and at most two after it
        assert all(len(pat) <= 3 for pat in list(CURATED_NEXT) + list(simp_next)), 'next rule too long'
        tsv('next.tsv', sorted(CURATED_NEXT.items()))
        assert all(1 < len(pat) <= 3 for pat in CURATED_PREV), 'prev rule too long'
        tsv('prev.tsv', sorted(CURATED_PREV.items()))
        tsv('variants.tsv', ((v, s) for v, s in sorted(canon.items()) if v in chars))
        tsv('words.tsv', ((w, ' '.join(allwords[w]), str(cost_of(w))) for w in sorted(allwords)))
        tsv('simp.tsv', ((s, t, cls) for s, (t, cls) in folds))
        tsv('trad.tsv', ((t,) for t in trad_only))
        tsv('simp_words.tsv', ((k, ' '.join(syls), str(cost))
                               for k, (syls, cost, _) in sorted(simp_alias.items())))
        tsv('simp_prev.tsv', sorted(SIMP_PREV.items()))
        tsv('simp_next.tsv', sorted(simp_next.items()))
    else:
        print('Python data skipped: %s not found' % PY_DATA.parent, file=sys.stderr)

    print('chars %d (polyphonic %d), variants %d, words %d (+%d aliases, '
          '%d alias clashes, %d words with several readings)' % (
              len(chars), sum(f for _, _, f in chars.values()), len(canon),
              len(words), n_aliases, clashes, dupes), file=sys.stderr)
    print('chars added from cantonese-books-data: %d (%s)' % (
        sum(from_books.values()), ', '.join('%s %d' % kv for kv in from_books.items())),
        file=sys.stderr)
    print('ToJyutping readings taken for words of the list: %d' % overridden, file=sys.stderr)
    print('words added from jyut-dict and ToJyutping: %d (%s); not added: %s' % (
        len(added), ', '.join('%s %d' % kv for kv in sorted(from_cedict.items())),
        ', '.join('%d %s' % (n, why) for why, n in rejected.most_common())), file=sys.stderr)
    kinds = collections.Counter(src for _, _, src in simp_alias.values())
    print('simplified: fold table %d (always %d, simplified mode only %d), traditional-only '
          'characters %d, aliases %d (%s), rules %d by the character before and %d by those '
          'after, clashes %d; character entries removed %d' % (
              len(fold), sum(cls == 'a' for _, cls in fold.values()),
              sum(cls == 's' for _, cls in fold.values()), len(trad_only), len(simp_alias),
              ', '.join('%s %d' % kv for kv in sorted(kinds.items())), len(SIMP_PREV),
              len(simp_next), len(simp_clashes), len(gone & set(chars))), file=sys.stderr)


if __name__ == '__main__':
    main()
