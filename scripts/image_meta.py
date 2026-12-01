"""생성한 사진에 메타데이터를 넣는다.

스톡 사진 정보의 기준은 사용자의 '스톡 AI 스튜디오'(저장소 picture-upload-program)의 메타데이터.csv다.
- <id>.csv: 메타데이터.csv와 같은 열의 한 줄. 이 앱만 아는 칸(AI생성·생성도구·프롬프트)만 채운다.
  제목·설명·키워드·인물포함·Adobe카테고리는 비워 두어 스톡 AI 스튜디오의 AI 자동 입력이 사진을 보고 채우게 한다.
  뉴스 내용(시장 반등, 수출 기록 등)이 키워드에 들어가면 Adobe의 '실제 뉴스 사건 암시 금지'와
  '사진에 없는 주장 금지'(사용자의 반려 줄이기 규칙)에 걸리기 때문이다.
  스톡 AI 스튜디오가 드라이브에서 이 파일을 메타데이터.csv에 합친 뒤 휴지통으로 보낸다.
- JPG 안에는 AI 생성 표시(IPTC DigitalSourceType = trainedAlgorithmicMedia)와 만든 사람·도구만 넣는다.
  제목·키워드는 넣지 않는다. 스톡 AI 스튜디오가 업로드 묶음을 만들 때 메타데이터.csv 값을 IPTC로 넣는데,
  다른 값이 XMP에 남아 있으면 스톡 사이트가 어느 쪽을 읽을지 알 수 없다.
"""
import csv
import datetime as dt
import io
import struct
from xml.sax.saxutils import escape

CREATOR = "K-Moneyman"
TOOL = "openai-api"            # 스톡 AI 스튜디오의 [ai_tools] allowed 값
AI_SOURCE = "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"
META_VERSION = "2"             # 바꾸면 이미 만든 사진에도 다시 넣는다
NS = "https://hoe0414hoe0414-ux.github.io/knews-x-app/ns/1.0/"


def build_meta(post, model, created_at):
    return {
        "file": f"{post['id']}.jpg",
        "ai_generated": True,
        "tool": TOOL,
        "prompt": (post.get("image_prompt") or "").strip(),
        "model": model,
        "created_at": created_at,
        "creator": CREATOR,
        "digital_source_type": AI_SOURCE,
        "post_title_ko": post.get("title_ko", ""),
        "category": post.get("category", ""),
        "meta_version": META_VERSION,
    }


def _xmp(meta):
    e = lambda s: escape(str(s), {'"': "&quot;"})
    created = meta.get("created_at") or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    xml = (
        '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:xmp="http://ns.adobe.com/xap/1.0/"'
        f' xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/" xmlns:km="{NS}"'
        f' xmp:CreatorTool="{e("OpenAI " + str(meta.get("model") or ""))}"'
        f' xmp:CreateDate="{e(created)}" Iptc4xmpExt:DigitalSourceType="{AI_SOURCE}" km:MetaVersion="{META_VERSION}">'
        f'<dc:creator><rdf:Seq><rdf:li>{e(meta["creator"])}</rdf:li></rdf:Seq></dc:creator>'
        '</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>'
    )
    return xml.encode("utf-8")


def _exif(meta):
    from PIL import Image
    ex = Image.Exif()
    ex[0x013B] = meta["creator"]                                            # Artist
    ex[0x0131] = ("OpenAI " + str(meta.get("model") or "")).encode("ascii", "ignore").decode()  # Software
    try:
        t = dt.datetime.fromisoformat(meta.get("created_at") or "")
        ex[0x0132] = t.strftime("%Y:%m:%d %H:%M:%S")                        # DateTime
    except ValueError:
        pass
    u16 = lambda s: s.encode("utf-16-le") + b"\x00\x00"
    ex[0x9C9C] = u16("AI-generated image (OpenAI API)")                     # XPComment (윈도)
    ex[0x9C9D] = u16(meta["creator"])                                       # XPAuthor (윈도)
    return ex.tobytes()                                                     # b"Exif\0\0" + TIFF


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
    """스톡 AI 스튜디오의 메타데이터.csv와 같은 열의 한 줄짜리 CSV(UTF-8 BOM). 이 앱만 아는 칸만 채운다."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(CSV_HEADER)
    w.writerow([meta["file"], "", "", "", "예", meta.get("tool", TOOL), meta.get("prompt", ""), "", ""])
    return "\ufeff" + buf.getvalue()


def has_meta(jpg):
    """지금 형식(META_VERSION)의 메타데이터가 들어 있는지."""
    return f'km:MetaVersion="{META_VERSION}"'.encode() in jpg[:70000]
