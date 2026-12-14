#!/usr/bin/env python3
"""造一个最小可解析模板：1 master + 2 layout + 6 slide，覆盖四层 fallback。"""
from __future__ import annotations
import io, zipfile

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
DATE = (1980, 1, 1, 0, 0, 0)


def sp(sid, name, ph_type, idx, text, x=838200, y=1825625, cx=10515600, cy=1325563,
       sz=3200, color="tx1", srgb=None):
    fill = f'<a:srgbClr val="{srgb}"/>' if srgb else f'<a:schemeClr val="{color}"/>'
    ph = f'<p:ph type="{ph_type}" idx="{idx}"/>' if ph_type else ""
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{name}"/><p:cNvSpPr/><p:nvPr>{ph}</p:nvPr></p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
            f'<p:txBody><a:bodyPr/><a:lstStyle><a:lvl1pPr><a:defRPr sz="{sz}"><a:solidFill>{fill}</a:solidFill>'
            f'<a:latin typeface="Noto Sans CJK SC"/></a:defRPr></a:lvl1pPr></a:lstStyle>'
            f'<a:p><a:r><a:rPr lang="zh-CN" sz="{sz}"/><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>')


def slide_xml(shapes):
    return (f'<p:sld {NS}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/>'
            f'</p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            f'<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>{"".join(shapes)}'
            f'</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')


def theme():
    return ('<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="T">'
            '<a:themeElements><a:clrScheme name="T"><a:dk1><a:srgbClr val="000000"/></a:dk1>'
            '<a:lt1><a:srgbClr val="FFFFFF"/></a:lt1><a:dk2><a:srgbClr val="1F4E79"/></a:dk2>'
            '<a:lt2><a:srgbClr val="EEEEEE"/></a:lt2><a:accent1><a:srgbClr val="1F4E79"/></a:accent1>'
            '<a:accent2><a:srgbClr val="2F6DB3"/></a:accent2><a:accent3><a:srgbClr val="6B7280"/></a:accent3>'
            '<a:accent4><a:srgbClr val="B45309"/></a:accent4><a:accent5><a:srgbClr val="0F766E"/></a:accent5>'
            '<a:accent6><a:srgbClr val="7C3AED"/></a:accent6><a:hlink><a:srgbClr val="2F6DB3"/></a:hlink>'
            '<a:folHlink><a:srgbClr val="6B7280"/></a:folHlink></a:clrScheme>'
            '<a:fontScheme name="T"><a:majorFont><a:latin typeface="Noto Sans CJK SC"/>'
            '<a:ea typeface="Noto Sans CJK SC"/><a:cs typeface=""/></a:majorFont>'
            '<a:minorFont><a:latin typeface="Noto Sans CJK SC"/><a:ea typeface="Noto Sans CJK SC"/>'
            '<a:cs typeface=""/></a:minorFont></a:fontScheme>'
            '<a:fmtScheme name="T"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
            '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/>'
            '</a:solidFill></a:fillStyleLst><a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/>'
            '</a:solidFill></a:ln><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
            '<a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
            '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/>'
            '</a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
            '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill>'
            '<a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
            '</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>')


def master():
    shapes = (sp(2, "Title", "title", 0, "", 838200, 365125, 10515600, 1325563, 3200)
              + sp(3, "Body", "body", 1, "", 838200, 1825625, 10515600, 4351338, 2000)
              + sp(4, "Footer", "ftr", 10, "", 838200, 6400800, 6096000, 365125, 1000, srgb="595959")
              + sp(5, "SlideNum", "sldNum", 12, "", 10617200, 6400800, 914400, 365125, 1000, srgb="595959"))
    return (f'<p:sldMaster {NS}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/>'
            f'<p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            f'<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>{shapes}</p:spTree></p:cSld>'
            '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
            'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" '
            'folHlink="folHlink"/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/>'
            '<p:sldLayoutId id="2147483650" r:id="rId2"/></p:sldLayoutIdLst>'
            '<p:txStyles><p:titleStyle><a:lvl1pPr><a:defRPr sz="3200"/></a:lvl1pPr></p:titleStyle>'
            '<p:bodyStyle><a:lvl1pPr><a:defRPr sz="2000"/></a:lvl1pPr></p:bodyStyle>'
            '<p:otherStyle><a:lvl1pPr><a:defRPr sz="1800"/></a:lvl1pPr></p:otherStyle></p:txStyles></p:sldMaster>')


