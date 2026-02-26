from __future__ import annotations

import logging
from pathlib import Path
from typing import Iterable
import xml.etree.ElementTree as ET

import httpx

from app.core.config import settings

logger = logging.getLogger("questgen.grobid")

TEI_NS = {"tei": "http://www.tei-c.org/ns/1.0"}


def extract_grobid_documents(file_path: str) -> list[dict]:
    if not settings.grobid_enabled:
        return []

    tei_xml = _fetch_grobid_tei(file_path)
    if not tei_xml:
        return []

    try:
        root = ET.fromstring(tei_xml)
    except ET.ParseError as exc:
        logger.warning("GROBID TEI parse failed.", exc_info=exc)
        return []

    title = _extract_title(root) or Path(file_path).stem
    body = root.find(".//tei:text/tei:body", TEI_NS)
    if body is None:
        return []

    documents: list[dict] = []
    for div in body.findall(".//tei:div", TEI_NS):
        section_title = _extract_section_heading(div)
        page_num = _extract_first_page(div)

        paragraphs = []
        for p in div.findall(".//tei:p", TEI_NS):
            text = _text_without_tags(p, skip={"formula", "figure", "table"})
            cleaned = _clean_whitespace(text)
            if cleaned:
                paragraphs.append(cleaned)

        if paragraphs:
            documents.append(
                {
                    "content": "\n\n".join(paragraphs),
                    "section": section_title,
                    "page_num": page_num,
                    "title": title,
                    "content_type": "text",
                }
            )

        for formula in div.findall(".//tei:formula", TEI_NS):
            formula_text = _clean_whitespace("".join(formula.itertext()))
            if formula_text:
                documents.append(
                    {
                        "content": f"Equation: {formula_text}",
                        "section": section_title,
                        "page_num": page_num,
                        "title": title,
                        "content_type": "equation",
                    }
                )

        for table in div.findall(".//tei:table", TEI_NS):
            table_text = _clean_whitespace("".join(table.itertext()))
            if table_text:
                documents.append(
                    {
                        "content": f"Table: {table_text}",
                        "section": section_title,
                        "page_num": page_num,
                        "title": title,
                        "content_type": "table",
                    }
                )

        for figure in div.findall(".//tei:figure", TEI_NS):
            caption = _extract_figure_caption(figure)
            graphic = _extract_figure_graphic(figure)
            if caption or graphic:
                content = "Figure"
                if caption:
                    content = f"Figure: {caption}"
                if graphic:
                    content = f"{content} (graphic: {graphic})"
                documents.append(
                    {
                        "content": content,
                        "section": section_title,
                        "page_num": page_num,
                        "title": title,
                        "content_type": "figure",
                    }
                )

    return documents


def _fetch_grobid_tei(file_path: str) -> str | None:
    url = settings.grobid_url.rstrip("/") + "/api/processFulltextDocument"
    timeout = settings.grobid_timeout_seconds
    try:
        with open(file_path, "rb") as file_handle:
            files = {"input": (Path(file_path).name, file_handle, "application/pdf")}
            response = httpx.post(url, files=files, timeout=timeout)
    except Exception as exc:
        logger.warning("GROBID request failed.", exc_info=exc)
        return None

    if response.status_code != 200:
        logger.warning("GROBID returned %s", response.status_code)
        return None
    return response.text


def _extract_title(root: ET.Element) -> str | None:
    title = root.find(".//tei:titleStmt/tei:title", TEI_NS)
    if title is not None and title.text:
        return title.text.strip()
    title = root.find(".//tei:sourceDesc//tei:title", TEI_NS)
    if title is not None and title.text:
        return title.text.strip()
    return None


def _extract_section_heading(div: ET.Element) -> str | None:
    head = div.find("./tei:head", TEI_NS)
    if head is not None:
        text = _clean_whitespace("".join(head.itertext()))
        if text:
            return text
    return None


def _extract_first_page(div: ET.Element) -> int | None:
    for pb in div.iter():
        if _strip_ns(pb.tag) == "pb":
            value = pb.attrib.get("n")
            if value:
                try:
                    return int(value)
                except ValueError:
                    return None
    return None


def _extract_figure_caption(figure: ET.Element) -> str | None:
    caption = figure.find(".//tei:figDesc", TEI_NS)
    if caption is not None:
        text = _clean_whitespace("".join(caption.itertext()))
        if text:
            return text
    head = figure.find(".//tei:head", TEI_NS)
    if head is not None:
        text = _clean_whitespace("".join(head.itertext()))
        if text:
            return text
    label = figure.find(".//tei:label", TEI_NS)
    if label is not None:
        text = _clean_whitespace("".join(label.itertext()))
        if text:
            return text
    return None


def _extract_figure_graphic(figure: ET.Element) -> str | None:
    graphic = figure.find(".//tei:graphic", TEI_NS)
    if graphic is None:
        return None
    return graphic.attrib.get("url")


def _text_without_tags(element: ET.Element, skip: set[str]) -> str:
    if _strip_ns(element.tag) in skip:
        return ""
    parts: list[str] = []
    if element.text:
        parts.append(element.text)
    for child in element:
        parts.append(_text_without_tags(child, skip))
        if child.tail:
            parts.append(child.tail)
    return "".join(parts)


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _clean_whitespace(text: str) -> str:
    return " ".join(text.split())
