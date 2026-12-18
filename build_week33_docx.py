#!/usr/bin/env python3
"""参考实现：以第32期周报为模板重建周报 docx（2026-12-16 实测通过）。

机制要点（后续各期可复用，替换 NEI/XIAO 内容即可）：
1. 以上一期 docx 为模板打开，保留版式/字体/样式；
2. 期号、日期、周期在 run 级替换；若被拆散到多个 run 导致替换失败，整段重写兜底；
3. 删除"校内舆情风险"之后的全部段落，用"二级标题"“公文正文”样本段的
   deepcopy 追加新条目（保留原格式）；
4. "二、校外舆情风险"段直接 deepcopy 原段元素复用。

下方 NEI/XIAO 内容为 2026-12-09~12-16 那期专用示例。
"""
import copy
import re
import shutil
from docx import Document

TEMPLATE = "/Volumes/Richard工作/文档/网络工作室文档/舆情/2026舆情/舆情周报（2026年第32期  总第72期 12月7日至12月13日.docx"
OLD_REPORT = "舆情周报（2026年第　期　总第　期　12月9日至12月16日）.docx"  # 取旧的校外段落原文
OUT = "舆情周报（2026年第33期  总第73期 12月9日至12月16日）.docx"

# ---------- 1. 从旧报告提取校外三条的完整原文 ----------
old = Document(OLD_REPORT)
old_off = []
grab = False
for p in old.paragraphs:
    t = p.text.strip()
    if t.startswith("二、校外"):
        grab = True
        continue
    if grab and t:
        if not re.match(r"^（[一二三四五六]）", t):  # 跳过小标题，只留正文
            old_off.append(t)
assert len(old_off) >= 6, f"旧校外段落不足: {len(old_off)}"
# old_off: [消费税正文, 消费税研判, 犯罪心理正文, 犯罪心理研判, 利好正文, 利好研判]
xs_body1, xs_yj = old_off[0], old_off[1]
fz_body, fz_yj = old_off[2], old_off[3]
lh_body, lh_yj = old_off[4], old_off[5]

# ---------- 2. 新内容 ----------
NEI = [  # (标题, [正文段落...])
    ("（一）自习空间噪音纠纷两日发酵，引发校园礼仪讨论", [
        "12月13日晚，狐友有用户发帖质问同自习座位（编号3c050）的男生“吸溜咖啡、搅动冰块发出噪音”，当日获评论166条；14日当事人发帖回应，承认杯具噪音影响对方，同时指出对方此前未当面提醒、首次沟通即为措辞冒犯的传话纸条，其后又遭指名道姓“人肉”，该帖获评论177条。两帖合计评论超340条，约占本周狐友圈子评论总量（21972条）的1.6%，为本周校内社区最大单一事件（本周狐友共采集帖子5220条）。评论区呈三派分化：最高赞（192赞）支持“对不文明行为应大胆劝阻而非一味回避”；另一最高赞（192赞）借《甄嬛传》台词评纸条措辞“七分真三分假”；亦有网友视为“小题大做”，并衍生出对期末周社区文化的调侃。",
        "研判建议：该事件属学习空间噪音边界摩擦，暂无事实争议，未升级为相互攻击。建议图书馆及自习空间管理方以此为契机推行“口头提醒＋音量分区”柔性机制，明确静音区域噪音处置边界；校方层面暂不发声，重点监测截图被搬运至微博、小红书二次加工的情况。结合上期周报（第32期）“室友姐”帖事件，匿名社区微摩擦属近期高发点火点，建议将“自习空间礼仪”纳入下周重点监测。",
    ]),
    ("（二）期末周情绪帖集中发布，两则高互动帖提示心理支持需加强", [
        "期末周狐友圈子情绪性表达明显增多。12日有用户发帖称失联一个半月的高中好友已离世，帖文获评论204条，评论区高赞安慰集中（“想带着你那一份好好活下去”获124赞），发帖人自述次日即将参加大学英语六级考试，哀思与备考压力叠加；15日有西北籍学生发帖《在这里的第一个冬天，和我想象的一点都不一样》，倾诉理想主义与优绩追求的拉扯，获评论177条，评论区以高质量共情为主。另有“期末周发现对象出轨”（98条评论）、“何时开始考研备考”（129条评论）等帖互动较高。本周情绪焦虑类帖文共122条、合计评论788条，“焦虑、孤独、迷茫”构成本周校内情绪主基调。",
        "研判建议：建议心理健康中心与辅导员队伍在考试季关注集中发布负面情绪的账号，对持续低落信号者适度跟进；期末节点可推送“考试周心理调适”“生命教育”类轻量内容；对高共情互动帖宜温和回应，不宜大叙事介入。",
    ]),
    ("（三）民生旧题持续发酵：供暖、自习座位与吸烟区", [
        "本周狐友圈子中，上期周报已反映的民生问题继续发酵。供暖方面，15日有学生发起“集中投诉供暖”帖，反映“不管宿舍楼还是教学楼都冷”，维修方“东西挡住散热”的答复未被认可，本周供暖相关帖文15条。自习座位方面，有声自习室规则争议（标注有声仍被劝阻出声）、静音仓被占导致录音困难、图书馆“静音区与有声区分区”呼吁等讨论持续，本周图书馆与自习相关帖文206条、评论923条。吸烟区方面，吸烟柱去留讨论延续（本周吸烟相关帖文24条、评论354条），并衍生出一帖对某学生权益类账号工作方式的质疑（149条评论），评论区就是否“真办事”分裂，最高赞（156赞）持肯定态度，吸烟柱议题为引信。",
        "研判建议：建议后勤部门通报供暖分区调节进展，将报修结果反馈至楼栋；对有声自习室、静音仓的定位、预约与音量规则给出统一说明；吸烟区议题建议由主管部门阶段性回应，避免政策讨论演变为作风评判。",
    ]),
]

