"""Build a searchable PDF handbook from the released resource schema and actual template files."""
import argparse
import html
import json
from pathlib import Path
import re
import tempfile
import shutil
import subprocess

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame, PageTemplate,
    Paragraph, Spacer, PageBreak, NextPageTemplate, LongTable, TableStyle, KeepTogether)
from fonts import embed_cjk
from code_highlight import highlight_lines
from reportlab.lib.utils import ImageReader
from PIL import Image, ImageDraw, ImageFont
import io

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
W, H = A4
M = 37
WIDTH = W - 2*M
HEIGHT = H - 2*M
# Source pages have their own compact, text-only frame.
SOURCE_MARGIN = 10 * 72 / 25.4
SOURCE_WIDTH = W - 2*SOURCE_MARGIN
SOURCE_HEIGHT = H - 2*SOURCE_MARGIN
SOURCE_SIZE = 5.0
SOURCE_LEADING = 1.1
INK = colors.HexColor("#25313e")
MUTED = colors.HexColor("#566575")
BLUE = colors.HexColor("#245f87")
RULE = colors.HexColor("#d6dee4")
PALE = colors.HexColor("#f2f5f7")
DESIGN=json.loads((HERE/"design.json").read_text(encoding="utf-8"))
HEADING={k:colors.HexColor(v) for k,v in DESIGN["headingColors"].items()}

# Ordered rules applied to existing tags; no per-entry catalog to maintain.
GROUPS = [
    ("高精度计算", ("大整数",)),
    ("复数", ("复数",)),
    ("日期与时刻", ("日期", "时刻")),
    ("结构体", ("结构体",)),
    ("字符串", ("字符串",)),
    ("输入与输出", ("输入", "输出")),
    ("数组", ("数组",)),
    ("枚举与二分", ("枚举", "二分")),
    ("位运算", ("位",)),
    ("整数", ("整数",)),
    ("浮点数", ("浮点数",)),
    ("其他", ("数值", "数学计算", "转换", "构造", "修改", "排序", "查找", "统计", "区间", "判断")),
]
QUICK = [
    ("数据类型与常量", "types", ["integers", "floating", "literals"]),
    ("格式化输入输出", "io", ["io_objects", "formatted_io", "format_basic", "format_variations"]),
    ("数学函数", "math", ["math_common", "integer_abs"]),
    ("字符串操作", "strings", ["strings"]),
    ("其他常用操作（文件、内存）", "other", ["file_io", "file_modes", "allocation", "memory_ops"]),
]
TABLE_TITLES = dict(integers="整数类型", floating="浮点类型", literals="常量与字面量",
    io_objects="常用对象与标记", formatted_io="格式化输入输出函数",
    format_basic="基础格式速查", format_variations="常用格式变化",
    math_common="常用数学函数", integer_abs="整数绝对值", strings="字符串函数",
    file_io="文件操作", file_modes="文件打开模式", allocation="分配与释放", memory_ops="内存操作")
SOURCE_NAMES = ("main.c", "kit/exam.h", "kit/assemble.c", "kit/observe.c")
GUIDE_HEADINGS = {
    "像标准库一样使用板子":"guide-principle", "准备文件":"guide-prepare",
    "编写与提交":"guide-write", "自动插入调试语句":"guide-observe",
    "观察标记速查":"guide-observe-advanced", "使用约定":"guide-conventions",
}
DEFAULT_TABLE={"columns":["类型","默认观察方式"],"rows":[
    ["数值、字符","变量的值"],["字符串","字符串内容"],["一维数组","前 10 项"],
    ["二维数组","左上角 5 × 5 项"],["指针","指向的数据"],["结构体","各成员的值"],
    ["结构体数组","前 5 项"]]}
OBSERVE_TABLE = {
    "columns": ["标记", "观察方式"],
    "rows": [
        ["// @obs", "默认观察；按声明识别类型"],
        ["// @obs n", "观察前 n 个元素（数组或指针）"],
        ["// @obs n m", "观察二维数组前 n 行 m 列"],
        ["// @obs : id score", "仅观察指定结构体成员"],
        ["// @obs n : id score", "观察前 n 个结构体的指定成员"],
    ],
}

def groups(entries):
    result = {label: [] for label, _ in GROUPS}
    for e in entries:
        group = next((label for label, tags in GROUPS if set(tags) & set(e["tags"])), None)
        if group is None: raise ValueError("Unclassified entry " + e["id"])
        result[group].append(e)
    return [(k, v) for k,v in result.items() if v]

