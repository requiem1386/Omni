import io
import logging
import re
import uuid
from xml.sax.saxutils import escape

import arabic_reshaper
from bidi.algorithm import get_display
from django.conf import settings
from django.core.files.base import ContentFile
from django.urls import reverse
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)

from ai_engine.services.llm_router import LLMRouter
from toolkit.models import CreativeDocumentAsset, Tool
from toolkit.services.registry_instance import tool_registry
from toolkit.services.tool_registry import ToolDefinition, ToolNotFound


logger = logging.getLogger(__name__)

DOCUMENT_TOOL_NAME = "creative_studio.document.create"
PDF_TOOL_NAME = "creative_studio.pdf.create"

DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument."
    "wordprocessingml.document"
)
PDF_MIME = "application/pdf"

MAX_PROMPT_LENGTH = 12000
MAX_CONTENT_LENGTH = 100000
MAX_TITLE_LENGTH = 250

_FONT_NAME = "OmniArial"
_FONT_PATHS = (
    getattr(settings, "CREATIVE_STUDIO_PDF_FONT", ""),
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\tahoma.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
)


class CreativeDocumentError(Exception):
    pass


def _clean_title(value):
    if not isinstance(value, str) or not value.strip():
        return "Untitled Document"

    title = re.sub(r"[\x00-\x1f<>:\"/\\|?*]", "", value)
    title = " ".join(title.split()).strip(" .")

    if not title:
        return "Untitled Document"

    return title[:MAX_TITLE_LENGTH]


def _contains_rtl(value):
    return any(
        "\u0590" <= char <= "\u08ff"
        or "\ufb1d" <= char <= "\ufefc"
        for char in value
    )


def _shape_rtl(value):
    if not _contains_rtl(value):
        return value
    return get_display(arabic_reshaper.reshape(value))


def _set_run_font(run, font_name="Arial", size=11, bold=None):
    run.font.name = font_name
    run.font.size = Pt(size)

    if bold is not None:
        run.bold = bold

    rpr = run._element.get_or_add_rPr()
    fonts = rpr.rFonts

    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.insert(0, fonts)

    for key in ("ascii", "hAnsi", "cs", "eastAsia"):
        fonts.set(qn(f"w:{key}"), font_name)


def _set_paragraph_direction(paragraph, rtl):
    p_pr = paragraph._p.get_or_add_pPr()
    bidi = p_pr.find(qn("w:bidi"))

    if bidi is None:
        bidi = OxmlElement("w:bidi")
        p_pr.append(bidi)

    bidi.set(qn("w:val"), "1" if rtl else "0")
    paragraph.alignment = (
        WD_ALIGN_PARAGRAPH.RIGHT if rtl else WD_ALIGN_PARAGRAPH.LEFT
    )


def _build_docx(title, content):
    document = Document()
    section = document.sections[0]
    section.top_margin = Inches(0.75)
    section.bottom_margin = Inches(0.75)
    section.left_margin = Inches(0.85)
    section.right_margin = Inches(0.85)

    normal = document.styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(11)

    title_paragraph = document.add_paragraph()
    title_paragraph.style = document.styles["Title"]
    _set_paragraph_direction(title_paragraph, _contains_rtl(title))

    title_run = title_paragraph.add_run(title)
    _set_run_font(title_run, size=20, bold=True)

    document.add_paragraph()

    for raw_line in content.splitlines():
        line = raw_line.strip()

        if not line:
            document.add_paragraph()
            continue

        heading_match = re.match(r"^(#{1,3})\s+(.+)$", line)

        if heading_match:
            level = min(len(heading_match.group(1)), 3)
            text = heading_match.group(2).strip()
            paragraph = document.add_paragraph(
                style=f"Heading {level}"
            )
            _set_paragraph_direction(paragraph, _contains_rtl(text))
            run = paragraph.add_run(text)
            _set_run_font(
                run,
                size={1: 16, 2: 14, 3: 12}[level],
                bold=True,
            )
            continue

        bullet = re.match(r"^[-*]\s+(.+)$", line)
        if bullet:
            paragraph = document.add_paragraph(style="List Bullet")
            text = bullet.group(1)
        else:
            paragraph = document.add_paragraph()
            text = line

        _set_paragraph_direction(paragraph, _contains_rtl(text))
        run = paragraph.add_run(text)
        _set_run_font(run)

    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def _register_pdf_font():
    if _FONT_NAME in pdfmetrics.getRegisteredFontNames():
        return _FONT_NAME

    for path in _FONT_PATHS:
        if path and __import__("os").path.isfile(path):
            pdfmetrics.registerFont(TTFont(_FONT_NAME, path))
            return _FONT_NAME

    raise CreativeDocumentError(
        "No supported Unicode font was found for PDF generation."
    )


