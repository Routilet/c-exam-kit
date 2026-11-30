"""Build the offline IDE template from the existing Exam Kit manifest v2."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
IDENT = re.compile(r"[A-Za-z_][A-Za-z_0-9]*\Z")


def c_string(s):
    # Metadata and header names are ASCII; JSON quoting is valid C for this subset.
    s.encode("ascii")
    return json.dumps(s, ensure_ascii=True)


def build(package, output):
    package, output = Path(package), Path(output)
    manifest_bytes = (package / "preset/manifest.json").read_bytes()
    m = json.loads(manifest_bytes)
    pkg = json.loads((package / "package.json").read_text(encoding="utf-8"))
    ref = json.loads((package / "preset/reference.json").read_text(encoding="utf-8"))
    version = pkg["version"]
    if (pkg["name"] != "@routilet/c-exam-kit" or m["schemaVersion"] != 2
            or m["standard"] != "c99" or m["headerFile"] != "exam.h"
            or ref["version"] != version or ref["schemaVersion"] != 2):
        raise ValueError("Incompatible Exam Kit resource package")
    if not re.fullmatch(r"[0-9A-Za-z.-]+", version):
        raise ValueError("Invalid version")
    components = {}
    public = set()
    for c in m["components"]:
        ident = c["id"]
        if (not IDENT.fullmatch(ident) or len(ident) > 200 or ident in components
                or not c["code"].strip()):
            raise ValueError("Invalid component: " + ident)
        for symbol in c["symbols"]:
            if not IDENT.fullmatch(symbol) or symbol in public:
                raise ValueError("Invalid public symbol: " + symbol)
            public.add(symbol)
        components[ident] = c
    if not components:
        raise ValueError("No components")
    order, visiting, done = [], set(), set()

    def visit(ident):
        if ident in done:
            return
        if ident in visiting or ident not in components:
            raise ValueError("Invalid dependency: " + ident)
        visiting.add(ident)
        for dep in components[ident]["requires"]:
            visit(dep)
        visiting.remove(ident)
        done.add(ident)
        order.append(components[ident])

    for ident in components:
        visit(ident)
    for h in m["systemHeaders"]:
        if not re.fullmatch(r"[A-Za-z0-9_.+/-]+\.h", h) or ".." in h or h.startswith("/"):
            raise ValueError("Invalid system header: " + h)
    headers = [f"#include <{h}>\n" for h in m["systemHeaders"]]
    marker = f"/* C Exam Kit {version} {hashlib.sha256(manifest_bytes).hexdigest()} */"
    head = [marker, "#ifndef ACCODING_EXAM_H", "#define ACCODING_EXAM_H",
            *[h.rstrip("\n") for h in headers], ""]
    metadata = [f"static const char kit_marker[] = {c_string(marker)};",
                "static const char system_headers[] =",
                *["    " + c_string(h) for h in headers], "    ;",
                "static const Component components[] = {"]
    for c in order:
        ident = c["id"]
        code = c["code"].replace("\r\n", "\n").expandtabs(4).rstrip("\n")
        if re.search(r"(?m)^/\* EXAM_(BEGIN|END) ", code):
            raise ValueError("Reserved component marker")
        head.extend([f"/* EXAM_BEGIN {ident} */", code, f"/* EXAM_END {ident} */", ""])
        metadata.extend(["    { " + c_string(ident) + ",",
                         "      " + c_string(" ".join(c["symbols"])) + ",",
                         "      " + c_string(" ".join(c["requires"])) + " },"])
    head.extend(["#endif", ""])
    metadata.append("};")
    template = (HERE / "assemble.c.in").read_text(encoding="utf-8")
    if template.count("/* @GENERATED_METADATA@ */") != 1:
        raise ValueError("Invalid assembler template")
    paths = (HERE / "question_paths.c.in").read_text(encoding="utf-8")
    assembler = template.replace("/* @GENERATED_METADATA@ */", "\n".join(metadata)).replace("/* @QUESTION_PATHS@ */", paths)
    output.mkdir(parents=True, exist_ok=True)
    files = {"main.c": '#include "kit/exam.h"\n\nint main(void)\n{\n    return 0;\n}\n',
             "kit/exam.h": "\n".join(head), "kit/assemble.c": assembler,
             "kit/observe.c": (HERE / "observe.c").read_text(encoding="utf-8").replace("/* @QUESTION_PATHS@ */", paths)}
    for name, content in files.items():
        (output / name).parent.mkdir(parents=True, exist_ok=True)
        (output / name).write_bytes(content.encode("utf-8"))
    return version


def archive(folder, destination):
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name in ("main.c", "kit/exam.h", "kit/assemble.c", "kit/observe.c"):
            z.write(folder / name, "ExamTemplate/" + name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--package", type=Path, default=ROOT / "dist/package")
    parser.add_argument("--output", type=Path, default=ROOT / "dist/ExamTemplate")
    parser.add_argument("--zip", type=Path)
    args = parser.parse_args()
    version = build(args.package, args.output)
    if args.zip:
        args.zip.parent.mkdir(parents=True, exist_ok=True)
        archive(args.output, args.zip)
    print(f"Built ExamTemplate {version}: {args.output}")
