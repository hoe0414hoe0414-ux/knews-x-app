"""생성한 사진에 메타데이터를 넣는다.

- JPG 안에 EXIF(윈도 탐색기 '자세히' 탭에 보임)와 XMP(Adobe 프로그램·스톡 사이트가 읽음)를 함께 넣는다.
- 같은 내용을 <id>.json, 그리고 사용자의 스톡 업로더 '메타데이터.csv'와 같은 열 형식의 <id>.csv 로도 남긴다.
- AI로 만든 사진이라는 표시(IPTC DigitalSourceType = trainedAlgorithmicMedia)를 넣는다.
"""
import csv
import datetime as dt
import io
import re
import struct
from xml.sax.saxutils import escape

CREATOR = "K-Moneyman"
AI_SOURCE = "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"
STYLE_WORDS = {"clean", "editorial", "illustration", "landscape", "format", "minimal", "flat", "style", "gentle",
               "texture", "palette", "soft", "muted", "stylised", "stylized", "no", "text", "logos", "real", "people"}
STOP = {"a", "an", "the", "and", "or", "of", "in", "on", "at", "to", "from", "with", "behind", "inside", "over", "into",
        "its", "it", "is", "are", "one", "two", "small", "broad", "rows", "row", "stands", "stand", "fly", "flies", "lift",
        "lifts", "spills", "out", "against", "like", "that", "this", "as", "by", "for", "left", "right", "pale", "sky"}


def _clean_prompt(prompt):
    p = re.sub(r"\s*no text, no logos, no real people\.?\s*$", "", prompt.strip(), flags=re.I)
    p = re.sub(r"^\s*clean editorial illustration,?\s*landscape format\.?\s*", "", p, flags=re.I)
    return p.strip()


def build_meta(post, model, created_at):
    """시트의 사진 제목(Q)·키워드(R)를 쓰고, 없으면 프롬프트에서 만든다."""
    prompt = (post.get("image_prompt") or "").strip()
    scene = _clean_prompt(prompt)
    title = (post.get("image_title") or "").strip()
    if not title:
        first = re.split(r"(?<=[.;:])\s", scene, maxsplit=1)[0].rstrip(".;:")
        title = first[:1].upper() + first[1:]
        if len(title) > 100:
            title = title[:100].rsplit(" ", 1)[0]
    kws = [k.strip().lower() for k in re.split(r"[,;]", post.get("image_keywords") or "") if k.strip()]
    if not kws:
        words = re.findall(r"[a-zA-Z][a-zA-Z-]{2,}", scene.lower())
        kws = [w for w in dict.fromkeys(words) if w not in STOP and w not in STYLE_WORDS]
        base = ["south korea", "korea", "economy", "finance", "business", "editorial illustration"]
        cat = post.get("category", "")
        if "주식" in cat:
            base[2:2] = ["stock market", "investment"]
        if "가상자산" in cat:
            base[2:2] = ["cryptocurrency", "digital assets"]
        kws = list(dict.fromkeys(kws + base))
    kws = kws[:49]
    return {
        "file": f"{post['id']}.jpg",
        "title": title,
        "description": scene or title,
        "keywords": kws,
        "creator": CREATOR,
        "ai_generated": True,
        "digital_source_type": AI_SOURCE,
        "model": model,
        "created_at": created_at,
        "adobe_category": str(post.get("image_category") or "3").strip() or "3",   # 3 = Business
        "people": "아니오",
        "tool": "openai-api",
        "post_title_ko": post.get("title_ko", ""),
        "category": post.get("category", ""),
        "prompt": prompt,
    }