def _build_pdf(title, content):
    font_name = _register_pdf_font()
    output = io.BytesIO()

    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=20 * mm,
        leftMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        title=title,
        author="OmniAI",
    )

    title_style = ParagraphStyle(
        "OmniTitle",
        fontName=font_name,
        fontSize=18,
        leading=25,
        alignment=TA_RIGHT if _contains_rtl(title) else TA_LEFT,
        spaceAfter=16,
    )

    body_style = ParagraphStyle(
        "OmniBody",
        fontName=font_name,
        fontSize=10.5,
        leading=17,
        alignment=TA_RIGHT,
        wordWrap="RTL",
        spaceAfter=7,
    )

    heading_style = ParagraphStyle(
        "OmniHeading",
        fontName=font_name,
        fontSize=13,
        leading=19,
        alignment=TA_RIGHT,
        spaceBefore=9,
        spaceAfter=7,
    )

    story = [
        Paragraph(
            escape(_shape_rtl(title)),
            title_style,
        ),
        Spacer(1, 5),
    ]

    for raw_line in content.splitlines():
        line = raw_line.strip()

        if not line:
            story.append(Spacer(1, 5))
            continue

        heading = re.match(r"^#{1,3}\s+(.+)$", line)
        if heading:
            text = heading.group(1).strip()
            story.append(
                Paragraph(
                    escape(_shape_rtl(text)),
                    heading_style,
                )
            )
            continue

        bullet = re.match(r"^[-*]\s+(.+)$", line)
        if bullet:
            text = "• " + bullet.group(1).strip()
        else:
            text = line

        rtl = _contains_rtl(text)
        story.append(
            Paragraph(
                escape(_shape_rtl(text)),
                body_style if rtl else ParagraphStyle(
                    "OmniLTR",
                    parent=body_style,
                    alignment=TA_LEFT,
                    wordWrap=None,
                ),
            )
        )

    document.build(story)
    return output.getvalue()


def _save_document(
    *,
    user,
    title,
    document_type,
    content,
    prompt,
    provider="internal",
    model="",
):
    if document_type == "docx":
        file_bytes = _build_docx(title, content)
        mime_type = DOCX_MIME
    elif document_type == "pdf":
        file_bytes = _build_pdf(title, content)
        mime_type = PDF_MIME
    else:
        raise CreativeDocumentError("Unsupported document type.")

    asset = CreativeDocumentAsset(
        id=uuid.uuid4(),
        user=user,
        title=title,
        document_type=document_type,
        prompt=prompt or "",
        provider=provider,
        model=model or "",
        mime_type=mime_type,
        file_size=len(file_bytes),
    )

    filename = f"{asset.pk}.{document_type}"

    try:
        asset.file.save(
            filename,
            ContentFile(file_bytes),
            save=False,
        )
        asset.save()
    except Exception:
        if asset.file:
            asset.file.delete(save=False)
        raise

    return {
        "asset_id": str(asset.pk),
        "title": title,
        "document_type": document_type,
        "filename": f"{title}.{document_type}",
        "mime_type": mime_type,
        "file_size": asset.file_size,
        "file_url": reverse(
            "creative-document-file",
            kwargs={"asset_id": asset.pk},
        ),
    }


def _document_generate_handler(*, user, input_data):
    if not isinstance(input_data, dict):
        raise ValueError("input_data must be a dictionary.")

    prompt = input_data.get("prompt")
    if (
        not isinstance(prompt, str)
        or not prompt.strip()
        or len(prompt) > MAX_PROMPT_LENGTH
    ):
        raise ValueError("A valid document prompt is required.")

    title = _clean_title(input_data.get("title"))
    tone = input_data.get("tone", "professional")
    language = input_data.get("language", "same_as_prompt")
    length = input_data.get("length", "medium")
    provider = input_data.get("provider")

    if tone not in {"professional", "formal", "friendly", "academic", "simple"}:
        raise ValueError("Unsupported document tone.")

    if length not in {"short", "medium", "long"}:
        raise ValueError("Unsupported document length.")

    if language not in {"same_as_prompt", "English", "Persian"}:
        raise ValueError("Unsupported document language.")

    if provider is not None and provider not in {"zai", "cloudflare"}:
        raise ValueError("Unsupported cloud provider.")

    system_prompt = """
You are OmniAI's professional document writer.
Create complete, useful, well-structured documents.
Follow the requested language, topic, tone and length.
Use clear headings when appropriate.
Do not invent citations, statistics or factual claims.
Return only the document body, without discussing file generation.
"""

    generation_prompt = f"""
Create a document based on this request:

{prompt.strip()}

Title: {title}
Language: {language}
Tone: {tone}
Length: {length}

Use Markdown-style headings when appropriate.
"""

    content = LLMRouter().generate_cloud(
        prompt=generation_prompt,
        system_prompt=system_prompt,
        provider_name=provider,
    )

    if not isinstance(content, str) or not content.strip():
        raise CreativeDocumentError("The cloud provider returned empty content.")

    content = content.strip()

    if len(content) > MAX_CONTENT_LENGTH:
        raise CreativeDocumentError("Generated document is too large.")

    artifact = _save_document(
        user=user,
        title=title,
        document_type="docx",
        content=content,
        prompt=prompt.strip(),
        provider=provider or "cloud",
    )

    return {
        **artifact,
        "content": content,
        "provider": provider or "cloud",
    }


