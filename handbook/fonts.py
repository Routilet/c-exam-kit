"""Restore the historical Noto CJK font embedding helper."""
from pathlib import Path
import argparse
import html
import json
import re
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]


def embed_cjk(source,target,characters,bold=False,font_number=2):
    from fontTools.ttLib import TTFont
    from fontTools import subset
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.pens.cu2quPen import Cu2QuPen
    font=TTFont(source,fontNumber=font_number)
    options=subset.Options();options.recalc_bounds=True
    sub=subset.Subsetter(options=options);sub.populate(unicodes={ord(x) for x in characters}|set(range(32,127)))
    sub.subset(font)
    order=font.getGlyphOrder();glyphset=font.getGlyphSet();glyphs={}
    for name in order:
        pen=TTGlyphPen(glyphset)
        glyphset[name].draw(Cu2QuPen(pen,max_err=1.0,reverse_direction=True))
        glyphs[name]=pen.glyph()
    build=FontBuilder(font['head'].unitsPerEm,isTTF=True)
    build.setupGlyphOrder(order);build.setupCharacterMap(font.getBestCmap())
    build.setupGlyf(glyphs);build.setupHorizontalMetrics(font['hmtx'].metrics)
    build.setupHorizontalHeader(ascent=font['hhea'].ascent,descent=font['hhea'].descent)
    family='Scaffold CJK Bold' if bold else 'Scaffold CJK'
    build.setupNameTable(dict(familyName=family,styleName='Regular',uniqueFontIdentifier=family,
        fullName=family,psName=family.replace(' ','')))
    build.setupOS2(sTypoAscender=font['hhea'].ascent,sTypoDescender=font['hhea'].descent,
        usWinAscent=max(0,font['hhea'].ascent),usWinDescent=max(0,-font['hhea'].descent))
    build.setupPost();build.setupMaxp();build.save(target)


