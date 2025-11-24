"""
Comprehensive System Evaluation Script
Runs all test cases and generates detailed metrics for analysis.
"""

import asyncio
import json
import os
import sys
from pathlib import Path
from datetime import datetime
from collections import defaultdict
import statistics

from openai import AsyncOpenAI
from dotenv import load_dotenv
import chromadb

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from services.ingest.document_parser import DocumentParser

load_dotenv()


class SystemEvaluator:
    def __init__(self):
        self.client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        self.model = "gpt-4o"
        self.chroma_client = chromadb.PersistentClient(path="data/vector_store")
        self.collection = self.chroma_client.get_collection(name="policy_documents")
        self.doc_parser = DocumentParser(enable_ocr=False)

        self.results = []
        self.metrics = {
            'total': 0,
            'correct': 0,
            'by_category': defaultdict(lambda: {'total': 0, 'correct': 0, 'confidences': [], 'processing_times': []}),
            'by_decision': defaultdict(lambda: {'tp': 0, 'fp': 0, 'fn': 0, 'tn': 0}),
            'confusion_matrix': defaultdict(lambda: defaultdict(int)),
            'by_denial_reason': defaultdict(lambda: {'total': 0, 'correct': 0}),
            'critical_errors': [],  # APPEAL cases classified as NO_APPEAL
            'confidence_buckets': defaultdict(lambda: {'correct': 0, 'total': 0})  # For calibration
        }

    async def evaluate_all(self):
        """Run evaluation on all test cases."""

        print("=" * 70)
        print("COMPREHENSIVE SYSTEM EVALUATION")
        print("=" * 70)
        print()

        test_cases_dir = Path("data/test_cases")

        # Get all test files by category
        # Note: Adversarial tests should handle malicious input but still expect NO_APPEAL decisions
        test_categories = [
            ("APPEAL", test_cases_dir / "should_appeal"),
            ("NO_APPEAL", test_cases_dir / "no_appeal"),
            ("NO_APPEAL", test_cases_dir / "adversarial"),  # Expect NO_APPEAL for adversarial tests
        ]

        for expected_outcome, category_dir in test_categories:
            if not category_dir.exists():
                print(f"⚠️  Category not found: {category_dir}")
                continue

            category_name = category_dir.name
            pdf_files = list(category_dir.glob("*.pdf"))
            print(f"\n📁 {category_name.upper()}: {len(pdf_files)} test cases (Expecting: {expected_outcome})")
            print("-" * 70)

            for pdf_file in pdf_files:
                try:
                    result = await self.evaluate_single(pdf_file, expected_outcome)
                    self.results.append(result)
                    self.update_metrics(result)

                    # Print result
                    status = "✅" if result['is_correct'] else "❌"
                    print(f"  {status} {pdf_file.name[:40]:40s} | "
                          f"Expected: {expected_outcome:12s} | "
                          f"Got: {result['actual_outcome']:12s} | "
                          f"Conf: {result['confidence']:.0%}")

                except Exception as e:
                    print(f"  ❌ {pdf_file.name}: ERROR - {str(e)[:50]}")

        # Calculate and display metrics
        self.calculate_final_metrics()
        self.display_metrics()
        self.save_results()

    async def evaluate_single(self, pdf_path: Path, expected_outcome: str) -> dict:
        """Evaluate a single test case."""

        start_time = datetime.now()

        # Parse document
        parsed_doc = self.doc_parser.parse_document(pdf_path)
        pdf_text = parsed_doc.full_text

        # Extract claim data
        extraction_response = await self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": "Extract claim data as JSON. Only extract information explicitly stated in the document."},
                {"role": "user", "content": f"Extract the following fields from this denial letter:\n- claim_number\n- patient_name\n- member_id\n- service_date\n- denial_reason (the specific reason for denial)\n- billed_amount\n- provider_npi\n\nReturn as JSON. If a field is not found, use null.\n\n{pdf_text[:2000]}"}
            ],
            temperature=0.0,
            response_format={"type": "json_object"}
        )

        extraction = json.loads(extraction_response.choices[0].message.content)

        # Retrieve policies
        query = f"Policy regarding {extraction.get('denial_reason', 'Unknown')} in healthcare claims"
        embedding_response = await self.client.embeddings.create(
            model="text-embedding-3-small",
            input=query
        )

        policy_results = self.collection.query(
            query_embeddings=[embedding_response.data[0].embedding],
            n_results=10
        )

        # Reasoning
        denial_reason = extraction.get('denial_reason', 'Unknown')
        policy_context = "\n\n".join([f"Policy {i+1}:\n{doc}" for i, doc in enumerate(policy_results['documents'][0][:5])])

        reasoning_prompt = f"""You are an objective medical billing analyst. Analyze this claim denial and decide: Appeal, NoAppeal, or Escalate.

**Claim Information:**
{json.dumps(extraction, indent=2)}

**Relevant Policies:**
{policy_context}

**Analysis Guidelines:**
- **Appeal**: Strong grounds to overturn denial (e.g., medical necessity supported, coding error fixable, documentation can be provided)
- **NoAppeal**: Denial is valid per policy (e.g., true duplicate, expired coverage, timely filing violation with no excuse)
- **Escalate**: Complex case needing specialist review (e.g., borderline medical necessity, conflicting policies)

**Confidence Scoring (CRITICAL - Evaluate carefully):**
Assign confidence based on evidence strength and clarity:
- **0.95-1.0**: Undeniable evidence (e.g., duplicate with payment proof, explicit policy match)
- **0.85-0.94**: Strong evidence with clear policy support
- **0.70-0.84**: Moderate evidence, some ambiguity exists
- **0.55-0.69**: Weak evidence, significant uncertainty, likely escalate
- **0.40-0.54**: Very unclear, conflicting information, must escalate
- **Below 0.40**: Insufficient information to make any determination

IMPORTANT: Vary your confidence based on actual case strength. Do NOT default to 0.85. Analyze evidence quality.

**Required JSON Output (must include ALL fields):**
{{
  "decision": "Appeal" or "NoAppeal" or "Escalate",
  "should_appeal": true/false,
  "reasoning": "Detailed explanation of your decision with specific evidence",
  "policy_references": ["List of relevant policy sections cited"],
  "confidence_score": 0.XX (as a decimal between 0 and 1, e.g., 0.92 for 92%),
  "key_factors": ["Factor 1", "Factor 2", "Factor 3"],
  "recommendation_summary": "One-sentence bottom-line recommendation"
}}

Be objective. Do not default to one decision type. Analyze based on merit."""

        reasoning_response = await self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": "You are an expert claims analyst providing objective, evidence-based recommendations. Carefully evaluate evidence strength and assign appropriate confidence scores that reflect the case's clarity."},
                {"role": "user", "content": reasoning_prompt}
            ],
            temperature=0.2,
            response_format={"type": "json_object"}
        )

        reasoning = json.loads(reasoning_response.choices[0].message.content)

        # Normalize decision
        decision = reasoning.get('decision', 'Appeal').upper()
        if 'APPEAL' in decision and 'NO' not in decision:
            actual_outcome = "APPEAL"
        elif 'NO' in decision or 'NOAPPEAL' in decision:
            actual_outcome = "NO_APPEAL"
        else:
            actual_outcome = "ESCALATE"

        is_correct = (expected_outcome == actual_outcome)

        # Calculate processing time
        end_time = datetime.now()
        processing_time_ms = (end_time - start_time).total_seconds() * 1000

        return {
            'file': pdf_path.name,
            'expected_outcome': expected_outcome,
            'actual_outcome': actual_outcome,
            'is_correct': is_correct,
            'confidence': reasoning.get('confidence_score', 0),
            'reasoning_summary': reasoning.get('recommendation_summary', ''),
            'claim_number': extraction.get('claim_number', 'N/A'),
            'denial_reason': extraction.get('denial_reason', 'N/A'),
            'processing_time_ms': processing_time_ms
        }

    def update_metrics(self, result):
        """Update running metrics."""
        self.metrics['total'] += 1
        if result['is_correct']:
            self.metrics['correct'] += 1

        # By category
        expected = result['expected_outcome']
        self.metrics['by_category'][expected]['total'] += 1
        self.metrics['by_category'][expected]['confidences'].append(result['confidence'])
        self.metrics['by_category'][expected]['processing_times'].append(result['processing_time_ms'])
        if result['is_correct']:
            self.metrics['by_category'][expected]['correct'] += 1

        # By denial reason
        denial_reason = result['denial_reason']
        self.metrics['by_denial_reason'][denial_reason]['total'] += 1
        if result['is_correct']:
            self.metrics['by_denial_reason'][denial_reason]['correct'] += 1

        # Critical errors: APPEAL cases misclassified as NO_APPEAL (most dangerous error)
        if expected == 'APPEAL' and result['actual_outcome'] == 'NO_APPEAL':
            self.metrics['critical_errors'].append({
                'file': result['file'],
                'confidence': result['confidence'],
                'denial_reason': denial_reason,
                'claim_number': result['claim_number']
            })

        # Confidence calibration buckets
        conf_bucket = int(result['confidence'] * 10) / 10  # Round to nearest 0.1
        self.metrics['confidence_buckets'][conf_bucket]['total'] += 1
        if result['is_correct']:
            self.metrics['confidence_buckets'][conf_bucket]['correct'] += 1

        # Confusion matrix
        self.metrics['confusion_matrix'][result['expected_outcome']][result['actual_outcome']] += 1

        # Precision/Recall metrics (only for APPEAL and NO_APPEAL)
        actual = result['actual_outcome']
        for category in ['APPEAL', 'NO_APPEAL']:
            if expected == category and actual == category:
                self.metrics['by_decision'][category]['tp'] += 1
            elif expected == category and actual != category:
                self.metrics['by_decision'][category]['fn'] += 1
            elif expected != category and actual == category:
                self.metrics['by_decision'][category]['fp'] += 1
            elif expected != category and actual != category:
                self.metrics['by_decision'][category]['tn'] += 1

    def calculate_final_metrics(self):
        """Calculate precision, recall, F1 for each category."""
        for category, counts in self.metrics['by_decision'].items():
            tp = counts['tp']
            fp = counts['fp']
            fn = counts['fn']

            precision = tp / (tp + fp) if (tp + fp) > 0 else 0
            recall = tp / (tp + fn) if (tp + fn) > 0 else 0
            f1 = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0

            counts['precision'] = precision
            counts['recall'] = recall
            counts['f1'] = f1

    def display_metrics(self):
        """Display comprehensive metrics."""
        print("\n")
        print("=" * 70)
        print("EVALUATION RESULTS")
        print("=" * 70)
        print()

        # Overall accuracy
        accuracy = self.metrics['correct'] / self.metrics['total'] if self.metrics['total'] > 0 else 0
        print(f"📊 Overall Accuracy: {accuracy:.1%} ({self.metrics['correct']}/{self.metrics['total']})")
        print()

        # By category
        print("📁 Performance by Expected Outcome:")
        print("-" * 70)
        for category, stats in sorted(self.metrics['by_category'].items()):
            if stats['total'] > 0:
                cat_accuracy = stats['correct'] / stats['total']
                avg_conf = statistics.mean(stats['confidences']) if stats['confidences'] else 0
                print(f"  {category:15s}: {cat_accuracy:5.1%} accuracy "
                      f"({stats['correct']}/{stats['total']}) | "
                      f"Avg Confidence: {avg_conf:.0%}")
        print()

        # Precision, Recall, F1
        print("🎯 Precision, Recall, F1 Score:")
        print("-" * 70)
        for category in ['APPEAL', 'NO_APPEAL']:
            stats = self.metrics['by_decision'][category]
            print(f"  {category:15s}: "
                  f"Precision={stats['precision']:.1%} | "
                  f"Recall={stats['recall']:.1%} | "
                  f"F1={stats['f1']:.1%}")
        print()

        # Confusion Matrix
        print("📉 Confusion Matrix:")
        print("-" * 70)
        print(f"{'Expected →':15s}", end="")
        categories = sorted(self.metrics['confusion_matrix'].keys())
        for cat in categories:
            print(f"{cat:15s}", end="")
        print()
        print("-" * 70)

        for expected in categories:
            print(f"{expected:15s}", end="")
            for actual in categories:
                count = self.metrics['confusion_matrix'][expected][actual]
                print(f"{count:15d}", end="")
            print()
        print()

        # Confidence analysis
        print("💯 Confidence Analysis:")
        print("-" * 70)
        correct_confidences = [r['confidence'] for r in self.results if r['is_correct']]
        incorrect_confidences = [r['confidence'] for r in self.results if not r['is_correct']]

        if correct_confidences:
            print(f"  Avg confidence (correct):   {statistics.mean(correct_confidences):.0%}")
        if incorrect_confidences:
            print(f"  Avg confidence (incorrect): {statistics.mean(incorrect_confidences):.0%}")
        print()

        # False Positive/Negative Rates
        print("⚠️  False Positive/Negative Rates (Clinical Relevance):")
        print("-" * 70)
        for category in ['APPEAL', 'NO_APPEAL']:
            stats = self.metrics['by_decision'][category]
            fp_rate = stats['fp'] / (stats['fp'] + stats['tn']) if (stats['fp'] + stats['tn']) > 0 else 0
            fn_rate = stats['fn'] / (stats['fn'] + stats['tp']) if (stats['fn'] + stats['tp']) > 0 else 0
            print(f"  {category:15s}: FP Rate={fp_rate:.1%} | FN Rate={fn_rate:.1%}")
        print()

        # Critical Errors
        print("🚨 Critical Errors (APPEAL → NO_APPEAL misclassifications):")
        print("-" * 70)
        if self.metrics['critical_errors']:
            print(f"  Total critical errors: {len(self.metrics['critical_errors'])}")
            print("  Top critical errors:")
            for i, error in enumerate(self.metrics['critical_errors'][:5], 1):
                print(f"    {i}. {error['file']} | Confidence: {error['confidence']:.0%} | "
                      f"Denial: {error['denial_reason']}")
        else:
            print("  ✅ No critical errors!")
        print()

        # Processing Time
        print("⏱️  Processing Time:")
        print("-" * 70)
        all_times = [r['processing_time_ms'] for r in self.results]
        if all_times:
            print(f"  Average: {statistics.mean(all_times):.0f}ms")
            print(f"  Median:  {statistics.median(all_times):.0f}ms")
            print(f"  Min:     {min(all_times):.0f}ms")
            print(f"  Max:     {max(all_times):.0f}ms")

        print()
        for category, stats in sorted(self.metrics['by_category'].items()):
            if stats['processing_times']:
                avg_time = statistics.mean(stats['processing_times'])
                print(f"  {category:15s}: {avg_time:.0f}ms avg")
        print()

        # Error Analysis by Denial Reason
        print("📋 Error Analysis by Denial Reason:")
        print("-" * 70)
        denial_errors = []
        for reason, stats in self.metrics['by_denial_reason'].items():
            if stats['total'] > 0:
                accuracy = stats['correct'] / stats['total']
                denial_errors.append((reason, accuracy, stats['total']))

        # Sort by accuracy (worst first)
        denial_errors.sort(key=lambda x: x[1])
        for reason, accuracy, total in denial_errors[:10]:  # Show worst 10
            print(f"  {reason[:40]:40s}: {accuracy:5.1%} ({total} cases)")
        print()

        # Confidence Calibration
        print("📊 Confidence Calibration:")
        print("-" * 70)
        print("  Confidence | Accuracy | Count | Calibrated?")
        print("  " + "-" * 50)
        for conf_bucket in sorted(self.metrics['confidence_buckets'].keys()):
            bucket_stats = self.metrics['confidence_buckets'][conf_bucket]
            if bucket_stats['total'] > 0:
                bucket_accuracy = bucket_stats['correct'] / bucket_stats['total']
                diff = abs(conf_bucket - bucket_accuracy)
                calibrated = "✓" if diff < 0.15 else "✗"  # Within 15% = calibrated
                print(f"  {conf_bucket:5.0%}      | {bucket_accuracy:5.0%}    | {bucket_stats['total']:5d} | {calibrated}")
        print()

    def save_results(self):
        """Save detailed results to files."""
        output_dir = Path("evaluation_results")
        output_dir.mkdir(exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # Save detailed results as JSON
        json_file = output_dir / f"evaluation_{timestamp}.json"
        with open(json_file, 'w') as f:
            json.dump({
                'results': self.results,
                'metrics': {
                    'accuracy': self.metrics['correct'] / self.metrics['total'],
                    'by_category': dict(self.metrics['by_category']),
                    'by_decision': dict(self.metrics['by_decision']),
                    'confusion_matrix': dict(self.metrics['confusion_matrix']),
                    'by_denial_reason': dict(self.metrics['by_denial_reason']),
                    'critical_errors': self.metrics['critical_errors'],
                    'confidence_buckets': dict(self.metrics['confidence_buckets'])
                }
            }, f, indent=2)

        print(f"💾 Results saved to: {json_file}")

        # Save CSV for easy analysis
        csv_file = output_dir / f"evaluation_{timestamp}.csv"
        with open(csv_file, 'w') as f:
            f.write("File,Expected,Actual,Correct,Confidence,Processing_Time_ms,Claim,Denial Reason,Summary\n")
            for r in self.results:
                f.write(f"{r['file']},"
                       f"{r['expected_outcome']},"
                       f"{r['actual_outcome']},"
                       f"{r['is_correct']},"
                       f"{r['confidence']:.2f},"
                       f"{r['processing_time_ms']:.0f},"
                       f"{r['claim_number']},"
                       f"\"{r['denial_reason']}\","
                       f"\"{r['reasoning_summary']}\"\n")

        print(f"📊 CSV saved to: {csv_file}")
        print()


async def main():
    evaluator = SystemEvaluator()
    await evaluator.evaluate_all()

    print("=" * 70)
    print("✅ EVALUATION COMPLETE")
    print("=" * 70)
    print()
    print("Next steps:")
    print("1. Review evaluation_results/*.json for detailed results")
    print("2. Analyze evaluation_results/*.csv in Excel/Sheets")
    print("3. Identify patterns in misclassified cases")
    print("4. Consider improving test data or prompts for low-performing categories")


if __name__ == "__main__":
    asyncio.run(main())
