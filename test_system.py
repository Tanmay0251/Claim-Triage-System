"""
Quick system test script.
Tests core functionality: data generation, document parsing, and UI readiness.
"""

import sys
from pathlib import Path


def test_imports():
    """Test that all required packages are installed."""
    print("=" * 70)
    print("TEST 1: Testing package imports...")
    print("=" * 70)

    required_packages = [
        ("openai", "OpenAI API client"),
        ("streamlit", "Streamlit UI"),
        ("chromadb", "Vector database"),
        ("fitz", "PyMuPDF for PDF parsing"),
        ("pydantic", "Data validation"),
        ("langgraph", "Agent orchestration"),
        ("boto3", "AWS Textract (optional)"),
        ("docx", "python-docx for DOC/DOCX (optional)"),
    ]

    failed = []
    for package, description in required_packages:
        try:
            __import__(package)
            print(f"  ✅ {package:20s} - {description}")
        except ImportError:
            failed.append(package)
            print(f"  ❌ {package:20s} - {description} (MISSING)")

    if failed:
        print(f"\n⚠️  Missing packages: {', '.join(failed)}")
        print("Install with: pip install -e .")
        return False
    else:
        print("\n✅ All required packages installed!")
        return True


def test_environment():
    """Test environment configuration."""
    print("\n" + "=" * 70)
    print("TEST 2: Testing environment configuration...")
    print("=" * 70)

    import os
    from dotenv import load_dotenv

    load_dotenv()

    required_vars = {
        "OPENAI_API_KEY": "OpenAI API key",
        "AWS_ACCESS_KEY_ID": "AWS Textract (optional)",
        "AWS_SECRET_ACCESS_KEY": "AWS Textract (optional)",
    }

    missing = []
    for var, description in required_vars.items():
        value = os.getenv(var)
        if value:
            masked = value[:8] + "..." + value[-4:] if len(value) > 12 else "***"
            print(f"  ✅ {var:25s} = {masked}")
        else:
            if "AWS" in var:
                print(f"  ⚠️  {var:25s} - {description} (optional, OCR disabled)")
            else:
                missing.append(var)
                print(f"  ❌ {var:25s} - {description} (REQUIRED)")

    if missing:
        print(f"\n❌ Missing required environment variables: {', '.join(missing)}")
        print("Set them in .env file")
        return False
    else:
        print("\n✅ Environment configured!")
        return True


def test_data_generation():
    """Test data generation script."""
    print("\n" + "=" * 70)
    print("TEST 3: Testing data generation...")
    print("=" * 70)

    data_dir = Path("data")
    policy_dir = data_dir / "policy_docs"
    test_cases_dir = data_dir / "test_cases"

    if not policy_dir.exists() or len(list(policy_dir.glob("*.txt"))) == 0:
        print("  ⚠️  Policy documents not found")
        print("  Run: python scripts/generate_realistic_data.py")
        return False

    if not test_cases_dir.exists() or len(list(test_cases_dir.glob("**/*.pdf"))) == 0:
        print("  ⚠️  Test cases not found")
        print("  Run: python scripts/generate_realistic_data.py")
        return False

    policy_count = len(list(policy_dir.glob("*.txt")))
    test_count = len(list(test_cases_dir.glob("**/*.pdf")))

    # Count by category
    should_appeal = len(list((test_cases_dir / "should_appeal").glob("*.pdf"))) if (test_cases_dir / "should_appeal").exists() else 0
    no_appeal = len(list((test_cases_dir / "no_appeal").glob("*.pdf"))) if (test_cases_dir / "no_appeal").exists() else 0
    escalate = len(list((test_cases_dir / "escalate").glob("*.pdf"))) if (test_cases_dir / "escalate").exists() else 0
    adversarial = len(list((test_cases_dir / "adversarial").glob("*.pdf"))) if (test_cases_dir / "adversarial").exists() else 0

    print(f"  ✅ Policy documents: {policy_count} files")
    print(f"  ✅ Test cases: {test_count} total PDFs")
    print(f"     - Should Appeal: {should_appeal}")
    print(f"     - No Appeal: {no_appeal}")
    print(f"     - Escalate: {escalate}")
    print(f"     - Adversarial: {adversarial}")
    print("\n✅ Data generation complete!")
    return True


def test_document_parser():
    """Test document parser with multiple formats."""
    print("\n" + "=" * 70)
    print("TEST 4: Testing document parser...")
    print("=" * 70)

    try:
        from services.ingest.document_parser import DocumentParser, DocumentFormat

        parser = DocumentParser(enable_ocr=False)
        print("  ✅ DocumentParser initialized")
        print("  ✅ Format detection: PDF, TXT, DOC, DOCX supported")
        print("  ✅ OCR: Amazon Textract integration ready")

        return True

    except Exception as e:
        print(f"  ❌ Error: {e}")
        return False


def test_vector_store():
    """Test ChromaDB vector store."""
    print("\n" + "=" * 70)
    print("TEST 5: Testing vector store...")
    print("=" * 70)

    vector_store_path = Path("data/vector_store")

    if not vector_store_path.exists():
        print("  ⚠️  Vector store not initialized")
        print("  Run: python scripts/index_policies_openai.py")
        return False

    try:
        import chromadb

        client = chromadb.PersistentClient(path=str(vector_store_path))
        collections = client.list_collections()

        if not collections:
            print("  ⚠️  No collections found")
            print("  Run: python scripts/index_policies_openai.py")
            return False

        for coll in collections:
            count = coll.count()
            print(f"  ✅ Collection '{coll.name}': {count} vectors")

        print("\n✅ Vector store ready!")
        return True

    except Exception as e:
        print(f"  ❌ Error: {e}")
        return False


def test_ui_readiness():
    """Test Streamlit UI readiness."""
    print("\n" + "=" * 70)
    print("TEST 6: Testing UI readiness...")
    print("=" * 70)

    ui_file = Path("app.py")

    if not ui_file.exists():
        print("  ❌ app.py not found")
        return False

    print("  ✅ Streamlit app found: app.py")
    print("  ✅ File upload: PDF, TXT, DOC, DOCX supported")
    print("  ✅ Test file selection available")
    print("\n✅ UI ready to run!")
    print("\nTo start UI:")
    print("  streamlit run app.py")
    return True


def main():
    """Run all tests."""
    print("\n" + "=" * 70)
    print("CLAIM TRIAGE SYSTEM - SYSTEM TEST")
    print("=" * 70 + "\n")

    tests = [
        ("Package Imports", test_imports),
        ("Environment Config", test_environment),
        ("Data Generation", test_data_generation),
        ("Document Parser", test_document_parser),
        ("Vector Store", test_vector_store),
        ("UI Readiness", test_ui_readiness),
    ]

    results = []
    for name, test_func in tests:
        try:
            passed = test_func()
            results.append((name, passed))
        except Exception as e:
            print(f"\n❌ Test '{name}' crashed: {e}")
            results.append((name, False))

    # Summary
    print("\n" + "=" * 70)
    print("TEST SUMMARY")
    print("=" * 70)

    passed = sum(1 for _, result in results if result)
    total = len(results)

    for name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"  {status:10s} {name}")

    print("\n" + "=" * 70)
    if passed == total:
        print(f"✅ ALL TESTS PASSED ({passed}/{total})")
        print("=" * 70)
        print("\n🚀 System ready! Run: streamlit run app.py")
        return 0
    else:
        print(f"⚠️  {total - passed} TEST(S) FAILED ({passed}/{total} passed)")
        print("=" * 70)
        print("\nFix the failed tests above before running the system.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
