"""
Unified document parser supporting multiple file formats.
Supports: PDF, TXT, DOC, DOCX with optional OCR for scanned PDFs.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from uuid import UUID, uuid4
from enum import Enum

import fitz  # PyMuPDF for PDF
from pydantic import BaseModel

from services.shared.schemas.citation import SourceDocument
from services.shared.utils import get_logger

logger = get_logger(__name__)


class DocumentFormat(str, Enum):
    """Supported document formats."""
    PDF = "pdf"
    TXT = "txt"
    DOC = "doc"
    DOCX = "docx"
    UNKNOWN = "unknown"


@dataclass
class TextSpan:
    """Text span with byte-level position tracking."""
    text: str
    start_byte: int
    end_byte: int
    page_number: int
    paragraph_index: int


class ParsedDocument(BaseModel):
    """Result of document parsing with text and metadata."""
    document_id: UUID
    source_path: str
    document_format: DocumentFormat
    total_pages: int
    total_bytes: int
    content_hash: str
    full_text: str
    spans: list[TextSpan]
    ocr_applied: bool = False  # Whether OCR was used


class DocumentParser:
    """
    Unified document parser supporting multiple formats.
    Handles PDF (digital + scanned), TXT, DOC, DOCX.
    """

    def __init__(self, enable_ocr: bool = False, aws_credentials: Optional[dict] = None) -> None:
        """
        Initialize document parser.

        Args:
            enable_ocr: Enable OCR for scanned PDFs
            aws_credentials: AWS credentials for Textract (if OCR enabled)
        """
        self.logger = logger.bind(component="DocumentParser")
        self.enable_ocr = enable_ocr
        self.aws_credentials = aws_credentials or {}

        if enable_ocr:
            self.logger.info("ocr_enabled", service="amazon_textract")

    def parse_document(self, file_path: Path) -> ParsedDocument:
        """
        Parse any supported document format.

        Args:
            file_path: Path to document file

        Returns:
            ParsedDocument with extracted text

        Raises:
            FileNotFoundError: If file doesn't exist
            ValueError: If format unsupported or parsing fails
        """
        if not file_path.exists():
            raise FileNotFoundError(f"Document not found: {file_path}")

        # Detect format
        doc_format = self._detect_format(file_path)

        self.logger.info(
            "parsing_document",
            path=str(file_path),
            format=doc_format.value
        )

        # Route to appropriate parser
        if doc_format == DocumentFormat.PDF:
            return self._parse_pdf(file_path)
        elif doc_format == DocumentFormat.TXT:
            return self._parse_txt(file_path)
        elif doc_format in (DocumentFormat.DOC, DocumentFormat.DOCX):
            return self._parse_doc(file_path)
        else:
            raise ValueError(f"Unsupported document format: {doc_format}")

    def _detect_format(self, file_path: Path) -> DocumentFormat:
        """Detect document format from extension."""
        suffix = file_path.suffix.lower()

        format_map = {
            ".pdf": DocumentFormat.PDF,
            ".txt": DocumentFormat.TXT,
            ".doc": DocumentFormat.DOC,
            ".docx": DocumentFormat.DOCX,
        }

        return format_map.get(suffix, DocumentFormat.UNKNOWN)

    def _parse_pdf(self, pdf_path: Path) -> ParsedDocument:
        """
        Parse PDF file with optional OCR for scanned documents.

        Args:
            pdf_path: Path to PDF

        Returns:
            ParsedDocument
        """
        try:
            doc = fitz.open(pdf_path)

            # First try digital extraction
            first_page_text = doc[0].get_text("text") if len(doc) > 0 else ""

            # Check if PDF appears to be scanned (very little text)
            is_scanned = len(first_page_text.strip()) < 50 and self.enable_ocr

            if is_scanned:
                self.logger.warning(
                    "scanned_pdf_detected",
                    path=str(pdf_path),
                    ocr_enabled=self.enable_ocr
                )
                doc.close()

                if self.enable_ocr:
                    # Use OCR (Amazon Textract)
                    return self._parse_pdf_with_ocr(pdf_path)
                else:
                    # Return limited text with warning
                    self.logger.warning("ocr_disabled_low_text_extracted")

            # Digital PDF extraction
            spans: list[TextSpan] = []
            full_text_parts: list[str] = []
            current_byte_offset = 0
            total_pages = len(doc)

            for page_num in range(total_pages):
                page = doc[page_num]
                page_text = page.get_text("text")

                # Split into paragraphs
                paragraphs = self._split_into_paragraphs(page_text)

                for para_idx, para_text in enumerate(paragraphs):
                    if not para_text.strip():
                        continue

                    para_bytes = para_text.encode("utf-8")
                    start_byte = current_byte_offset
                    end_byte = start_byte + len(para_bytes)

                    span = TextSpan(
                        text=para_text,
                        start_byte=start_byte,
                        end_byte=end_byte,
                        page_number=page_num + 1,
                        paragraph_index=para_idx,
                    )
                    spans.append(span)
                    full_text_parts.append(para_text)

                    current_byte_offset = end_byte

            doc.close()

            # Combine full text
            full_text = "\n\n".join(full_text_parts)
            full_text_bytes = full_text.encode("utf-8")
            content_hash = hashlib.sha256(full_text_bytes).hexdigest()

            self.logger.info(
                "pdf_parsed",
                pages=total_pages,
                spans=len(spans),
                bytes=len(full_text_bytes),
                ocr_applied=False
            )

            return ParsedDocument(
                document_id=uuid4(),
                source_path=str(pdf_path),
                document_format=DocumentFormat.PDF,
                total_pages=total_pages,
                total_bytes=len(full_text_bytes),
                content_hash=content_hash,
                full_text=full_text,
                spans=spans,
                ocr_applied=False
            )

        except Exception as e:
            self.logger.error("pdf_parse_error", path=str(pdf_path), error=str(e))
            raise ValueError(f"Failed to parse PDF: {e}") from e

    def _parse_pdf_with_ocr(self, pdf_path: Path) -> ParsedDocument:
        """
        Parse scanned PDF using Amazon Textract OCR.

        Args:
            pdf_path: Path to scanned PDF

        Returns:
            ParsedDocument with OCR text
        """
        self.logger.info("ocr_parsing", path=str(pdf_path))

        try:
            # Import Textract OCR helper
            from services.ingest.textract_ocr import TextractOCR

            # Initialize Textract
            ocr = TextractOCR(
                aws_access_key_id=self.aws_credentials.get('access_key_id'),
                aws_secret_access_key=self.aws_credentials.get('secret_access_key'),
                aws_region=self.aws_credentials.get('region', 'us-east-1')
            )

            # Extract text using Textract
            result = ocr.extract_text_from_pdf(pdf_path)

            full_text = result['full_text']
            avg_confidence = result['confidence']

            # Create spans from OCR text
            spans = self._create_spans_from_text(full_text, page_number=1)
            full_text_bytes = full_text.encode("utf-8")
            content_hash = hashlib.sha256(full_text_bytes).hexdigest()

            self.logger.info(
                "ocr_complete",
                path=str(pdf_path),
                text_length=len(full_text),
                confidence=avg_confidence,
                ocr_applied=True
            )

            return ParsedDocument(
                document_id=uuid4(),
                source_path=str(pdf_path),
                document_format=DocumentFormat.PDF,
                total_pages=1,  # Textract returns combined text
                total_bytes=len(full_text_bytes),
                content_hash=content_hash,
                full_text=full_text,
                spans=spans,
                ocr_applied=True
            )

        except ImportError as e:
            self.logger.error("import_error", error=str(e))
            raise ValueError(
                "boto3 required for OCR. Install with: pip install boto3"
            )
        except Exception as e:
            self.logger.error("ocr_error", path=str(pdf_path), error=str(e))
            raise ValueError(f"OCR failed: {e}") from e

    def _parse_txt(self, txt_path: Path) -> ParsedDocument:
        """
        Parse plain text file.

        Args:
            txt_path: Path to TXT file

        Returns:
            ParsedDocument
        """
        try:
            # Read text file
            with open(txt_path, 'r', encoding='utf-8') as f:
                full_text = f.read()

            # Create spans
            spans = self._create_spans_from_text(full_text, page_number=1)

            full_text_bytes = full_text.encode("utf-8")
            content_hash = hashlib.sha256(full_text_bytes).hexdigest()

            self.logger.info(
                "txt_parsed",
                path=str(txt_path),
                spans=len(spans),
                bytes=len(full_text_bytes)
            )

            return ParsedDocument(
                document_id=uuid4(),
                source_path=str(txt_path),
                document_format=DocumentFormat.TXT,
                total_pages=1,
                total_bytes=len(full_text_bytes),
                content_hash=content_hash,
                full_text=full_text,
                spans=spans,
                ocr_applied=False
            )

        except Exception as e:
            self.logger.error("txt_parse_error", path=str(txt_path), error=str(e))
            raise ValueError(f"Failed to parse TXT: {e}") from e

    def _parse_doc(self, doc_path: Path) -> ParsedDocument:
        """
        Parse DOC/DOCX file using python-docx.

        Args:
            doc_path: Path to DOC/DOCX file

        Returns:
            ParsedDocument
        """
        try:
            # Import python-docx
            try:
                from docx import Document
            except ImportError:
                raise ValueError(
                    "python-docx required for DOC/DOCX files. "
                    "Install with: pip install python-docx"
                )

            # Read document
            doc = Document(doc_path)

            # Extract paragraphs
            paragraphs = [para.text for para in doc.paragraphs if para.text.strip()]
            full_text = "\n\n".join(paragraphs)

            # Create spans
            spans = self._create_spans_from_text(full_text, page_number=1)

            full_text_bytes = full_text.encode("utf-8")
            content_hash = hashlib.sha256(full_text_bytes).hexdigest()

            doc_format = DocumentFormat.DOCX if doc_path.suffix.lower() == ".docx" else DocumentFormat.DOC

            self.logger.info(
                "doc_parsed",
                path=str(doc_path),
                format=doc_format.value,
                paragraphs=len(paragraphs),
                bytes=len(full_text_bytes)
            )

            return ParsedDocument(
                document_id=uuid4(),
                source_path=str(doc_path),
                document_format=doc_format,
                total_pages=1,  # DOC doesn't have page numbers
                total_bytes=len(full_text_bytes),
                content_hash=content_hash,
                full_text=full_text,
                spans=spans,
                ocr_applied=False
            )

        except Exception as e:
            self.logger.error("doc_parse_error", path=str(doc_path), error=str(e))
            raise ValueError(f"Failed to parse DOC/DOCX: {e}") from e

    def _split_into_paragraphs(self, text: str) -> list[str]:
        """Split text into paragraphs."""
        paragraphs = text.split("\n\n")

        result = []
        for para in paragraphs:
            if len(para) > 1000:  # Long paragraph
                sub_paras = para.split("\n")
                result.extend([p for p in sub_paras if p.strip()])
            else:
                if para.strip():
                    result.append(para)

        return result

    def _create_spans_from_text(self, full_text: str, page_number: int = 1) -> list[TextSpan]:
        """
        Create text spans from plain text.

        Args:
            full_text: Full document text
            page_number: Page number (default 1 for non-PDF)

        Returns:
            List of TextSpan objects
        """
        paragraphs = self._split_into_paragraphs(full_text)

        spans: list[TextSpan] = []
        current_byte_offset = 0

        for para_idx, para_text in enumerate(paragraphs):
            if not para_text.strip():
                continue

            para_bytes = para_text.encode("utf-8")
            start_byte = current_byte_offset
            end_byte = start_byte + len(para_bytes)

            span = TextSpan(
                text=para_text,
                start_byte=start_byte,
                end_byte=end_byte,
                page_number=page_number,
                paragraph_index=para_idx,
            )
            spans.append(span)

            current_byte_offset = end_byte + 2  # +2 for "\n\n" separator

        return spans

    def create_source_document(
        self,
        parsed_doc: ParsedDocument,
        doc_type: str,
        doc_name: str
    ) -> SourceDocument:
        """
        Create a SourceDocument schema from parsed document.

        Args:
            parsed_doc: Parsed document
            doc_type: Type of document (e.g., "policy", "denial")
            doc_name: Human-readable name

        Returns:
            SourceDocument instance
        """
        return SourceDocument(
            document_id=parsed_doc.document_id,
            document_type=doc_type,
            document_path=parsed_doc.source_path,
            document_name=doc_name,
            total_bytes=parsed_doc.total_bytes,
            total_pages=parsed_doc.total_pages,
            content_hash=parsed_doc.content_hash,
        )
