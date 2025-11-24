"""
Amazon Textract OCR integration for scanned PDFs.
Extracts text from images and scanned documents.
"""

import os
from pathlib import Path
from typing import Optional
import boto3
from botocore.exceptions import ClientError, BotoCoreError

from services.shared.utils import get_logger

logger = get_logger(__name__)


class TextractOCR:
    """
    Amazon Textract OCR service wrapper.
    Handles text extraction from scanned PDFs and images.
    """

    def __init__(
        self,
        aws_access_key_id: Optional[str] = None,
        aws_secret_access_key: Optional[str] = None,
        aws_region: str = "us-east-1"
    ) -> None:
        """
        Initialize Textract client.

        Args:
            aws_access_key_id: AWS access key (or from env)
            aws_secret_access_key: AWS secret key (or from env)
            aws_region: AWS region
        """
        self.logger = logger.bind(component="TextractOCR")

        # Get credentials from args or environment
        self.access_key = aws_access_key_id or os.getenv("AWS_ACCESS_KEY_ID")
        self.secret_key = aws_secret_access_key or os.getenv("AWS_SECRET_ACCESS_KEY")
        self.region = aws_region or os.getenv("AWS_REGION", "us-east-1")

        if not self.access_key or not self.secret_key:
            raise ValueError(
                "AWS credentials not found. Set AWS_ACCESS_KEY_ID and "
                "AWS_SECRET_ACCESS_KEY environment variables."
            )

        # Initialize boto3 client
        try:
            self.client = boto3.client(
                'textract',
                aws_access_key_id=self.access_key,
                aws_secret_access_key=self.secret_key,
                region_name=self.region
            )
            self.logger.info("textract_client_initialized", region=self.region)
        except (ClientError, BotoCoreError) as e:
            self.logger.error("textract_init_error", error=str(e))
            raise ValueError(f"Failed to initialize Textract client: {e}") from e

    def extract_text_from_pdf(self, pdf_path: Path) -> dict:
        """
        Extract text from a PDF file using Textract.

        Args:
            pdf_path: Path to PDF file

        Returns:
            Dictionary with:
                - full_text: Extracted text
                - blocks: List of text blocks with metadata
                - confidence: Average confidence score
        """
        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF not found: {pdf_path}")

        self.logger.info("extracting_text_from_pdf", path=str(pdf_path))

        try:
            # Read PDF bytes
            with open(pdf_path, 'rb') as f:
                pdf_bytes = f.read()

            # Check file size (Textract limit: 5MB for synchronous)
            file_size_mb = len(pdf_bytes) / (1024 * 1024)
            if file_size_mb > 5:
                self.logger.warning(
                    "large_file_detected",
                    size_mb=round(file_size_mb, 2),
                    limit_mb=5
                )
                # For larger files, would need async Textract (not implemented here)
                raise ValueError(
                    f"PDF file too large for synchronous OCR: {file_size_mb:.2f}MB. "
                    "Maximum: 5MB"
                )

            # Call Textract API
            response = self.client.detect_document_text(
                Document={'Bytes': pdf_bytes}
            )

            # Parse response
            result = self._parse_textract_response(response)

            self.logger.info(
                "text_extracted",
                path=str(pdf_path),
                text_length=len(result['full_text']),
                blocks=len(result['blocks']),
                avg_confidence=result['confidence']
            )

            return result

        except ClientError as e:
            error_code = e.response.get('Error', {}).get('Code', 'Unknown')
            error_msg = e.response.get('Error', {}).get('Message', str(e))

            self.logger.error(
                "textract_api_error",
                path=str(pdf_path),
                error_code=error_code,
                error_message=error_msg
            )

            if error_code == 'InvalidParameterException':
                raise ValueError(f"Invalid document format: {error_msg}")
            elif error_code == 'ProvisionedThroughputExceededException':
                raise ValueError("Textract rate limit exceeded. Try again later.")
            else:
                raise ValueError(f"Textract API error: {error_msg}") from e

        except Exception as e:
            self.logger.error("ocr_extraction_error", path=str(pdf_path), error=str(e))
            raise ValueError(f"OCR extraction failed: {e}") from e

    def _parse_textract_response(self, response: dict) -> dict:
        """
        Parse Textract API response into structured format.

        Args:
            response: Textract API response

        Returns:
            Parsed text data
        """
        text_blocks = []
        confidences = []

        for block in response.get('Blocks', []):
            if block['BlockType'] == 'LINE':
                text = block.get('Text', '')
                confidence = block.get('Confidence', 0.0)

                text_blocks.append({
                    'text': text,
                    'confidence': confidence,
                    'geometry': block.get('Geometry', {}),
                    'id': block.get('Id', '')
                })

                confidences.append(confidence)

        # Combine text
        full_text = "\n".join([block['text'] for block in text_blocks])

        # Calculate average confidence
        avg_confidence = sum(confidences) / len(confidences) if confidences else 0.0

        return {
            'full_text': full_text,
            'blocks': text_blocks,
            'confidence': round(avg_confidence, 2)
        }

    def is_text_extractable(self, pdf_path: Path, min_text_threshold: int = 100) -> bool:
        """
        Check if a PDF has extractable digital text or needs OCR.

        Args:
            pdf_path: Path to PDF
            min_text_threshold: Minimum characters for digital text

        Returns:
            True if digital text is sufficient, False if OCR needed
        """
        try:
            import fitz  # PyMuPDF

            doc = fitz.open(pdf_path)
            first_page_text = doc[0].get_text("text") if len(doc) > 0 else ""
            doc.close()

            has_digital_text = len(first_page_text.strip()) >= min_text_threshold

            self.logger.debug(
                "text_check",
                path=str(pdf_path),
                text_length=len(first_page_text.strip()),
                has_digital_text=has_digital_text
            )

            return has_digital_text

        except Exception as e:
            self.logger.warning("text_check_failed", path=str(pdf_path), error=str(e))
            # If check fails, assume OCR needed
            return False