def _xmp(meta):
    e = lambda s: escape(str(s), {'"': "&quot;"})
    created = meta.get("created_at") or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    bag = "".join(f"<rdf:li>{e(k)}</rdf:li>" for k in meta["keywords"])
    xml = (
        '<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:xmp="http://ns.adobe.com/xap/1.0/"'
        ' xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/" xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/"'
        f' photoshop:Headline="{e(meta["title"])}" xmp:CreatorTool="{e("OpenAI " + str(meta.get("model") or ""))}"'
        f' xmp:CreateDate="{e(created)}" Iptc4xmpExt:DigitalSourceType="{AI_SOURCE}">'
        f'<dc:title><rdf:Alt><rdf:li xml:lang="x-default">{e(meta["title"])}</rdf:li></rdf:Alt></dc:title>'
        f'<dc:description><rdf:Alt><rdf:li xml:lang="x-default">{e(meta["description"])}</rdf:li></rdf:Alt></dc:description>'
        f'<dc:subject><rdf:Bag>{bag}</rdf:Bag></dc:subject>'
        f'<dc:creator><rdf:Seq><rdf:li>{e(meta["creator"])}</rdf:li></rdf:Seq></dc:creator>'
        '</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>'
    )
    return xml.encode("utf-8")


def _exif(meta):
    from PIL import Image
    ex = Image.Exif()
    ascii_ = lambda s: s.encode("ascii", "ignore").decode()
    ex[0x010E] = ascii_(meta["title"])                       # ImageDescription
    ex[0x013B] = meta["creator"]                             # Artist
    ex[0x0131] = ascii_("OpenAI " + str(meta.get("model") or ""))  # Software
    try:
        t = dt.datetime.fromisoformat(meta.get("created_at") or "")
        ex[0x0132] = t.strftime("%Y:%m:%d %H:%M:%S")          # DateTime
    except ValueError:
        pass
    u16 = lambda s: s.encode("utf-16-le") + b"\x00\x00"
    ex[0x9C9B] = u16(meta["title"])                          # XPTitle (윈도)
    ex[0x9C9F] = u16(meta["title"])                          # XPSubject
    ex[0x9C9E] = u16(";".join(meta["keywords"]))             # XPKeywords
    ex[0x9C9C] = u16("AI-generated image. " + meta["description"])  # XPComment
    ex[0x9C9D] = u16(meta["creator"])                        # XPAuthor
    return ex.tobytes()                                      # b"Exif\0\0" + TIFF


def embed(jpg, meta):
    """JPG 바이트에서 기존 APP1(EXIF/XMP)을 빼고 새 메타데이터를 넣는다. 사진은 다시 압축하지 않는다."""
    if jpg[:2] != b"\xff\xd8":
        raise ValueError("JPEG가 아님")
    i, head, rest = 2, [], b""
    while i < len(jpg):
        if jpg[i] != 0xFF:
            raise ValueError("JPEG 구조 오류")
        marker = jpg[i + 1]
        if marker == 0xDA or marker == 0xD9:          # 이미지 데이터 시작 → 나머지는 그대로
            rest = jpg[i:]
            break
        length = struct.unpack(">H", jpg[i + 2:i + 4])[0]
        seg = jpg[i:i + 2 + length]
        if marker != 0xE1:                             # 기존 EXIF/XMP는 버린다
            head.append(seg)
        i += 2 + length
    seg = lambda payload: b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    exif = seg(_exif(meta))
    xmp = seg(b"http://ns.adobe.com/xap/1.0/\x00" + _xmp(meta))
    app0 = [s for s in head if s[1] == 0xE0]
    others = [s for s in head if s[1] != 0xE0]
    return b"\xff\xd8" + b"".join(app0) + exif + xmp + b"".join(others) + rest


CSV_HEADER = ["파일명", "제목", "설명", "키워드", "AI생성", "생성도구", "프롬프트", "인물포함", "Adobe카테고리"]


def to_csv(meta):
    """사용자의 '생성된 사진/메타데이터.csv'와 같은 열 순서로 한 줄짜리 CSV를 만든다."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_HEADER)
    w.writerow([meta["file"], meta["title"], meta["description"], ", ".join(meta["keywords"]), "예",
                meta.get("tool", "openai-api"), meta.get("prompt", ""), meta.get("people", "아니오"), meta.get("adobe_category", "3")])
    return "\ufeff" + buf.getvalue()


def has_meta(jpg):
    return b"http://ns.adobe.com/xap/1.0/\x00" in jpg[:70000]