XIAO = [  # 校外：标题+段落列表
    ("（一）我校专家解读消费税新政获媒体集中引用", [xs_body1, xs_yj]),
    ("（二）《犯罪心理学》公开课切片引发性别议题讨论", [fz_body, fz_yj]),
    ("（三）小红书考研季内容密集，答题卡与住宿条件为最高频咨询点", [
        "本周小红书“中国政法大学”检索笔记40条，几乎全部为考研备考与校园生活内容：《法理学考研考前一周救命重点》获183赞、170藏；《今年法大答题纸又又又有变化，全国唯一》获108赞、21条评论，评论区集中询问书写规则；择校经验帖获24赞、28条评论，评论几乎全部指向宿舍条件（独立卫浴、漏水、专硕有无宿舍）。",
        "研判建议：建议研工部门与学工队伍就2027年答题卡版式、学硕专硕住宿安排形成统一口径，用于择校咨询与复试答疑；针对“备考启动时间”“生活成本”等高频咨询点，官方账号可提前推送定向答疑，压缩信息缺口。",
    ]),
    ("（四）就业与平台类利好信息持续释放", [lh_body, lh_yj]),
]

# ---------- 3. 以第32期为模板重建 ----------
doc = Document(TEMPLATE)
paras = doc.paragraphs

# 3.1 替换期号/日期/周期（run 级替换，保留格式）
repl = [("第32期", "第33期"), ("总第72期", "总第73期"),
        ("2026年12月13日", "2026年12月16日"),
        ("（2026年12月7日至12月13日）", "（2026年12月9日至12月16日）")]
for p in paras:
    full = p.text
    hit = any(a in full for a, _ in repl)
    if not hit:
        continue
    for r in p.runs:
        for a, b in repl:
            if a in r.text:
                r.text = r.text.replace(a, b)
    # run 级替换后若旧串仍存在（被拆散在多个 run），整段重写
    if any(a in p.text for a, _ in repl):
        new_full = full
        for a, b in repl:
            new_full = new_full.replace(a, b)
        runs = p.runs
        if runs:
            runs[0].text = new_full
            for r in runs[1:]:
                r.text = ""

# 3.2 取样式样本与"二、校外"段
h2_sample = body_sample = None
校外_el = None
idx_nei = None
for i, p in enumerate(paras):
    t = p.text.strip()
    if p.style.name == "二级标题" and h2_sample is None and t.startswith("（一）"):
        h2_sample = p
    if p.style.name == "公文正文" and body_sample is None:
        body_sample = p
    if t == "二、校外舆情风险":
        校外_el = copy.deepcopy(p._element)
    if t == "校内舆情风险":
        idx_nei = i
assert h2_sample is not None and body_sample is not None and 校外_el is not None and idx_nei is not None

# 3.3 删除"校内舆情风险"之后的所有段落
for p in paras[idx_nei + 1:]:
    p._element.getparent().remove(p._element)

# 3.4 追加新段落
from docx.oxml.ns import qn
body = doc.element.body
sectPr = body.find(qn("w:sectPr"))

def append(sample_p, text):
    el = copy.deepcopy(sample_p._element)
    runs = el.findall(qn("w:r"))
    if not runs:
        raise RuntimeError("样本段无 run")
    first = runs[0]
    for r in runs[1:]:
        el.remove(r)
    ts = first.findall(qn("w:t"))
    for t in ts[1:]:
        first.remove(t)
    if ts:
        ts[0].text = text
        ts[0].set(qn("xml:space"), "preserve")
    else:
        t = first.makeelement(qn("w:t"), {})
        t.text = text
        first.append(t)
    if sectPr is not None:
        sectPr.addprevious(el)
    else:
        body.append(el)

for title, bodies in NEI:
    append(h2_sample, title)
    for b in bodies:
        append(body_sample, b)
el = copy.deepcopy(校外_el)
if sectPr is not None:
    sectPr.addprevious(el)
else:
    body.append(el)
for title, bodies in XIAO:
    append(h2_sample, title)
    for b in bodies:
        append(body_sample, b)

doc.save(OUT)
print("saved:", OUT)

# ---------- 4. 校验 ----------
d2 = Document(OUT)
print("段数:", len(d2.paragraphs))
for p in d2.paragraphs:
    t = p.text.strip()
    if t:
        print(f"[{p.style.name}] {t[:52]}")