def escape(s):
    return html.escape(str(s))

def code_markup(s, preserve_spaces=False):
    return "<font name='Code'>"+"<br/>".join(highlight_lines(s,DESIGN["codeColors"]))+"</font>"

def inline(s):
    # Only interpret math/markup outside literal code.
    parts=re.split(r"(\x60[^\x60]+\x60|\*\*[^*]+\*\*)",str(s))
    def plain(value):
        value=escape(value.replace(r"\pm","±").replace(r"\times","×").replace("$",""))
        return re.sub(r"\^\{([^}]+)\}",r"<super>\1</super>",value)
    return "".join(code_markup(part[1:-1]) if part.startswith("\x60") and part.endswith("\x60")
        else "<b>"+plain(part[2:-2])+"</b>" if part.startswith("**") and part.endswith("**")
        else plain(part) for part in parts).replace("\n","<br/>")

def style(name, size, leading, **kwargs):
    return ParagraphStyle(name, fontName=kwargs.pop("fontName","CJK"), fontSize=size, leading=leading,
        textColor=kwargs.pop("textColor",INK), wordWrap=kwargs.pop("wordWrap","CJK"), **kwargs)

class Heading(Paragraph):
    def __init__(self, title, key, level=0):
        kind="entry" if key.startswith("entry-") or key.startswith("table-") else "category" if level or key.startswith("group-") else "chapter"
        size={"chapter":16,"category":13,"entry":11}[kind]
        super().__init__(escape(title), style("heading",size,size+4,fontName="CJKBold",textColor=HEADING[kind],spaceBefore=9,spaceAfter=5,keepWithNext=True))
        self.kind=kind
        self.key, self.title, self.level = key, title, level
    def draw(self):
        self.canv.bookmarkHorizontal(self.key, 0, self.height)
        if self.kind=="chapter":self.canv.addOutlineEntry(self.title,self.key,0)
        else:self.canv.addOutlineEntry(self.title,self.key,1)
        if self.key.startswith("entry-"):
            self.canv.setStrokeColor(RULE);self.canv.line(0,self.height+3,self.width,self.height+3)
        super().draw()

def p(s, small=False):
    return Paragraph(inline(s),style("body",9 if small else 10.5,12.5 if small else 15,spaceAfter=4))

def code(s, terminal=False, compact=False):
    # One compact searchable code block per 12 lines; no orphaned short examples.
    lines=s.expandtabs(4).splitlines()
    highlighted=highlight_lines(s.expandtabs(4),DESIGN["codeColors"]) if not terminal else [escape(l).replace(" ","&#160;") for l in lines]
    result=[]
    for i in range(0,len(lines),12):
        markup="<br/>".join(line or "&#160;" for line in highlighted[i:i+12])
        result.append(Paragraph(markup,ParagraphStyle("code",fontName="Code",fontSize=8,
            leading=9.3 if compact else 10.7,textColor=colors.white if terminal else INK,backColor=colors.HexColor("#25313e") if terminal else PALE,borderPadding=4,leftIndent=4,
            rightIndent=4,spaceBefore=3,spaceAfter=4,splitLongWords=True,
            allowWidows=0,allowOrphans=0)))
    return result

def example_block(label, text, note=None):
    heading=p(label,True);heading.keepWithNext=True
    blocks=code(text)
    if not blocks: return [p(label,True)]
    result=[KeepTogether([heading,blocks[0]]),*blocks[1:]]
    if note:result.append(p(note,True))
    return result