def _pdf_create_handler(*, user, input_data):
    if not isinstance(input_data, dict):
        raise ValueError("input_data must be a dictionary.")

    raw_content = input_data.get("content")
    prompt = input_data.get("prompt")

    # Ready-made content is converted directly.
    # A prompt is first expanded into a complete document by cloud AI.
    has_content = isinstance(raw_content, str) and bool(raw_content.strip())

    if has_content:
        content = raw_content.strip()
        if len(content) > MAX_CONTENT_LENGTH:
            raise ValueError("PDF content is too large.")
        source_prompt = prompt.strip() if isinstance(prompt, str) else content[:MAX_PROMPT_LENGTH]
        provider = input_data.get("provider")
    else:
        if (
            not isinstance(prompt, str)
            or not prompt.strip()
            or len(prompt) > MAX_PROMPT_LENGTH
        ):
            raise ValueError("A valid PDF generation prompt is required.")

        tone = input_data.get("tone", "professional")
        language = input_data.get("language", "same_as_prompt")
        length = input_data.get("length", "medium")
        provider = input_data.get("provider")

        if tone not in {"professional", "formal", "friendly", "academic", "simple"}:
            raise ValueError("Unsupported document tone.")

        if length not in {"short", "medium", "long"}:
            raise ValueError("Unsupported document length.")

        if language not in {"same_as_prompt", "English", "Persian"}:
            raise ValueError("Unsupported document language.")

        if provider is not None and provider not in {"zai", "cloudflare"}:
            raise ValueError("Unsupported cloud provider.")

        system_prompt = """
You are OmniAI's professional document writer.
Create complete, useful, detailed and well-structured documents.
Follow the requested language, topic, tone and length.
Use clear headings and meaningful sections.
Do not merely repeat or summarize the user's prompt.
Do not discuss PDF generation or file creation.
Do not invent citations, statistics or factual claims.
Return only the complete document body.
"""

        generation_prompt = f"""
Create a complete document based on this request:

{prompt.strip()}

Title: {_clean_title(input_data.get("title"))}
Language: {language}
Tone: {tone}
Length: {length}

Write the actual requested material, not the instructions above.
Use Markdown-style headings when appropriate.
"""

        content = LLMRouter().generate_cloud(
            prompt=generation_prompt,
            system_prompt=system_prompt,
            provider_name=provider,
        )

        if not isinstance(content, str) or not content.strip():
            raise CreativeDocumentError(
                "The cloud provider returned empty PDF content."
            )

        content = content.strip()
        source_prompt = prompt.strip()

        if len(content) > MAX_CONTENT_LENGTH:
            raise CreativeDocumentError("Generated PDF content is too large.")

    title = _clean_title(input_data.get("title"))

    artifact = _save_document(
        user=user,
        title=title,
        document_type="pdf",
        content=content,
        prompt=source_prompt[:MAX_PROMPT_LENGTH],
        provider=provider or "cloud",
    )

    return {
        **artifact,
        "content": content,
        "provider": provider or "cloud",
    }


def register_creative_document_tools():
    definitions = (
        ToolDefinition(
            name=DOCUMENT_TOOL_NAME,
            display_name="Creative Studio Document Creation",
            description=(
                "Generate professional document content using cloud AI "
                "and save it as a downloadable DOCX file."
            ),
            category="creative_studio",
            risk_level=Tool.RiskLevel.LOW,
            requires_confirmation=False,
            handler=_document_generate_handler,
        ),
        ToolDefinition(
            name=PDF_TOOL_NAME,
            display_name="Creative Studio PDF Creator",
            description=(
                "Create a downloadable PDF from user-provided text "
                "with Persian and English font support."
            ),
            category="creative_studio",
            risk_level=Tool.RiskLevel.LOW,
            requires_confirmation=False,
            handler=_pdf_create_handler,
        ),
    )

    registered = []

    for definition in definitions:
        Tool.objects.get_or_create(
            name=definition.name,
            defaults={
                "display_name": definition.display_name,
                "description": definition.description,
                "category": definition.category,
                "risk_level": definition.risk_level,
                "requires_confirmation": definition.requires_confirmation,
                "is_enabled": True,
            },
        )

        try:
            tool_registry.get_handler(definition.name)
        except ToolNotFound:
            tool_registry.register_existing(definition)

        registered.append(definition.name)

    return registered
