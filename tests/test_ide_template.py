"""Regression checks for the generated C99 template and its PDF source appendix."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
TEMPLATE=ROOT/"dist/ExamTemplate"
CC=shutil.which("gcc") or shutil.which("cc")


def run(args, cwd, **kwargs):
    return subprocess.run(args,cwd=cwd,check=True,capture_output=True,text=True,**kwargs)


def compile_c(name, cwd, out):
    run([CC,"-std=c99","-Wall","-Wextra","-pedantic",name,"-o",out,"-lm"],cwd)


class TemplateTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder=Path(self.temp.name)
        shutil.copytree(TEMPLATE,self.folder,dirs_exist_ok=True)
        compile_c("kit/assemble.c",self.folder,"kit/assemble.exe")

    def check(self,source, expected, stdin=""):
        (self.folder/"main.c").write_text(source,encoding="utf-8")
        compile_c("main.c",self.folder,"main.exe")
        run([str(self.folder/"kit/assemble.exe")],self.folder)
        result=(self.folder/"output/submit.c").read_text(encoding="utf-8")
        self.assertNotIn('#include "kit/exam.h"',result)
        compile_c("output/submit.c",self.folder,"submit.exe")
        for name in ("main.exe","submit.exe"):
            self.assertEqual(run([str(self.folder/name)],self.folder,input=stdin).stdout,expected)
        return result

    def test_empty(self):
        result=self.check('#include "kit/exam.h"\nint main(void){return 0;}\n',"")
        self.assertNotIn("gcd(",result)

    def test_dependency(self):
        result=self.check('#include "kit/exam.h"\nint main(void){printf("%llu\\n",gcd(read_ll(),18));return 0;}\n',"6\n","12\n")
        self.assertIn("exam_abs_ull",result)
        self.assertNotIn("static inline unsigned long long lcm",result)
        self.assertEqual(result.count("static inline unsigned long long gcd("),1)

    def test_comments_literals(self):
        result=self.check('#include "kit/exam.h"\n/* gcd */\nint main(void){printf("gcd\\n");return 0;}\n',"gcd\n")
        self.assertNotIn("static inline unsigned long long gcd(",result)

    def test_record(self):
        self.check('#include "kit/exam.h"\nstruct Record { int id; };\nstatic int cmp(const Record *a,const Record *b){return (a->id>b->id)-(a->id<b->id);}\nint main(void){Record a[]={{2},{1}};sort_records(a,2,cmp);printf("%d\\n",a[0].id);return 0;}\n',"1\n")

    def test_bad_input_removes_stale_output(self):
        (self.folder/"output").mkdir()
        (self.folder/"output/submit.c").write_text("stale",encoding="utf-8")
        (self.folder/"main.c").write_text('#include "wrong.h"\n',encoding="utf-8")
        r=subprocess.run([str(self.folder/"kit/assemble.exe")],cwd=self.folder,capture_output=True)
        self.assertNotEqual(r.returncode,0)
        self.assertFalse((self.folder/"output/submit.c").exists())

    def test_tools_find_question_folder(self):
        source = '#include "kit/exam.h"\nint main(void){return 0;}\n'
        (self.folder/"main.c").write_text(source, encoding="utf-8")
        compile_c("kit/observe.c",self.folder,"kit/observe.exe")
        other=self.folder/"IDE working dir"
        other.mkdir()
        # A different main.c and stale outputs must not be touched.
        for name in ("main.c","output/debug.c","output/submit.c"):
            (other/name).parent.mkdir(parents=True,exist_ok=True)
            (other/name).write_text("unrelated\n",encoding="utf-8")
        for tool,output in (("observe","output/debug.c"),("assemble","output/submit.c")):
            run([str(self.folder/"kit"/(tool+".exe"))],other)
            self.assertTrue((self.folder/output).exists())
            self.assertEqual((other/output).read_text(encoding="utf-8"),"unrelated\n")
        self.assertEqual((self.folder/"output/debug.c").read_text(encoding="utf-8"),source.replace("kit/exam.h","../kit/exam.h"))
        compile_c("output/submit.c",self.folder,"submit.exe")

    def test_tools_find_absolute_source_folder(self):
        source = '#include "kit/exam.h"\nint main(void){return 0;}\n'
        (self.folder/"main.c").write_text(source,encoding="utf-8")
        other=self.folder/"build"
        other.mkdir()
        for tool,output in (("observe","output/debug.c"),("assemble","output/submit.c")):
            compile_c(str(self.folder/"kit"/(tool+".c")),other,tool+".exe")
            run([str(other/(tool+".exe"))],other)
            self.assertTrue((self.folder/output).exists())
            self.assertFalse((other/output).exists())

    def test_version_mismatch(self):
        header=self.folder/"kit/exam.h"
        header.write_text(header.read_text(encoding="utf-8").replace("C Exam Kit","Wrong Kit",1),encoding="utf-8")
        r=subprocess.run([str(self.folder/"kit/assemble.exe")],cwd=self.folder,capture_output=True)
        self.assertNotEqual(r.returncode,0)


def pdf_test(path, report):
    import pymupdf as fitz
    info=json.loads(report.read_text(encoding="utf-8"))
    doc=fitz.open(path)
    assert len(doc)>3 and "目录" in doc[1].get_text()
    links=doc[1].get_links()
    assert len(links)>30 and all(l["kind"]==fitz.LINK_GOTO and l["page"]>=2 for l in links), links[:2]
    version=json.loads((ROOT/"package.json").read_text(encoding="utf-8"))["version"]
    template_url=f"https://github.com/Routilet/c-exam-kit/releases/download/v{version}/c-exam-template-v{version}.zip"
    assert any(link.get("uri")==template_url for page in doc for link in page.get_links()), "Missing direct template download link"
    total=sum(v["pages"] for v in info.values())
    body="\n".join(p.get_text() for p in list(doc)[2:len(doc)-total])
    assert "\ufffd" not in body and "\x00" not in body, "Missing glyph in handbook body"
    toc_text=doc[1].get_text()
    assert "\ufffd" not in toc_text and "\x00" not in toc_text, "Missing glyph in handbook navigation"
    assert "stderr" in body and "[L3]" in body and "sum = 6" in body
    assert "累加" in body and "swap_ints" in body
    assert len(doc.get_toc())>20
    colors={span["color"] for page in list(doc)[2:len(doc)-total] for block in page.get_text("dict")["blocks"] if "lines" in block for line in block["lines"] for span in line["spans"] if "DejaVu" in span["font"]}
    assert len(colors)>=5, "Missing syntax highlighting"
    # Every body page should contain useful text, not just footer and heading.
    for page_no in range(2,len(doc)-total):
        text=doc[page_no].get_text().replace("返回目录","").strip()
        assert len(text)>100, "Sparse body page: "+str(page_no+1)
    index=len(doc)-total
    assert index>=3
    # Appendix destinations must land on the first page of each file.
    source_pages=[]
    start=index
    for stats in info.values():
        source_pages.append(start)
        start+=stats["pages"]
    assert all(any(l["page"]==p for l in links) for p in source_pages)
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        for name, stats in info.items():
            lines=[]
            for page_no in range(index,index+stats["pages"]):
                page=doc[page_no]
                # No clipping: the entire page must contain source only.
                assert not page.get_links(), "Unexpected link on source page"
                # Only first/last pages carry non-text markers.
                marker_count=int(page_no==index)+int(page_no==index+stats["pages"]-1)
                assert len(page.get_image_info())==marker_count, "Wrong source boundary marker count"
                lines.extend(page.get_text("text",sort=False).splitlines())
            index+=stats["pages"]
            expected=(TEMPLATE/name).read_text(encoding="utf-8").splitlines()
            norm=lambda xs:[x.rstrip() for x in xs if x.strip()]
            if norm(lines)!=norm(expected):
                import difflib
                raise AssertionError("PDF source extraction mismatch: "+name+"\n"+"\n".join(list(difflib.unified_diff(norm(expected),norm(lines)))[:30]))
            (folder/name).parent.mkdir(parents=True,exist_ok=True)
            (folder/name).write_text("\n".join(lines)+"\n",encoding="utf-8")
        compile_c("main.c",folder,"main.exe")
        compile_c("kit/observe.c",folder,"kit/observe.exe")
        run([str(folder/"kit/observe.exe")],folder)
        compile_c("output/debug.c",folder,"debug.exe")
        compile_c("kit/assemble.c",folder,"kit/assemble.exe")
        run([str(folder/"kit/assemble.exe")],folder)
        compile_c("output/submit.c",folder,"submit.exe")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--pdf",type=Path)
    parser.add_argument("--layout-report",type=Path)
    args=parser.parse_args()
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(TemplateTests))
    if not result.wasSuccessful():raise SystemExit(1)
    if args.pdf:pdf_test(args.pdf,args.layout_report)
