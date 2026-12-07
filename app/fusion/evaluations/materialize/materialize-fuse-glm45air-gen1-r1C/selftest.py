import signal_outline_generator
import evidence_schema
import outline_template
import validation_report

def test_signal_outline_generator():
    # Create synthetic test data
    test_evidence = {
        "sources": [
            {
                "id": "src1",
                "type": "article",
                "content": "Climate change is causing global temperatures to rise.",
                "metadata": {"author": "Dr. Smith", "date": "2023-01-15"}
            },
            {
                "id": "src2",
                "type": "study",
                "content": "Research shows CO2 levels correlate with temperature increase.",
                "metadata": {"author": "Jones et al.", "date": "2022-11-30"}
            }
        ],
        "claims": [
            {
                "id": "claim1",
                "content": "Global temperatures are rising due to climate change.",
                "source_ids": ["src1"]
            },
            {
                "id": "claim2",
                "content": "CO2 emissions are causing global warming.",
                "source_ids": ["src2"]
            }
        ]
    }
    
    # Test the main function
    result = signal_outline_generator.generate_outline(test_evidence)
    
    # Basic validation
    assert "outline" in result, "Outline should be generated"
    assert "validation_report" in result, "Validation report should be included"
    assert len(result["outline"]["sections"]) > 0, "Should have at least one section"
    
    print("signal_outline_generator test passed")

def test_evidence_schema():
    # Test schema validation
    valid_data = {
        "sources": [{"id": "test", "type": "web", "content": "Test content"}],
        "claims": [{"id": "test", "content": "Test claim", "source_ids": ["test"]}]
    }
    
    # Should not raise exception
    evidence_schema.validate(valid_data)
    
    # Invalid data should raise exception
    try:
        evidence_schema.validate({"invalid": "structure"})
        assert False, "Should have raised validation error"
    except ValueError:
        pass
    
    print("evidence_schema test passed")

def test_outline_template():
    # Test template rendering
    test_outline = {
        "title": "Test Outline",
        "sections": [
            {
                "title": "Introduction",
                "points": ["Point 1", "Point 2"],
                "sources": ["src1"]
            }
        ]
    }
    
    rendered = outline_template.render(test_outline)
    assert isinstance(rendered, str), "Should return a string"
    assert "Test Outline" in rendered, "Should include title"
    assert "Introduction" in rendered, "Should include section title"
    
    print("outline_template test passed")

def test_validation_report():
    # Test report generation
    test_results = {
        "total_claims": 2,
        "verified_claims": 1,
        "unverified_claims": 1,
        "confidence_score": 0.75,
        "signal_analysis": {
            "SELF_TEST": 0,
            "VERIFIED": 1,
            "UNVERIFIED": 1
        }
    }
    
    report = validation_report.generate(test_results)
    assert isinstance(report, str), "Should return a string"
    assert "Confidence Score: 0.75" in report, "Should include confidence score"
    assert "Verified Claims: 1" in report, "Should include verification count"
    
    print("validation_report test passed")

if __name__ == "__main__":
    try:
        test_signal_outline_generator()
        test_evidence_schema()
        test_outline_template()
        test_validation_report()
        print("All tests passed")
        exit(0)
    except Exception as e:
        print(f"Test failed: {str(e)}")
        exit(1)