def demos(template):
    """Compile both examples and use exact generated source/output."""
    cc=shutil.which("gcc") or shutil.which("cc")
    if not cc:raise RuntimeError("C compiler required for handbook examples")
    assemble='''#include "kit/exam.h"

int main(void) {
    int a[] = {3, 1, 2};
    swap_ints(a, 0, 1);
    printf("%d %d %d\\n", a[0], a[1], a[2]);
    return 0;
}
'''
    observe='''#include "kit/exam.h"
int main(void) {
    int sum = 0; // @obs
    for (int i=1; i<=3; ++i) {
        // 累加
        sum += i;
    }
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        shutil.copytree(template,folder,dirs_exist_ok=True)
        def run(*args):
            return subprocess.run(args,cwd=folder,check=True,capture_output=True,text=True)
        for tool in ("assemble","observe"):
            run(cc,"-std=c99","kit/"+tool+".c","-o","kit/"+tool+".exe","-lm")
        (folder/"main.c").write_text(assemble,encoding="utf-8")
        run(str(folder/"kit/assemble.exe"))
        submit=(folder/"output/submit.c").read_text(encoding="utf-8")
        run(cc,"-std=c99","output/submit.c","-o","output/submit.exe","-lm")
        assert run(str(folder/"output/submit.exe")).stdout=="1 3 2\n"
        # Only remove blank lines, not code, to fit the full assembled example.
        submit="\n".join(l.rstrip() for l in submit.splitlines() if l.strip())
        (folder/"main.c").write_text(observe,encoding="utf-8")
        run(str(folder/"kit/observe.exe"))
        debug=(folder/"output/debug.c").read_text(encoding="utf-8")
        run(cc,"-std=c99","output/debug.c","-o","output/debug.exe","-lm")
        stderr=run(str(folder/"output/debug.exe")).stderr
        # The integer observation macro is self-contained; omit only unused
        # generic character/string helpers from the displayed debug program.
        prelude,body=debug.split('#line 1 "main.c"\n',1)
        macro=prelude[prelude.index("#define EXAM_OBS_"):]
        shown='#include <stdio.h>\n'+macro+'#line 1 "main.c"\n'+body
        (folder/"output/shown.c").write_text(shown,encoding="utf-8")
        run(cc,"-std=c99","output/shown.c","-o","output/shown.exe","-lm")
        assert run(str(folder/"output/shown.exe")).stderr==stderr
        return assemble,submit,observe,shown,stderr

class Cover(Flowable):
    def __init__(self, version):
        super().__init__()
        self.width,self.height=WIDTH,HEIGHT-1
        self.version=version
    def draw(self):
        c=self.canv
        c.setFillColor(MUTED);c.setFont("CJK",12);c.drawCentredString(WIDTH/2,self.height-90,"C EXAM KIT")
        c.setFillColor(INK);c.setFont("CJK",32);c.drawCentredString(WIDTH/2,self.height-255,"C语言考试手册")
        c.setStrokeColor(BLUE);c.line(WIDTH/2-32,self.height-280,WIDTH/2+32,self.height-280)
        c.setFont("CJK",12);c.drawCentredString(WIDTH/2,self.height-315,"语言速查 · 函数参考 · 完整源码")
        c.setFont("CJK",13);c.drawCentredString(WIDTH/2,self.height-385,"Annouimo")
        c.setFont("CJK",10);c.drawCentredString(WIDTH/2,self.height-408,"v"+self.version)
        c.setFillColor(BLUE);c.drawCentredString(WIDTH/2,92,"进入目录")
        c.linkRect("", "toc",(WIDTH/2-45,86,WIDTH/2+45,108),relative=1,thickness=0)
        c.setFillColor(MUTED);c.setFont("CJK",9);c.drawCentredString(WIDTH/2,55,"github.com/Routilet/c-exam-kit")
        c.drawCentredString(WIDTH/2,37,"正文与表格 CC BY 4.0 · 代码 MIT-0")

class Navigation(Flowable):
    def __init__(self, grouped, ranges=None):
        super().__init__()
        self.width,self.height=WIDTH,HEIGHT-1
        self.grouped=grouped
        self.ranges=ranges if ranges is not None else {}
    def layout(self, size):
        # Pack real measured link widths with natural wrapping. A single page is a hard limit.
        items=[]
        y=self.height-28
        def heading(label, big=False):
            nonlocal y
            y-=17 if big else 12
            items.append((0,y,label,None,12 if big else 9,HEADING["chapter" if big else "category"]))
            y-=4
        def links(values):
            nonlocal y
            x=0
            y-=size+4
            for label,key in values:
                width=pdfmetrics.stringWidth(label,"CJK",size)
                if width>WIDTH: raise ValueError("Navigation label too long: "+label)
                if x and x+width>WIDTH:
                    x=0;y-=size+4
                if x:items.append((x-8,y,"·",None,size,MUTED))
                items.append((x,y,label,key,size,BLUE))
                x+=width+14
            y-=4
        heading("前言与使用指南",True)
        links([("前言","preface"),*GUIDE_HEADINGS.items()])
        heading("C语言速查",True)
        for label,key,keys in QUICK:
            if key=="other": links([(label,"quick-"+key)])
            else: links([(label+"：","quick-"+key)]+[(TABLE_TITLES[k],"table-"+k) for k in keys])
        heading("Exam Kit 函数参考",True)
        for label, entries in self.grouped:
            heading(label)
            links([(e["title"],"entry-"+e["id"]) for e in entries])
        heading("源码附录",True)
        links([(name+("  "+self.ranges[name] if name in self.ranges else "  000–000"),"source-"+name) for name in SOURCE_NAMES])
        return items,y
    def draw(self):
        c=self.canv;c.bookmarkPage("toc");c.addOutlineEntry("目录","toc",0)
        c.setFont("CJK",21);c.setFillColor(INK);c.drawString(0,self.height-20,"目录")
        for size in (9,8.5,8,7.5):
            items,bottom=self.layout(size)
            if bottom>17:break
        else:raise ValueError("All navigation entries do not fit on page 2")
        for x,y,label,key,sz,color in items:
            c.setFillColor(color);c.setFont("CJKBold" if key is None and label!="·" else "CJK",sz);c.drawString(x,y,label)
            if key:
                width=pdfmetrics.stringWidth(label,"CJK",sz)
                c.linkRect("",key,(x,y-2,x+width,y+sz),relative=1,thickness=0)
        c.setFont("CJK",8);c.setFillColor(MUTED);c.drawString(0,3,"点击条目跳转 · Ctrl+F 搜索全文 · 正文可返回目录")

class Diagram(Flowable):
    def __init__(self, kind):
        super().__init__();self.kind=kind;self.width=WIDTH
        self.height={"files":135,"folders":80,"example":137,"assemble":92,"flow":168}[kind]
    def draw(self):
        c=self.canv
        def text(x,y,s,sz=9,col=INK):
            c.setFont("CJK",sz);c.setFillColor(col);c.drawCentredString(x,y,s)
        def box(x,y,w,h,title,detail=""):
            c.setStrokeColor(RULE);c.setFillColor(PALE);c.roundRect(x,y,w,h,4,fill=1,stroke=1)
            text(x+w/2,y+h-14,title,10,BLUE)
            if detail:text(x+w/2,y+6,detail,8)
        def arrow(x,y,xx,yy):
            c.setStrokeColor(MUTED);c.line(x,y,xx,yy)
            if xx>x:c.line(xx,yy,xx-5,yy+3);c.line(xx,yy,xx-5,yy-3)
            elif yy<y:c.line(xx,yy,xx-3,yy+5);c.line(xx,yy,xx+3,yy+5)
        w=(WIDTH-24)/3
        if self.kind=="files":
            c.setFont("Code",10);c.setFillColor(INK)
            for i,line in enumerate(["ExamTemplate/","  main.c","  kit/","    exam.h","    assemble.c","    observe.c","  output/","    debug.c","    submit.c"]):
                c.drawString(12,123-i*12,line)
            for i,label in [(1,"答题程序"),(2,"预制工具"),(3,"函数资源库"),(4,"源码组装器"),(5,"调试工具"),(6,"自动创建"),(7,"调试源码"),(8,"提交源码")]:
                c.setFont("CJK",9);c.setFillColor(MUTED);c.drawString(150,123-i*12,label)
            text(WIDTH/2,3,"模板文件夹结构",8,MUTED)
        elif self.kind=="folders":
            box(WIDTH/2-75,45,150,32,"ExamTemplate")
            for i,name in enumerate(("题目 A","题目 B","题目 C")):
                x=i*(w+12)
                arrow(WIDTH/2,45,x+w/2,43)
                box(x,16,w,27,name)
            text(WIDTH/2,2,"图 2  每题复制一个独立文件夹",8,MUTED)
        elif self.kind=="example":
            box(0,50,180,75,"最大公约数与最小公倍数")
            text(90,88,"gcd(a, b)",10);text(90,72,"返回 unsigned long long",8)
            arrow(180,83,203,83)
            c.setStrokeColor(RULE);c.setFillColor(PALE);c.roundRect(203,12,WIDTH-203,113,4,fill=1)
            c.setFillColor(INK);c.setFont("Code",8)
            for i,line in enumerate(['#include "exam.h"','int main(void) {','    long long a = read_ll();','    long long b = read_ll();','    printf("%llu\\n", gcd(a,b));','    return 0;','}']):
                c.drawString(213,108-13*i,line)
            text(WIDTH/2,1,"图 3  查阅条目并调用函数",8,MUTED)
        elif self.kind=="assemble":
            box(0,53,145,34,"main.c","用户源码")
            box(0,13,145,34,"exam.h","全部函数")
            arrow(145,70,175,52);arrow(145,30,175,52)
            box(175,30,155,42,"assemble.c","选择函数与依赖")
            arrow(330,51,355,51)
            box(355,30,WIDTH-355,42,"submit.c","独立提交源码")
            text(WIDTH/2,1,"图 5  组装过程",8,MUTED)
        else:
            # A single dependency and workflow diagram, not an IDE-specific workflow.
            w=145
            box(0,119,w,38,"kit/exam.h","函数资源库")
            box((WIDTH-w)/2,119,w,38,"main.c","答题程序")
            c.setStrokeColor(MUTED);c.setDash(3,2)
            arrow((WIDTH-w)/2,139,w+3,139);c.setDash()
            x=(WIDTH-w)/2; center=WIDTH/2
            left=0;right=WIDTH-w
            c.setStrokeColor(MUTED);c.line(center,119,center,107)
            c.line(left+w/2,107,right+w/2,107)
            arrow(left+w/2,107,left+w/2,96)
            arrow(right+w/2,107,right+w/2,96)
            box(left,58,w,38,"kit/observe.c","插入调试语句")
            box(right,58,w,38,"kit/assemble.c","组装所需函数")
            arrow(left+w/2,58,left+w/2,48)
            arrow(right+w/2,58,right+w/2,48)
            box(left,12,w,36,"output/debug.c","运行并观察")
            box(right,12,w,36,"output/submit.c","检查并提交")
            c.setStrokeColor(HEADING["category"]);c.setDash(3,2)
            c.line(left+w,30,center,30);c.line(center,30,center,107)
            c.setDash()
            text(center,17,"发现问题，修改 main.c",8,HEADING["category"])
            text(WIDTH/2,1,"答题、调试与提交的关系",8,MUTED)

class SourcePage(Flowable):
    def __init__(self, name, lines, size, first, last, marker_font):
        super().__init__();self.width,self.height=SOURCE_WIDTH,SOURCE_HEIGHT-1
        self.name,self.lines,self.size,self.first,self.last,self.marker_font=name,lines,size,first,last,marker_font
    def draw(self):
        c=self.canv
        if self.first:
            c.bookmarkPage("source-"+self.name)
            if self.name==SOURCE_NAMES[0]:
                c.bookmarkPage("appendix");c.addOutlineEntry("源码附录","appendix",0)
            c.addOutlineEntry(self.name,"source-"+self.name,1)
        def marker(y,label):
            # Raster lettering is deliberately not a PDF text object.
            im=Image.new("RGB",(1400,54),"#203e62")
            ImageDraw.Draw(im).text((20,9),label,font=ImageFont.truetype(str(self.marker_font),28),fill="white")
            c.drawImage(ImageReader(im),0,y,width=SOURCE_WIDTH,height=19)
        y=self.height-self.size
        if self.first:
            marker(self.height-19,"BEGIN  "+self.name)
            y-=24
        c.setFillColor(colors.black)
        for line in self.lines:
            x=0
            # Use a CJK glyph for any non-ASCII run, preserving the actual text.
            for part in re.findall(r"[\x20-\x7e]+|[^\x20-\x7e]+",line):
                font="Code" if part.isascii() else "CJK"
                c.setFont(font,self.size);c.drawString(x,y,part)
                x+=pdfmetrics.stringWidth(part,font,self.size)
            y-=self.size*SOURCE_LEADING
        if self.last:marker(y-22,"END  "+self.name)
        if y < (22 if self.last else -self.size*SOURCE_LEADING):raise ValueError("Source pagination overflow")

# Restore the historical table ratios and tune the long-signature tables.
TABLE_RATIOS={
    "integers":[.19,.13,.37,.31],"floating":[.19,.15,.43,.23],
    "formatted_io":[.48,.13,.39],"file_io":[.47,.13,.40],
    "math_common":[.41,.16,.43],"strings":[.48,.13,.39],
    "memory_ops":[.46,.13,.41],"allocation":[.43,.15,.42],
    "integer_abs":[.42,.23,.35],"literals":[.20,.35,.45],
    "format_basic":[.15,.10,.17,.15,.13,.14,.16],
    "format_variations":[.15,.24,.27,.34],
}
def table(data,key=None):
    rows=[]
    for i,row in enumerate([data["columns"],*data["rows"]]):
        cells=[]
        for v in row:
            markup=inline(v)
            # Code-only cells wrap at spaces rather than arbitrary characters.
            code_only=bool(re.fullmatch(r"\x60[^\x60]+\x60",v))
            cells.append(Paragraph(markup,style("cell",8,11,fontName="CJKBold" if i==0 else "CJK",
                wordWrap=None if code_only else "CJK",spaceAfter=0,splitLongWords=True)))
        rows.append(cells)
    n=len(rows[0])
    ratios=TABLE_RATIOS.get(key,{2:[.28,.72],3:[.43,.17,.40],4:[.16,.15,.34,.35]}.get(n,[1/n]*n))
    t=LongTable(rows,colWidths=[WIDTH*x for x in ratios],repeatRows=1,hAlign="LEFT")
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),PALE),("GRID",(0,0),(-1,-1),.3,RULE),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#f7f9fa")]),
        ("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),5),
        ("RIGHTPADDING",(0,0),(-1,-1),5),("TOPPADDING",(0,0),(-1,-1),3),
        ("BOTTOMPADDING",(0,0),(-1,-1),3)]))
    return t

def variant_examples(entry):
    """Group only identical numeric examples after type/symbol specialization.

    Different inputs, formats, comments or notes remain separate examples.
    Every signature is still printed, regardless of example grouping.
    """
    groups={}
    suffixes={"int":("int","ints"),"long long":("ll","lls"),
              "double":("double","doubles")}
    for v in entry.get("variants",[]):
        label=v["label"]
        example=v["example"].strip()
        if label in suffixes:
            normalized=re.sub(r"\b"+re.escape(label)+r"\b","<numeric-type>",example)
            for suffix in suffixes[label]:
                normalized=re.sub(r"(?<=_)"+re.escape(suffix)+r"\b","<numeric-suffix>",normalized)
            # Do not group across different types unless the example contains
            # an actual specialization; identical text is safe as well.
            key=(normalized,v.get("note",""))
        else:
            key=(example,v.get("note",""))
        if key in groups:groups[key]["labels"].append(label)
        else:groups[key]={"example":v["example"],"note":v.get("note",""),"labels":[label]}
    for g in groups.values():
        labels=g["labels"]
        yield {"example":g["example"],"note":g["note"],
               "label":labels[0]+("（"+ "、".join(labels[1:])+" 同法）" if len(labels)>1 else "")}

def render(args):
    ref=json.loads((args.package/"preset/reference.json").read_text(encoding="utf-8"))
    data=json.loads((HERE/"references.json").read_text(encoding="utf-8"))
    preface=(HERE/"preface.md").read_text(encoding="utf-8")
    guide=(HERE/"guide.md").read_text(encoding="utf-8")
    sources={name:(args.template/name).read_text(encoding="utf-8") for name in SOURCE_NAMES}
    grouped=groups(ref["entries"])
    demo=demos(args.template)
    chars="".join([preface,guide,json.dumps(ref,ensure_ascii=False),json.dumps(data,ensure_ascii=False),
                   json.dumps(QUICK,ensure_ascii=False),json.dumps(TABLE_TITLES,ensure_ascii=False),
                   json.dumps(GROUPS,ensure_ascii=False),json.dumps(OBSERVE_TABLE,ensure_ascii=False),json.dumps(DEFAULT_TABLE,ensure_ascii=False),*sources.values(),*demo,
                   "语言速查函数参考完整源码作者版本目录返回前言与使用指南使用约定进入点击条目跳转搜索全文各页可文本文件内存其他常用操作图模板文件夹组成每题复制一个独立题目程序答题生成提交源码用户全部选择依赖组装过程查阅调用编写测试检查并运行最大公约数最小公倍数返回参数返回值使用条件错误复杂度说明示例类型适用条件注意事项相关函数整数浮点数存储大小与范围为常见实现依平台而定中文空白非零调试局部示意添加观察标记按需进行仅指定元素对应版本下载正文实际运行输出自动生成原始程序局部省略宏定义矩阵嵌套结构体代码示例同法、（）自动添加调试语句调试工具桩–发现问题修改关系像标准库一样使用板子编写与提交自动插入调试语句观察标记速查预制工具调试工具源码组装器提交源码完整程序省略未使用的字符字符串辅助函数累加函数实现原始程序生成结果·±×−"])
    with tempfile.TemporaryDirectory() as temp:
        path=Path(temp)/"CJK.ttf"
        embed_cjk(args.fonts/"NotoSansCJK-Regular.ttc",path,chars,font_number=2)
        pdfmetrics.registerFont(TTFont("CJK",str(path)))
        bold=Path(temp)/"CJKBold.ttf"
        embed_cjk(args.fonts/"NotoSansCJK-Bold.ttc",bold,chars,bold=True,font_number=2)
        pdfmetrics.registerFont(TTFont("CJKBold",str(bold)))
        pdfmetrics.registerFont(TTFont("Code",str(args.mono)))
        pdfmetrics.registerFontFamily("CJK",normal="CJK",bold="CJKBold",italic="CJK",boldItalic="CJKBold")
        args.output.parent.mkdir(parents=True,exist_ok=True)
        doc=BaseDocTemplate(str(args.output),pagesize=A4,leftMargin=M,rightMargin=M,topMargin=M,bottomMargin=M,
                            title="C语言考试手册 v"+ref["version"],author="Annouimo")
        def page(c,d):
            c.setFillColor(MUTED);c.setFont("CJK",8)
            c.drawString(M,18,"返回目录")
            c.linkRect("","toc",(M,14,M+45,28),relative=0,thickness=0)
            c.drawRightString(W-M,18,str(d.page))
        def frame():return Frame(M,M,WIDTH,HEIGHT,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)
        doc.addPageTemplates([PageTemplate(id="front",frames=[frame()]),
                              PageTemplate(id="body",frames=[frame()],onPage=page),
                              PageTemplate(id="source",frames=[Frame(SOURCE_MARGIN,SOURCE_MARGIN,
                                  SOURCE_WIDTH,SOURCE_HEIGHT,leftPadding=0,rightPadding=0,
                                  topPadding=0,bottomPadding=0)])])
        story=[Cover(ref["version"]),PageBreak(),Navigation(grouped,getattr(args,"_ranges",None)),NextPageTemplate("body"),PageBreak(),
               Heading("前言","preface"),*[p(x) for x in preface.strip().split("\n\n")],
               Paragraph('<link href="https://github.com/Routilet/c-exam-kit/releases/tag/v'+escape(ref["version"])+'" color="#245f87">对应版本下载：GitHub Release v'+escape(ref["version"])+'</link>',style("release-link",10,15,spaceAfter=5)),
               Heading("使用指南","guide")]
        for part in guide.strip().split("\n\n"):
            if part.startswith("## "):
                lines=part.splitlines(); title=lines[0][3:]
                if title in ("准备文件","自动插入调试语句","观察标记速查"): story.append(PageBreak())
                story.append(Heading(title,GUIDE_HEADINGS[title],1))
                if len(lines)>1:story.append(p("\n".join(lines[1:])))
            elif part=="@assemble_demo":
                story.append(p("**main.c · 编写时**",True))
                story.extend(code(demo[0],compact=True))
                story.append(p("**output/submit.c · 组装后（完整代码，省去空白行）**",True))
                story.extend(code(demo[1],compact=True))
            elif part=="@observe_demo":
                story.append(p("**main.c · 添加观察标记**",True))
                story.extend(code(demo[2],compact=True))
                story.append(p("**output/debug.c · 自动添加调试语句（省去未使用的字符与字符串辅助函数）**",True))
                story.extend(code(demo[3],compact=True))
                story.append(p("**stderr · 实际运行输出**",True))
                story.extend(code(demo[4],terminal=True,compact=True))
            elif part=="@default_table":story.extend([table(DEFAULT_TABLE),Spacer(1,5)])
            elif part.startswith("@figure "):story.append(Diagram(part.split()[1]))
            elif part.startswith("@code\n") and part.endswith("\n@endcode"):
                story.extend(code(part.split("\n",1)[1].rsplit("\n",1)[0]))
            elif part=="@observe_table":story.extend([table(OBSERVE_TABLE),Spacer(1,5)])
            elif part=="@conventions":
                notes=re.sub(r"(?ms)^## 开始使用\n.*?(?=^## |\Z)","",ref["notes"]).strip()
                for chunk in re.split(r"(?m)^## ",notes):
                    if chunk.strip():
                        title,_,body=chunk.partition("\n")
                        story.extend([p("**"+title.strip()+"**"),p(body.strip())])
            elif "(@template_zip)" in part:
                label="下载本手册对应版本的模板 ZIP"
                before,after=part.split("["+label+"](@template_zip)",1)
                version=escape(ref["version"])
                url="https://github.com/Routilet/c-exam-kit/releases/download/v"+version+"/c-exam-template-v"+version+".zip"
                markup=inline(before)+'<link href="'+url+'" color="#245f87"><u>'+escape(label)+'</u></link>'+inline(after)
                story.append(Paragraph(markup,style("body",10.5,15,spaceAfter=4)))
            else:story.append(p(part))
        story.extend([PageBreak(),Heading("C语言速查","quick")])
        for label,key,keys in QUICK:
            story.append(Heading(label,"quick-"+key,1))
            for k in keys:
                story.extend([Heading(TABLE_TITLES[k],"table-"+k,1),table(data["tables"][k],k),Spacer(1,5)])
            if key=="types":story.append(p("存储大小与范围为常见实现，并非 C99 统一规定；char 的符号和 long double 的表示依平台而定。"))
            if key=="math":
                for row in data["indexes"]["math_other"]:story.append(p("**"+row["label"]+"**："+row["text"]))
        story.extend([PageBreak(),Heading("Exam Kit 函数参考","reference")])
        for label,entries in grouped:
            group_heading=Heading(label,"group-"+entries[0]["id"],1)
            # Keep group title and first entry lead together.
            first=True
            for e in entries:
                lead=[Heading(e["title"],"entry-"+e["id"],1),p(e["summary"]),*code("\n".join(e["signatures"]))]
                if first:lead.insert(0,group_heading);first=False
                story.append(KeepTogether(lead))
                if e.get("description") and e["description"]!=e["summary"]:story.append(p(e["description"]))
                for field,name in [("parameters","参数"),("returns","返回值"),("requirements","使用条件"),
                                   ("errors","错误"),("complexity","复杂度")]:
                    val=e.get(field)
                    if not val:continue
                    if isinstance(val,list):
                        val="\n".join((x["name"]+"："+x.get("text",x.get("description",""))) if isinstance(x,dict) else str(x) for x in val)
                    story.append(p("**"+name+"**："+str(val),True))
                if e.get("variants"):
                    for variant in variant_examples(e):
                        story.extend(example_block("**示例 · "+variant["label"]+"**",variant["example"],variant.get("note")))
                else:
                    story.extend(example_block("**示例**",e["example"]))
        source_info={}
        story.append(NextPageTemplate("source"))
        for name,src in sources.items():
            if "\t" in src:raise ValueError("Source must be expanded before PDF: "+name)
            lines=src.splitlines()
            def line_width(line,size):
                return sum(pdfmetrics.stringWidth(part,"Code" if part.isascii() else "CJK",size)
                           for part in re.findall(r"[\x20-\x7e]+|[^\x20-\x7e]+",line))
            size=SOURCE_SIZE
            while size>3.5 and max(line_width(l,size) for l in lines)>SOURCE_WIDTH:size-=.25
            if max(line_width(l,size) for l in lines)>SOURCE_WIDTH:raise ValueError("Overwide source: "+name)
            # Only the first/last page reserves marker space; middle pages remain dense.
            leading=size*SOURCE_LEADING
            per=int((SOURCE_HEIGHT-2*size)/leading)
            first_cap=int((SOURCE_HEIGHT-2*size-24)/leading)
            last_cap=int((SOURCE_HEIGHT-2*size-28)/leading)
            both_cap=int((SOURCE_HEIGHT-2*size-52)/leading)
            chunks=[]
            if len(lines)<=both_cap:
                chunks=[lines]
            else:
                end=min(first_cap,len(lines)-1)
                chunks.append(lines[:end])
                while len(lines)-end>last_cap:
                    take=min(per,len(lines)-end-1)
                    chunks.append(lines[end:end+take]);end+=take
                chunks.append(lines[end:])
            source_info[name]={"size":size,"lines":len(lines),"pages":len(chunks)}
            for i,chunk in enumerate(chunks):
                story.extend([PageBreak(),SourcePage(name,chunk,size,i==0,i==len(chunks)-1,args.mono)])
        # Two-pass render: collect actual appendix pages, then render page ranges.
        # Keep the one-page navigation independent of page numbers.
        doc.build(story)
        import pymupdf
        with pymupdf.open(args.output) as check:
            total=sum(v["pages"] for v in source_info.values())
            start=len(check)-total+1
            ranges={}
            for name,v in source_info.items():
                end=start+v["pages"]-1
                ranges[name]=str(start) if start==end else f"{start}–{end}"
                start=end+1
        # Overlay page ranges in the already reserved navigation labels by rebuilding
        # through a second invocation; page count is stable because nav is fixed.
        if getattr(args,"_ranges",None) is None:
            args._ranges=ranges
            return render(args)
        if args.layout_report:args.layout_report.write_text(json.dumps(source_info,indent=2),encoding="utf-8")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--package",type=Path,default=ROOT/"dist/package")
    parser.add_argument("--template",type=Path,default=ROOT/"dist/ExamTemplate")
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--layout-report",type=Path)
    parser.add_argument("--fonts",type=Path,default=Path("/usr/share/fonts/opentype/noto"))
    parser.add_argument("--mono",type=Path,default=Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"))
    render(parser.parse_args())