def layout(name, typ, shapes):
    return (f'<p:sldLayout {NS} type="{typ}" preserve="1"><p:cSld name="{name}"><p:spTree>'
            f'<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            f'<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/>'
            f'<a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>{shapes}</p:spTree></p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')


def main(path="examples/template.pptx"):
    pres = (f'<p:presentation {NS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/>'
            '</p:sldMasterIdLst><p:sldIdLst>'
            + "".join(f'<p:sldId id="{255 + i}" r:id="rId{i + 1}"/>' for i in range(1, 7))
            + '</p:sldIdLst><p:sldSz cx="12192000" cy="6858000" type="screen16x9"/>'
            '<p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
          '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>'
          '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
          '<Override PartName="/ppt/slideLayouts/slideLayout2.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
          '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
          + "".join(f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>' for i in range(1, 7))
          + '</Types>')
    parts = {"[Content_Types].xml": ct,
             "_rels/.rels": ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                             '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
                             '</Relationships>'),
             "ppt/presentation.xml": pres,
             "ppt/_rels/presentation.xml.rels": ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
                 + "".join(f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>' for i in range(1, 7))
                 + '</Relationships>'),
             "ppt/slideMasters/slideMaster1.xml": master(),
             "ppt/slideMasters/_rels/slideMaster1.xml.rels": ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
                 '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout2.xml"/>'
                 '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
                 '</Relationships>'),
             "ppt/theme/theme1.xml": theme(),
             "ppt/slideLayouts/slideLayout1.xml": layout("Title Slide", "title",
                 sp(2, "Title", "title", 0, "", 838200, 365125, 10515600, 1325563, 3200) + sp(3, "Subtitle", "subTitle", 1, "", 838200, 1825625, 10515600, 1350000, 2400)),
             "ppt/slideLayouts/slideLayout2.xml": layout("Content", "obj",
                 sp(2, "Title", "title", 0, "", 838200, 365125, 10515600, 1325563, 3200) + sp(3, "Body", "body", 1, "", 838200, 1825625, 10515600, 2600000, 2000)
                 + sp(4, "Picture", "pic", 6, "", 838200, 4600000, 5200000, 1600000, 1000)
                 + sp(5, "Table", "tbl", 7, "", 6300000, 4600000, 5000000, 1600000, 1000)
                 + sp(6, "Chart", "chart", 8, "", 838200, 6200000, 3000000, 500000, 1000)),
             }
    for i in range(1, 7):
        parts[f"ppt/slideLayouts/_rels/slideLayout{i}.xml.rels"] = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
            '</Relationships>')
    # slides
    s1 = slide_xml([sp(2, "Title", "title", 0, "模板解析示例")])
    s2 = slide_xml([sp(2, "Title", "title", 0, "内容页标题"), sp(3, "Body", "body", 1, "正文内容", 838200, 1825625, 10515600, 4351338, 2000),
                    sp(4, "Line", None, None, "", 838200, 6200000, 10515600, 12700, 1000)])
    s3 = slide_xml([sp(2, "Title", "title", 0, "缺 idx 的页"), sp(3, "Body", "body", 2, "idx=2 的正文", 838200, 1825625, 10515600, 4351338, 2000)])
    s4 = slide_xml([sp(2, "Title", "title", 0, "版式无 body"), sp(3, "Body", "body", 1, "跨版式回退", 838200, 1825625, 10515600, 4351338, 2000)])
    s5 = slide_xml([sp(2, "Title", "title", 0, "对象占位"), sp(3, "Obj", "obj", 5, "对象文本", 838200, 1825625, 10515600, 4351338, 2000)])
    s6 = slide_xml([sp(2, "Title", "title", 0, "表格占位"), sp(3, "Tbl", "tbl", 7, "表格文本", 838200, 1825625, 10515600, 4351338, 2000)])
    for i, sx in enumerate((s1, s2, s3, s4, s5, s6), 1):
        parts[f"ppt/slides/slide{i}.xml"] = sx
        layout_no = 1 if i in (1, 4, 6) else 2
        parts[f"ppt/slides/_rels/slide{i}.xml.rels"] = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout{layout_no}.xml"/>'
            '</Relationships>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(parts):
            info = zipfile.ZipInfo(name, date_time=DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, parts[name].encode("utf-8"))
    open(path, "wb").write(buf.getvalue())
    print(path, len(buf.getvalue()))


if __name__ == "__main__":
    import sys
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/template.pptx")
