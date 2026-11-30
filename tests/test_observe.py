"""Compile/run generated debug drafts, with stdout kept independent."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "dist/ExamTemplate"
CC = shutil.which("gcc") or shutil.which("cc")

class ObserveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        for name in ("observe.c", "exam.h", "assemble.c"):
            shutil.copyfile(TEMPLATE/name, self.path/name)
        self.compile("observe.c", "observe.exe")

    def command(self, args, **kw):
        result = subprocess.run(args, cwd=self.path, text=True, capture_output=True, **kw)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def compile(self, src, exe):
        self.command([CC, "-std=c99", "-Wall", "-Wextra", "-pedantic", src, "-o", exe, "-lm"])

    def check(self, body, expected, stdin=""):
        source = '#include "exam.h"\n' + body
        (self.path/"main.c").write_text(source, encoding="utf-8")
        self.compile("main.c", "main.exe")
        result = self.command([str(self.path/"observe.exe")])
        debug = (self.path/"debug.c").read_text(encoding="utf-8")
        self.assertEqual((self.path/"main.c").read_text(encoding="utf-8"), source)
        self.compile("debug.c", "debug.exe")
        original = self.command([str(self.path/"main.exe")], input=stdin)
        run = self.command([str(self.path/"debug.exe")], input=stdin)
        self.assertEqual(original.stdout, expected)
        self.assertEqual(run.stdout, expected)
        return run.stderr, debug, result.stderr

    def test_prefix_sum(self):
        err, code, skipped = self.check("""
int main(void) {
    int a[100] = {2,5,3}; // @obs
    int sum = 0; // @obs
    for (int i=0; i<3; ++i) {
        sum += a[i];
        a[i] = sum;
    }
    printf("%d\\n", sum);
    return 0;
}
""", "10\n")
        self.assertIn("sum = 10", err)
        self.assertIn("[2, 7, 10, 0, 0, 0, 0, 0, 0, 0]", err)
        self.assertNotIn("Skipped", skipped)
        self.assertIn("sum += a[i]; /* OBS */", code)
        self.compile("assemble.c", "assemble.exe")
        self.command([str(self.path/"assemble.exe")])
        submit = (self.path/"submit.c").read_text(encoding="utf-8")
        self.assertNotIn("@obs", submit)
        self.assertNotIn("EXAM_OBS_", submit)

    def test_loop_and_parameters(self):
        err, code, skipped = self.check("""
void swap(int *a /* @obs */, int *b /* @obs */) {
    int t = *a;
    *a = *b;
    *b = t;
}
int main(void) {
    int a = 2, b = 1;
    for (int i=0 /* @obs */; i<3; ++i) {
        swap(&a,&b);
    }
    printf("%d %d\\n", a, b);
    return 0;
}
""", "1 2\n")
        for item in ("i = 0", "i = 1", "i = 2", "a = 1", "b = 2"):
            self.assertIn(item, err)
        self.assertNotIn("Skipped", skipped)

    def test_recursive_struct(self):
        err, code, skipped = self.check("""
typedef struct { int year, month; } ObsDate;
typedef struct {
    int id;
    ObsDate birthday;
    double scores[3];
    char name[12];
} Student;
int main(void) {
    Student a[20] = {{1,{2008,5},{90,95,88},"Alice"}}; // @obs 1
    a[0].scores[1] = 99;
    printf("%g\\n", a[0].scores[1]);
    return 0;
}
""", "99\n")
        for item in ("birthday={year=2008, month=5}", "scores=[90, 99, 88]", 'name="Alice"'):
            self.assertIn(item, err)
        self.assertNotIn("Skipped", skipped)

    def test_pointer_and_null(self):
        err, code, skipped = self.check("""
int main(void) {
    int a[3]={3,4,5};
    int *p=a; // @obs 3
    p=NULL;
    printf("%d\\n",a[0]);
    return 0;
}
""", "3\n")
        self.assertIn("p = [3, 4, 5]", err)
        self.assertIn("p = NULL", err)

    def test_unbraced_and_multiline(self):
        err, code, skipped = self.check("""
int main(void) {
    int a=0; // @obs
    for (int i=0; i<3; ++i)
        a +=
            i;
    if (a==3)
        a++;
    else
        a--;
    printf("%d\\n",a);
    return 0;
}
""", "4\n")
        self.assertIn("a = 4", err)

    def test_shadow_and_uninitialized_aggregate(self):
        err, code, skipped = self.check("""
int main(void) {
    int a=1; // @obs
    {
        double a=2;
        a += 3;
    }
    int b[100]; // @obs
    b[0]=7;
    a += b[0];
    printf("%d\\n", a);
    return 0;
}
""", "8\n")
        self.assertNotIn("a = 5", err)
        self.assertIn("a = 8", err)
        self.assertIn("initialize aggregate", skipped)

if __name__ == "__main__":
    unittest.main(verbosity=2)
